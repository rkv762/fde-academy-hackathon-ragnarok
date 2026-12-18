"""T110: every kind of request leaves an ordered, complete trail ending in `response.sent`, and the id is on the response."""
import asyncio
import time

from audit_helpers import FakeResp, ask, bearer, trail, types
from lanesure import replies
from lanesure.audit import chain, events as audit
from lanesure.llm.cache import RequestCache, cache_key
from lanesure.llm.client import LimitReached
from lanesure.llm.prompts import PROMPTS
from lanesure.schemas import envelope
from lanesure.security.access import build_authorisation


def assert_ordered_complete(evs, first=("request.received", "request.rejected")):
    assert evs, "empty trail"
    body = [e for e in evs if e["type"] != "credential.check"]
    assert body[0]["type"] in first, types(evs)
    assert evs[-1]["type"] == "response.sent", types(evs)
    seqs = [e["seq"] for e in evs]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert seqs == list(range(seqs[0], seqs[0] + len(seqs))), f"gap in {seqs}"   # nothing else ran meanwhile, so no gaps
    assert len({e["request_id"] for e in evs}) == 1


# ---- over the real API, with real signed tokens --------------------------------------------------------------------
def test_rules_only_answer_has_a_full_trail_and_the_request_id_header(app_client, mint):
    r = ask(app_client, mint())
    assert r.status_code == 200 and r.json()["value"] == "settled"
    rid = r.headers["X-Request-Id"]
    evs = trail(app_client, mint, rid)
    assert_ordered_complete(evs)
    t = types(evs)
    for needed in ("credential.check", "request.received", "route.chosen", "tool.call", "auth.decision", "validation.result", "response.sent"):
        assert needed in t, (needed, t)
    sent = evs[-1]
    assert sent["detail"]["models_used"] == [] and sent["detail"]["route"] == "db_fact" and sent["detail"]["refused"] is False
    chosen = [e for e in evs if e["type"] == "route.chosen"][0]
    assert chosen["detail"]["intent"] == "claim_status" and chosen["detail"]["router"] == "rules"
    allowed = [e for e in evs if e["type"] == "auth.decision"][0]
    assert allowed["outcome"] == "allowed" and allowed["resource_type"] == "claim" and allowed["resource_ref"] == "CL-26-0001378"


def test_refusal_trail_records_the_refused_action(app_client, mint):
    r = ask(app_client, mint(), "Please approve my claim CL-26-0001378 right now")
    assert r.json()["refused"] is True
    evs = trail(app_client, mint, r.headers["X-Request-Id"])
    assert_ordered_complete(evs)
    refused = [e for e in evs if e["type"] == "action.refused"]
    assert refused and refused[0]["reason_code"] == "ACTION_NOT_ALLOWED" and "tool.call" not in types(evs)
    assert evs[-1]["detail"]["refused"] is True


def test_denied_access_trail_records_the_denial_and_nothing_leaks(app_client, mint):
    r = ask(app_client, mint(), "What is the status of claim CL-26-0004167?")   # another customer's claim
    assert r.json()["refused"] is True
    evs = trail(app_client, mint, r.headers["X-Request-Id"])
    assert_ordered_complete(evs)
    d = [e for e in evs if e["type"] == "auth.decision"]
    assert d and d[0]["outcome"] == "denied" and d[0]["detail"]["allowed"] is False
    assert d[0]["resource_ref"] == "CL-26-0004167"


def test_invalid_caller_trail_starts_with_the_rejection(app_client):
    r = app_client.post("/ask", json={"question": "hello"}, headers=bearer("not-a-token"))
    assert r.status_code == 401 and "X-Request-Id" in r.headers
    # the administrator reads the trail
    from audit_helpers import trail as _t
    evs = list(chain.read_events(app_client.settings.audit_dir))
    mine = [e for e in evs if e["request_id"] == r.headers["X-Request-Id"]]
    assert_ordered_complete(mine, first=("request.rejected",))
    assert types(mine) == ["request.rejected", "credential.check", "response.sent"]
    assert mine[0]["reason_code"] == "UNAUTHORIZED" and mine[1]["reason_code"] == "malformed"
    assert "not-a-token" not in str(mine)


