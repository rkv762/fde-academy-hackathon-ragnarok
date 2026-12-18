"""T112: the usage report equals the spend ledger, cost per answer comes from events, and a restart rebuilds the ledger from the
day's `model.call` events so the cap is not reset."""
import asyncio
import os
import stat

import pytest

from audit_helpers import CHAIN, FakeResp, bearer, scripted
from lanesure.audit import events as audit, usage
from lanesure.llm.budget import SpendLedger
from lanesure.llm.client import LimitReached, ModelClient
from lanesure.llm.prompts import PROMPTS
from lanesure.security.access import build_authorisation


def run_calls(pipe, n, costs=None):
    for i in range(n):
        tok = audit.begin(pipe.settings.audit_dir, f"u-{i}", "h", "customer", "salt")
        try:
            pipe.models.call("phrase", PROMPTS["phrase"].render("q"), prompt=PROMPTS["phrase"])
            audit.note("response.sent", route="phrase", refused=False, models_used=["cheap-model"], cost_usd=0.0004, latency_ms=5)
        finally:
            audit.end(tok)


def test_usage_totals_equal_the_ledger(make_pipeline):
    pipe = make_pipeline(script=[FakeResp("{}", 0.0004), FakeResp("{}", 0.0011), FakeResp("{}", 0.0007, tin=300, tout=50)])
    run_calls(pipe, 3)
    u = usage.summarise(pipe.settings.audit_dir, cap_usd=5.0)
    snap = pipe.ledger.snapshot()
    assert u["model_calls"] == 3 and u["billed_calls"] == snap["calls"] == 3
    assert u["cost_usd"] == pytest.approx(snap["spend_usd"]) == pytest.approx(0.0022)
    assert u["tokens_in"] == 100 + 100 + 300 and u["tokens_out"] == 20 + 20 + 50
    assert u["cost_reported_usd"] == pytest.approx(0.0022) and u["cost_estimated_usd"] == 0 and u["estimated_calls"] == 0
    assert u["by_model"]["cheap-model"]["calls"] == 3 and u["by_model"]["cheap-model"]["cost_usd"] == pytest.approx(0.0022)
    assert u["cap"]["spend_usd"] == pytest.approx(0.0022) and u["cap"]["remaining_usd"] == pytest.approx(5.0 - 0.0022)


def test_cost_per_answer_is_computed_from_events(make_pipeline):
    pipe = make_pipeline(script=[FakeResp("{}", 0.002)])
    run_calls(pipe, 4)
    u = usage.summarise(pipe.settings.audit_dir)
    assert u["answered"] == 4 and u["cost_per_answer_usd"] == pytest.approx(0.008 / 4)
    assert u["by_route"]["phrase"]["requests"] == 4 and u["by_route"]["phrase"]["model_calls"] == 4
    assert u["by_role"]["customer"]["requests"] == 4


def test_estimated_cost_is_reported_separately(make_pipeline):
    pipe = make_pipeline(script=[FakeResp("{}", cost=None, tin=1_000_000, tout=0), FakeResp("{}", 0.01)])
    pipe.models.prices = {"cheap-model": (0.3, 0.9)}
    run_calls(pipe, 2)
    u = usage.summarise(pipe.settings.audit_dir)
    assert u["estimated_calls"] == 1 and u["cost_estimated_usd"] == pytest.approx(0.3) and u["cost_reported_usd"] == pytest.approx(0.01)
    assert u["cost_usd"] == pytest.approx(pipe.ledger.snapshot()["spend_usd"])


def test_rules_only_and_cache_shares(make_pipeline):
    pipe = make_pipeline()
    auth = build_authorisation("customer", "CU-10146")
    for i in range(3):
        asyncio.run(pipe.handle(auth, "What is the status of my claim CL-26-0001378?", None, f"r{i}"))
    u = usage.summarise(pipe.settings.audit_dir)
    assert u["requests"] == 3 and u["answered"] == 3 and u["rules_only_share"] == 1.0 and u["model_calls"] == 0
    assert u["cost_usd"] == 0 and u["cost_per_answer_usd"] == 0


def test_usage_route_requires_an_administrator_token_and_matches(app_client, mint):
    run_calls(app_client.pipe, 2)
    r = app_client.get("/audit/usage", headers=bearer(mint(typ="administrator", sub="alice")))
    assert r.status_code == 200
    body = r.json()
    assert body["cost_usd"] == pytest.approx(app_client.pipe.ledger.snapshot()["spend_usd"])
    assert app_client.get("/audit/usage", headers=bearer(mint())).status_code == 401


def test_restart_rebuilds_the_ledger_from_events_and_the_cap_is_not_reset(make_pipeline, settings):
    pipe = make_pipeline(script=[FakeResp("{}", 0.4)], daily_cap_usd=1.0)
    run_calls(pipe, 2)                                           # US$0.80 spent
    spent = pipe.ledger.snapshot()["spend_usd"]
    os.remove(settings.ledger_file)                              # the ledger file is lost in the restart
    audit.reset()
    pipe2 = make_pipeline(script=[FakeResp("{}", 0.4)], daily_cap_usd=1.0)
    snap = pipe2.ledger.snapshot()
    assert snap["spend_usd"] == pytest.approx(spent) == pytest.approx(0.8) and snap["calls"] == 2
    run_calls(pipe2, 1)                                          # US$1.20 would pass the cap: the third call is made (0.8 + 0.4 > 1.0 only after)
    with pytest.raises(LimitReached):
        run_calls(pipe2, 1)
    assert usage.summarise(pipe2.settings.audit_dir, cap_usd=1.0)["cost_usd"] == pytest.approx(pipe2.ledger.snapshot()["spend_usd"])


def test_rebuild_keeps_the_larger_of_the_file_and_the_events(tmp_path):
    led = SpendLedger(tmp_path / "l.json", 5.0)
    led.record(2.0)                                              # a ledger file with spend, but no events at all (audit files lost)
    led2 = SpendLedger(tmp_path / "l.json", 5.0)
    out = led2.rebuild_from_audit(tmp_path / "empty-audit")
    assert out["spend_usd"] == 2.0 and out["failed_safe"] is False


def test_unreadable_audit_files_fail_safe_to_the_cap(make_pipeline, settings):
    pipe = make_pipeline(script=[FakeResp("{}", 0.1)])
    run_calls(pipe, 1)
    d = settings.audit_dir
    d.chmod(0)
    try:
        led = SpendLedger(settings.ledger_file.with_name("other.json"), 5.0)
        out = led.rebuild_from_audit(d)
    finally:
        d.chmod(stat.S_IRWXU)
    assert out["failed_safe"] is True and led.allow() is False
