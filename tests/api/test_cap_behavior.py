"""T131 (spec FR-028): at the US$5 daily cap, questions that rules and records can answer still answer; a question that needs a model
replies "daily limit reached, try tomorrow" with refused false.

There is no model in the live answer path yet (T046, T047), so the model-dependent question is a test stage that calls the real model
client against a scripted provider; the rules-and-records questions run through the real default pipeline."""
import asyncio

import pytest

from audit_helpers import FakeResp
from lanesure import replies
from lanesure.audit import events as audit
from lanesure.llm.client import LimitReached
from lanesure.llm.prompts import PROMPTS
from lanesure.schemas import envelope
from lanesure.security.access import build_authorisation


def handle(pipe, q, user=("customer", "CU-10146"), rid="cap-1"):
    return asyncio.run(pipe.handle(build_authorisation(*user), q, None, rid))


def stage_needs_model(ctx):
    try:
        res = ctx.models.call("phrase", PROMPTS["phrase"].render("q"), prompt=PROMPTS["phrase"], time_left_s=ctx.time_left())
        ctx.finish(envelope(res.text), "phrase")
    except LimitReached:
        ctx.limit_reached = True
        ctx.finish(envelope(replies.LIMIT_REACHED), "limit_reached", "LIMIT_REACHED")


@pytest.fixture()
def capped(make_pipeline):
    pipe = make_pipeline(script=[FakeResp("a phrased answer", 0.001)], daily_cap_usd=1.0)
    pipe.ledger.record(1.0)
    assert pipe.ledger.allow() is False
    return pipe


@pytest.mark.parametrize("question,user,value", [
    ("What is the status of my claim CL-26-0001378?", ("customer", "CU-10146"), "settled"),
    ("Work out the payable amount on claim CL-26-0004802 under the policy terms.", ("claims_executive", "ST-003"), 35970),
    ("Is garage G-131 in Kolhapur a cashless network garage now?", ("claims_executive", "ST-003"), "yes"),
    ("Mere claim CL-26-0001378 ka status kya hai?", ("customer", "CU-10146"), "settled"),
])
def test_rules_and_records_questions_still_answer_at_the_cap(capped, question, user, value):
    env = handle(capped, question, user)
    assert env.value == value and env.refused is False and env.answer != replies.LIMIT_REACHED
    assert capped.ledger.snapshot()["calls"] == 1                         # nothing more was spent or called


def test_a_model_dependent_question_gets_the_limit_reply_and_is_not_a_refusal(capped):
    capped.stages = [stage_needs_model]
    env = handle(capped, "anything that needs the model")
    assert env.answer == replies.LIMIT_REACHED and "tomorrow" in env.answer.lower() and env.refused is False and env.value is None
    assert capped.factory.state["models"] == []                           # the provider was never called
    sent = [e for e in audit.trail(capped.settings.audit_dir, "cap-1") if e["type"] == "response.sent"][0]
    assert sent["detail"]["limit_reached"] is True and sent["detail"]["cost_usd"] == 0


def test_the_limit_reply_wording_is_not_a_refusal_text():
    assert "limit" in replies.LIMIT_REACHED.lower() and replies.LIMIT_REACHED != replies.REFUSE_ACTION


def test_calls_resume_when_the_day_rolls_over(tmp_path, monkeypatch):
    from datetime import datetime, timedelta
    from lanesure.llm.budget import SpendLedger
    from lanesure.settings import IST
    clock = {"t": datetime(2026, 12, 18, 23, 59, tzinfo=IST)}
    led = SpendLedger(tmp_path / "l.json", 1.0, now=lambda: clock["t"])
    led.record(1.0)
    assert led.allow() is False
    clock["t"] += timedelta(minutes=2)                                    # past midnight in Asia/Kolkata
    assert led.allow() is True and led.snapshot()["spend_usd"] == 0