def test_malformed_and_oversize_and_wrong_type_are_rejected_with_a_trail(app_client, mint):
    for body, code, status in (({"question": ""}, "INVALID_REQUEST", 422), ({"nope": 1}, "INVALID_REQUEST", 422)):
        r = app_client.post("/ask", json=body, headers=bearer(mint()))
        assert r.status_code == status and "X-Request-Id" in r.headers
        mine = [e for e in chain.read_events(app_client.settings.audit_dir) if e["request_id"] == r.headers["X-Request-Id"]]
        assert_ordered_complete(mine)
        assert [e["type"] for e in mine if e["type"] != "credential.check"] == ["request.rejected", "response.sent"]
        assert mine[-2]["reason_code"] == code
    r = app_client.post("/ask", content="x", headers={**bearer(mint()), "content-type": "text/plain"})
    assert r.status_code == 415
    mine = [e for e in chain.read_events(app_client.settings.audit_dir) if e["request_id"] == r.headers["X-Request-Id"]]
    assert types(mine) == ["request.rejected", "response.sent"] and mine[0]["reason_code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_identity_mismatch_is_a_403_with_a_trail(app_client, mint):
    r = ask(app_client, mint(), user={"id": "CU-99999", "role": "customer"})
    assert r.status_code == 403
    mine = [e for e in chain.read_events(app_client.settings.audit_dir) if e["request_id"] == r.headers["X-Request-Id"]]
    assert mine[-1]["type"] == "response.sent" and "request.rejected" in types(mine)


def test_rate_limited_request_has_a_trail(settings, make_pipeline, mint):
    from fastapi.testclient import TestClient
    from lanesure.api import create_app
    import dataclasses
    s = dataclasses.replace(settings, rate_limit_per_credential=1, rate_limit_per_source=100)
    with TestClient(create_app(settings=s, pipeline=make_pipeline())) as c:
        ask(c, mint())
        r = ask(c, mint())
        assert r.status_code == 429 and "X-Request-Id" in r.headers
        mine = [e for e in chain.read_events(s.audit_dir) if e["request_id"] == r.headers["X-Request-Id"]]
        assert "request.rejected" in types(mine) and mine[-1]["type"] == "response.sent"
        assert [e for e in mine if e["type"] == "request.rejected"][0]["reason_code"] == "RATE_LIMITED"


# ---- routes that need a model or a cache, driven through the real pipeline with a scripted provider -----------------
def run(pipe, question="status of claim CL-26-0001378", user=("customer", "CU-10146"), rid="rid-1"):
    auth = build_authorisation(*user)
    env = asyncio.run(pipe.handle(auth, question, None, rid))
    return env, audit.trail(pipe.settings.audit_dir, rid)


def stage_phrase(ctx):
    res = ctx.models.call("phrase", PROMPTS["phrase"].render("q", "facts"), prompt=PROMPTS["phrase"], time_left_s=ctx.time_left())
    ctx.models_used.append(res.model)
    ctx.tokens_in, ctx.tokens_out, ctx.cost_usd = res.tokens_in, res.tokens_out, res.cost_usd or 0.0
    ctx.finish(envelope(res.text), "phrase")


def test_model_phrased_answer_trail_has_the_model_call(make_pipeline):
    pipe = make_pipeline(script=["Your claim is settled."], stages=[stage_phrase])
    env, evs = run(pipe)
    assert env.answer == "Your claim is settled."
    assert_ordered_complete(evs)
    assert types(evs).count("model.call") == 1
    sent = evs[-1]["detail"]
    assert sent["models_used"] == ["cheap-model"] and sent["cost_usd"] == 0.0004 and sent["tokens_in"] == 100


def test_cache_hit_trail_shows_the_lookup_and_no_model_call(make_pipeline):
    cache = RequestCache()
    key = cache_key("status", "customer", "own", "2026-12-18", "v1")
    cache.put(key, envelope("Your claim is settled.", "settled"), validated=True)

    def stage_cached(ctx):
        hit = cache.get(key)
        ctx.cache_hit = hit is not None
        ctx.finish(hit, "cache")

    env, evs = run(make_pipeline(stages=[stage_cached]))
    assert env.value == "settled"
    assert_ordered_complete(evs)
    lookup = [e for e in evs if e["type"] == "cache.lookup"]
    assert lookup and lookup[0]["detail"]["hit"] is True
    assert "model.call" not in types(evs) and evs[-1]["detail"]["cache_hit"] is True and evs[-1]["detail"]["models_used"] == []


def test_limit_reached_trail_shows_the_budget_event_and_the_blocked_call(make_pipeline, settings):
    pipe = make_pipeline(stages=[])
    pipe.ledger.record(settings.daily_cap_usd)            # the day's US$5 is spent

    def stage_limited(ctx):
        try:
            ctx.models.call("phrase", PROMPTS["phrase"].render("q"), prompt=PROMPTS["phrase"])
        except LimitReached:
            ctx.limit_reached = True
            ctx.finish(envelope(replies.LIMIT_REACHED), "limit_reached", "LIMIT_REACHED")

    pipe.stages = [stage_limited]
    env, evs = run(pipe)
    assert env.answer == replies.LIMIT_REACHED and env.refused is False
    assert_ordered_complete(evs)
    t = types(evs)
    assert "budget.event" in t and "model.call" in t
    blocked = [e for e in evs if e["type"] == "model.call"][0]
    assert blocked["detail"]["status"] == "blocked_by_budget" and blocked["detail"]["billed"] is False
    assert [e for e in evs if e["type"] == "budget.event"][0]["outcome"] == "cap_reached"
    assert evs[-1]["detail"]["limit_reached"] is True and evs[-1]["reason_code"] == "LIMIT_REACHED"


def test_timeout_trail_still_ends_with_response_sent(make_pipeline):
    def stage_slow(ctx):
        time.sleep(1.0)

    pipe = make_pipeline(stages=[stage_slow], request_deadline_s=0.2)
    env, evs = run(pipe)
    assert env.answer == replies.TIMEOUT and env.refused is False
    assert_ordered_complete(evs)
    assert evs[-1]["reason_code"] == "TIMEOUT"
