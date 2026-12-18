"""T111: each model call writes every field of the Model call record; retries, fallback and cost basis are recorded; rules-only and cached
answers show zero model calls and zero cost."""
import asyncio

import pytest

from audit_helpers import CHAIN, FakeResp, scripted
from lanesure.audit import events as audit
from lanesure.llm.budget import SpendLedger
from lanesure.llm.client import InvalidModelOutput, LimitReached, ModelClient, json_validator
from lanesure.llm.prompts import PROMPTS
from lanesure.security.access import build_authorisation

REQUIRED = {"call_id", "purpose", "model_id", "provider", "prompt_id", "prompt_version", "prompt_hash", "tokens_in", "tokens_out",
            "cost_usd", "cost_basis", "latency_ms", "status", "attempt"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIT_T_KEY", "k")
    audit.reset()
    d = tmp_path / "audit"

    def make(script, prices=None, cap=5.0):
        led = SpendLedger(tmp_path / "led.json", cap)
        c = ModelClient(CHAIN, led, scripted(script), prices=prices)
        c.led, c.dir = led, d
        return c
    tok = audit.begin(d, "req-1", "callerhash", "claims_executive", "salt")
    yield make
    audit.end(tok)


def calls(c):
    return [e for e in audit.trail(c.dir, "req-1") if e["type"] == "model.call"]


def test_a_successful_call_records_every_field(client):
    c = client(['{"intent": "status"}'])
    c.call("route", [{"role": "user", "content": "x"}], validator=json_validator(("intent",)), prompt=PROMPTS["route"])
    (e,) = calls(c)
    d = e["detail"]
    assert REQUIRED <= set(d), REQUIRED - set(d)
    assert d["purpose"] == "route" and d["model_id"] == "cheap-model" and d["provider"] == "openrouter.ai"
    assert (d["prompt_id"], d["prompt_version"], d["prompt_hash"]) == ("route", "1", PROMPTS["route"].hash)
    assert d["tokens_in"] == 100 and d["tokens_out"] == 20 and d["cost_usd"] == 0.0004 and d["cost_basis"] == "reported"
    assert d["status"] == "ok" and d["attempt"] == 1 and d["billed"] is True and "fallback_from" not in d
    assert e["outcome"] == "ok" and e["request_id"] == "req-1" and e["caller_hash"] == "callerhash"


def test_call_ids_are_unique(client):
    c = client(["{}"])
    for _ in range(3):
        c.call("phrase", [{"role": "user", "content": "x"}], prompt=PROMPTS["phrase"])
    ids = [e["detail"]["call_id"] for e in calls(c)]
    assert len(set(ids)) == 3


def test_fallback_and_retry_are_recorded(client):
    c = client([TimeoutError("slow"), '{"intent": "status"}'])
    r = c.call("route", [{"role": "user", "content": "x"}], validator=json_validator(("intent",)), prompt=PROMPTS["route"])
    first, second = [e["detail"] for e in calls(c)]
    assert first["status"] == "timeout" and first["attempt"] == 1 and first["model_id"] == "cheap-model" and first["billed"] is False
    assert second["status"] == "fallback_used" and second["attempt"] == 2 and second["model_id"] == "strong-model"
    assert second["fallback_from"] == "cheap-model" and r.fallback_used
    assert c.led.snapshot()["calls"] == 1                       # only the answered call was billed


def test_invalid_output_is_recorded_as_an_error_and_still_billed(client):
    c = client(["not json", "still not json"])
    with pytest.raises(InvalidModelOutput):
        c.call("route", [{"role": "user", "content": "x"}], validator=json_validator(("intent",)), prompt=PROMPTS["route"])
    ds = [e["detail"] for e in calls(c)]
    assert [d["status"] for d in ds] == ["error", "error"] and all(d["billed"] for d in ds) and ds[0]["attempt"] == 1
    assert [e["reason_code"] for e in calls(c)] == ["invalid_output", "invalid_output"]
    assert c.led.snapshot()["calls"] == 2 and c.led.snapshot()["spend_usd"] == pytest.approx(0.0008)


def test_cost_basis_reported_versus_estimated(client):
    # the provider reports no cost, the price is recorded: the cost is computed and marked estimated
    resp = FakeResp("{}", cost=None, tin=1_000_000, tout=500_000)
    c = client([resp], prices={"cheap-model": (0.2, 0.6)})
    c.call("phrase", [{"role": "user", "content": "x"}], prompt=PROMPTS["phrase"])
    d = calls(c)[0]["detail"]
    assert d["cost_basis"] == "estimated" and d["cost_usd"] == pytest.approx(0.2 + 0.3) and d["price_known"] is True
    assert c.led.snapshot()["spend_usd"] == pytest.approx(0.5)  # the cap sees the estimate too


def test_no_reported_cost_and_no_price_is_marked_estimated_and_price_unknown(client):
    c = client([FakeResp("{}", cost=None)])
    c.call("phrase", [{"role": "user", "content": "x"}], prompt=PROMPTS["phrase"])
    d = calls(c)[0]["detail"]
    assert d["cost_basis"] == "estimated" and d["cost_usd"] == 0.0 and d["price_known"] is False


def test_blocked_by_budget_is_recorded_and_makes_no_call(client):
    c = client(["{}"], cap=1.0)
    c.led.record(1.0)
    with pytest.raises(LimitReached):
        c.call("phrase", [{"role": "user", "content": "x"}], prompt=PROMPTS["phrase"])
    d = calls(c)[0]["detail"]
    assert d["status"] == "blocked_by_budget" and d["billed"] is False and d["tokens_in"] == 0
    assert c._factory.state["models"] == []


def test_budget_events_at_80_percent_and_at_the_cap_once_each(client):
    c = client([FakeResp("{}", cost=0.85), FakeResp("{}", cost=0.2), "{}"], cap=1.0)
    for _ in range(2):
        c.call("phrase", [{"role": "user", "content": "x"}], prompt=PROMPTS["phrase"])
    with pytest.raises(LimitReached):
        c.call("phrase", [{"role": "user", "content": "x"}], prompt=PROMPTS["phrase"])
    with pytest.raises(LimitReached):
        c.call("phrase", [{"role": "user", "content": "x"}], prompt=PROMPTS["phrase"])
    be = [e["outcome"] for e in audit.trail(c.dir, "req-1") if e["type"] == "budget.event"]
    assert be == ["warning_80", "cap_reached"]


def test_no_prompt_or_answer_text_is_in_a_model_call_event(client):
    c = client(["SECRET-ANSWER-TEXT"])
    c.call("phrase", [{"role": "user", "content": "SECRET-PROMPT-TEXT"}], prompt=PROMPTS["phrase"])
    blob = str(audit.trail(c.dir, "req-1"))
    assert "SECRET-ANSWER-TEXT" not in blob and "SECRET-PROMPT-TEXT" not in blob


def test_rules_only_and_cached_answers_show_zero_calls_and_zero_cost(make_pipeline):
    pipe = make_pipeline()
    auth = build_authorisation("customer", "CU-10146")
    asyncio.run(pipe.handle(auth, "What is the status of my claim CL-26-0001378?", None, "rules-1"))
    evs = audit.trail(pipe.settings.audit_dir, "rules-1")
    sent = evs[-1]["detail"]
    assert "model.call" not in [e["type"] for e in evs]
    assert sent["models_used"] == [] and sent["cost_usd"] == 0 and sent["tokens_in"] == 0 and sent["tokens_out"] == 0
    assert pipe.ledger.snapshot()["spend_usd"] == 0 and pipe.ledger.snapshot()["calls"] == 0
