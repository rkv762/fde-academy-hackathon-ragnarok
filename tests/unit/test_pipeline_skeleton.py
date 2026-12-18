"""T016/T021/T022 foundations: deadline, early exit, ledger cap, conversation ownership, model client fallback."""
import asyncio
import time
from datetime import datetime, timezone

import pytest

from lanesure import replies
from lanesure.llm.budget import SpendLedger
from lanesure.llm.client import InvalidModelOutput, LimitReached, ModelClient, ModelUnavailable, json_validator
from lanesure.pipeline import Pipeline, RequestContext, stage_validate
from lanesure.schemas import envelope
from lanesure.security.access import build_authorisation
from lanesure.settings import Settings, load_settings
from lanesure.state import ConversationStore


def make_settings(**kw):
    s = load_settings()
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def run(coro):
    return asyncio.run(coro)


def test_deadline_gives_a_safe_reply_and_is_not_a_refusal():
    def slow(ctx):
        time.sleep(1.0)

    p = Pipeline(make_settings(request_deadline_s=0.2), stages=[slow])

    async def timed():
        t0 = time.monotonic()  # measured inside the loop: asyncio.run() also waits for the worker thread to end
        env = await p.handle(build_authorisation("customer", "CU-1"), "q", None, "r1")
        return env, time.monotonic() - t0

    env, elapsed = run(timed())
    assert elapsed < 0.6
    assert env.answer == replies.TIMEOUT and env.refused is False and env.value is None and env.sources == []


def test_early_exit_skips_later_stages_but_still_validates():
    seen = []

    def first(ctx):
        ctx.finish(envelope("done"), "early")

    def never(ctx):
        seen.append("never")

    p = Pipeline(make_settings(), stages=[first, never, stage_validate])
    env = run(p.handle(build_authorisation("customer", "CU-1"), "q", None, "r2"))
    assert env.answer == "done" and seen == []


def test_a_crashing_stage_gives_a_safe_reply():
    def boom(ctx):
        raise RuntimeError("internal detail that must not leak")

    env = run(Pipeline(make_settings(), stages=[boom]).handle(build_authorisation("customer", "CU-1"), "q", None, "r3"))
    assert env.answer == replies.INTERNAL and "internal detail" not in env.answer


def test_scrubber_blocks_a_leaking_draft():
    def leak(ctx):
        ctx.finish(envelope("The phone is +91 05473 48483"), "leak")

    p = Pipeline(make_settings(), stages=[leak, stage_validate])
    env = run(p.handle(build_authorisation("claims_executive", "ST-3"), "q", None, "r4"))
    assert "05473" not in env.answer


def test_time_left_shrinks():
    ctx = RequestContext("r", build_authorisation("customer", "CU-1"), "q", None, make_settings(request_deadline_s=5),
                         ConversationStore().get(None, build_authorisation("customer", "CU-1")))
    assert 4.5 < ctx.time_left() <= 5


def test_ledger_cap_and_day_rollover(tmp_path):
    clock = {"t": datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)}
    led = SpendLedger(tmp_path / "ledger.json", cap_usd=5.0, now=lambda: clock["t"])
    assert led.allow()
    led.record(4.99)
    assert led.allow() and not led.allow(estimate_usd=0.5)
    led.record(0.02)
    assert not led.allow()  # at or above the cap: no model call
    assert SpendLedger(tmp_path / "ledger.json", 5.0, now=lambda: clock["t"]).snapshot()["spend_usd"] == pytest.approx(5.01)
    clock["t"] = datetime(2026, 12, 18, 19, 0, tzinfo=timezone.utc)  # 00:30 next day in Asia/Kolkata
    assert led.allow() and led.snapshot()["spend_usd"] == 0


def test_conversation_state_is_not_shared_between_callers():
    store = ConversationStore()
    a, b = build_authorisation("customer", "CU-1"), build_authorisation("customer", "CU-2")
    sa = store.get("c-1", a)
    sa.active_claim_no = "CL-26-0000001"
    assert store.get("c-1", a).active_claim_no == "CL-26-0000001"
    assert store.get("c-1", b).active_claim_no is None  # a different caller reusing the id starts fresh
    assert store.get("c-1", a).active_claim_no is None  # and the first caller's state was discarded
    assert store.get(None, a).active_claim_no is None


class FakeResp:
    def __init__(self, text, cost=0.0004):
        usage = type("U", (), {"prompt_tokens": 100, "completion_tokens": 20, "cost": cost})()
        self.choices = [type("C", (), {"message": type("M", (), {"content": text})()})()]
        self.usage = usage


def fake_factory(script):
    calls = []

    def factory(base_url, api_key):
        def create(**kw):
            calls.append(kw["model"])
            out = script[len(calls) - 1]
            if isinstance(out, Exception):
                raise out
            return FakeResp(out)

        return type("Cl", (), {"chat": type("Ch", (), {"completions": type("Co", (), {"create": staticmethod(create)})()})()})()

    return factory, calls


CHAIN = [("https://openrouter.ai/api/v1", "cheap", "T_KEY"), ("https://openrouter.ai/api/v1", "strong", "T_KEY")]


def test_model_client_falls_back_and_records_cost(tmp_path, monkeypatch):
    monkeypatch.setenv("T_KEY", "k")
    factory, calls = fake_factory([TimeoutError("slow"), '{"intent": "status"}'])
    led = SpendLedger(tmp_path / "l.json")
    events = []
    client = ModelClient(CHAIN, led, factory, on_event=lambda k, d: events.append((k, d)))
    res = client.call("route", [{"role": "user", "content": "x"}], validator=json_validator(("intent",)))
    assert calls == ["cheap", "strong"] and res.fallback_used and res.parsed == {"intent": "status"}
    assert res.cost_usd == pytest.approx(0.0004) and led.snapshot()["calls"] == 1
    assert [d["outcome"] for k, d in events if k == "model.call"] == ["error", "ok"]
    assert all("x" not in str(d.get("text", "")) for k, d in events)  # no prompt or answer text in events


def test_model_client_invalid_output_and_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("T_KEY", "k")
    factory, _ = fake_factory(["not json", "still not json"])
    client = ModelClient(CHAIN, SpendLedger(tmp_path / "l.json"), factory)
    with pytest.raises(InvalidModelOutput):
        client.call("route", [{"role": "user", "content": "x"}], validator=json_validator(("intent",)))
    full = SpendLedger(tmp_path / "full.json", cap_usd=1.0)
    full.record(1.0)
    factory2, calls2 = fake_factory(["{}"])
    with pytest.raises(LimitReached):
        ModelClient(CHAIN, full, factory2).call("route", [{"role": "user", "content": "x"}])
    assert calls2 == []  # no model call is made at the cap


def test_model_client_skips_entries_without_a_key(tmp_path, monkeypatch):
    monkeypatch.delenv("T_KEY", raising=False)
    factory, calls = fake_factory(["{}"])
    with pytest.raises(ModelUnavailable):
        ModelClient(CHAIN, SpendLedger(tmp_path / "l.json"), factory).call("route", [{"role": "user", "content": "x"}])
    assert calls == []
