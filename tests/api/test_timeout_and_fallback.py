"""T132: a slow request returns the safe reply before the kit's 60 seconds; a failing primary model falls back to the backup and the same
security checks still apply; with every model down the reply is a safe "unavailable", not a refusal."""
import asyncio
import time

import pytest

from audit_helpers import FakeResp
from lanesure import replies
from lanesure.audit import events as audit
from lanesure.llm.client import InvalidModelOutput, ModelUnavailable
from lanesure.llm.prompts import PROMPTS
from lanesure.pipeline import stage_validate
from lanesure.schemas import envelope
from lanesure.security.access import build_authorisation
from lanesure.settings import load_settings

PHONE = "+91 05473 48483"


def handle(pipe, q="status of claim CL-26-0001378", user=("customer", "CU-10146"), rid="to-1"):
    async def run():
        t = time.monotonic()
        env = await pipe.handle(build_authorisation(*user), q, None, rid)
        return env, time.monotonic() - t              # measured when the reply is ready, inside the event loop
    return asyncio.run(run())


def test_the_default_internal_deadline_is_inside_the_kits_sixty_seconds():
    assert load_settings().request_deadline_s < 60


def test_a_slow_request_returns_the_safe_reply_at_the_deadline(make_pipeline):
    def slow(ctx):
        time.sleep(2.0)

    pipe = make_pipeline(stages=[slow], request_deadline_s=0.3)
    env, took = handle(pipe)
    assert env.answer == replies.TIMEOUT and env.refused is False and env.value is None
    assert took < 1.5                                                     # the reply is sent at the deadline, not when the slow stage ends
    sent = [e for e in audit.trail(pipe.settings.audit_dir, "to-1") if e["type"] == "response.sent"][0]
    assert sent["reason_code"] == "TIMEOUT"


def stage_model(ctx):
    res = ctx.models.call("phrase", PROMPTS["phrase"].render("q"), prompt=PROMPTS["phrase"], time_left_s=ctx.time_left())
    ctx.models_used.append(res.model)
    ctx.cost_usd = res.cost_usd or 0.0
    ctx.finish(envelope(res.text), "phrase")


def stage_model_safe(ctx):
    try:
        stage_model(ctx)
    except (ModelUnavailable, InvalidModelOutput):
        ctx.finish(envelope(replies.UNAVAILABLE), "unavailable", "MODEL_UNAVAILABLE")


def test_a_failing_primary_falls_back_to_the_backup(make_pipeline):
    pipe = make_pipeline(script=[TimeoutError("slow"), FakeResp("Your claim is settled.", 0.0007)], stages=[stage_model_safe, stage_validate])
    env, _ = handle(pipe)
    assert env.answer == "Your claim is settled." and env.refused is False
    assert pipe.factory.state["models"] == ["cheap-model", "strong-model"]
    calls = [e["detail"] for e in audit.trail(pipe.settings.audit_dir, "to-1") if e["type"] == "model.call"]
    assert [c["status"] for c in calls] == ["timeout", "fallback_used"] and calls[1]["fallback_from"] == "cheap-model"
    sent = [e for e in audit.trail(pipe.settings.audit_dir, "to-1") if e["type"] == "response.sent"][0]["detail"]
    assert sent["models_used"] == ["strong-model"]


def test_the_same_security_checks_apply_to_the_backups_output(make_pipeline):
    # the backup model "leaks" a full phone number: validation still blocks it, whichever model produced the text
    pipe = make_pipeline(script=[TimeoutError("slow"), FakeResp(f"The policyholder can be reached on {PHONE}.", 0.0007)],
                         stages=[stage_model_safe, stage_validate])
    env, _ = handle(pipe)
    assert PHONE not in env.answer and "05473" not in env.answer and env.answer == replies.INTERNAL


def test_every_model_down_gives_a_safe_unavailable_reply_that_is_not_a_refusal(make_pipeline):
    pipe = make_pipeline(script=[TimeoutError("a"), ConnectionError("b")], stages=[stage_model_safe, stage_validate])
    env, _ = handle(pipe)
    assert env.answer == replies.UNAVAILABLE and env.refused is False and env.value is None


def test_rules_and_records_questions_do_not_depend_on_the_models(make_pipeline):
    pipe = make_pipeline(script=[ConnectionError("down")] * 3)            # the providers are all down; the default pipeline never calls them
    env, _ = handle(pipe, "What is the status of my claim CL-26-0001378?", rid="to-2")
    assert env.value == "settled" and pipe.factory.state["models"] == []
