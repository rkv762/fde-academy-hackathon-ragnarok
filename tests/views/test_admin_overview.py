"""T040 (specs/002-role-workspaces, FR-017): the administrator overview. Figures equal the audit usage report, the chain status equals
verification, only administrator tokens may read it, and it never carries claim data, question text, answer text or personal data."""
import json
import re

import pytest

from audit_helpers import bearer
from lanesure.audit import events as audit

MARK = "ZEBRAQUARTZ-55"


@pytest.fixture()
def tok(mint):
    return {"admin": mint(typ="administrator", sub="alice"), "user": mint(sub="CU-10146", role="customer"),
            "exec": mint(sub="ST-003", role="claims_executive"), "app": mint(typ="application", sub="scorer")}


def overview(client, token):
    return client.get("/admin/overview", headers=bearer(token) if token else {})


def traffic(client, tok):
    ask = lambda t, q: client.post("/ask", json={"question": q}, headers=bearer(t))
    ask(tok["user"], f"What is the status of my claim CL-26-0001378? {MARK}")
    ask(tok["exec"], f"What is the phone number of the policyholder on claim CL-26-0004577? {MARK}")
    ask(tok["user"], "Please approve my claim CL-26-0001378")
    ask(tok["exec"], "Work out the payable amount on claim CL-26-0004802 under the policy terms.")


def test_only_an_administrator_token_may_read_the_overview(app_client, tok):
    bodies = set()
    for t in (None, "garbage", tok["user"], tok["exec"], tok["app"]):
        r = overview(app_client, t)
        assert r.status_code == 401
        bodies.add(r.content)
    assert len(bodies) == 1
    r = overview(app_client, tok["admin"])
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store" and r.headers["X-Request-Id"]


def test_each_read_is_an_admin_access_event(app_client, tok):
    from lanesure.audit import chain
    overview(app_client, tok["admin"])
    overview(app_client, tok["user"])
    ev = [e for e in chain.read_events(app_client.settings.audit_dir) if e["type"] == "admin.access" and e["detail"].get("endpoint") == "/admin/overview"]
    assert [e["detail"]["success"] for e in ev] == [True, False]


def test_overview_figures_equal_the_usage_report(app_client, tok):
    traffic(app_client, tok)
    ov = overview(app_client, tok["admin"]).json()
    us = app_client.get("/audit/usage", headers=bearer(tok["admin"])).json()
    u = ov["usage"]
    for k in ("requests", "answered", "refused", "rules_only_share", "model_calls", "cost_usd", "tokens_in", "tokens_out", "limit_reached_count"):
        assert u[k] == us[k], k
    assert u["requests"] >= 4 and u["refused"] >= 1 and u["cost_usd"] == 0 and u["cap"]["cap_usd"] == us["cap"]["cap_usd"]
    assert u["by_route"] == us["by_route"] and u["by_role"] == us["by_role"]


def test_chain_status_equals_verification(app_client, tok):
    traffic(app_client, tok)
    ov = overview(app_client, tok["admin"]).json()
    vr = app_client.get("/audit/verify", headers=bearer(tok["admin"])).json()
    assert ov["chain"]["ok"] is True and ov["chain"]["ok"] == vr["ok"] and ov["chain"]["files"] == vr["files"] and ov["chain"]["first_break"] is None


def test_health_register_and_timestamps(app_client, tok):
    ov = overview(app_client, tok["admin"]).json()
    assert ov["health"]["status"] == "ok" and ov["health"]["engine_ready"] is True and ov["health"]["audit_writable"] is True
    assert ov["register"]["fingerprint"] and isinstance(ov["register"]["models"], int) and ov["register"]["prompts"] >= 3
    assert re.match(r"\d{4}-\d{2}-\d{2}T", ov["generated_at"]) and ov["as_of_date"] == "2026-12-18" and re.match(r"\d{4}-\d{2}-\d{2}$", ov["day"])


def test_recent_alerts_are_listed_with_type_and_time_only(app_client, tok):
    audit.emit(app_client.settings.audit_dir, "security.alert", alert_type="denied_access", window=60, count=7)
    ov = overview(app_client, tok["admin"]).json()
    assert ov["alerts"]["count"] >= 1
    a = ov["alerts"]["recent"][0]
    assert set(a) <= {"ts", "alert_type", "count"} and a["alert_type"] == "denied_access" and a["count"] == 7


def test_the_overview_carries_no_claim_data_question_text_or_personal_data(app_client, tok):
    traffic(app_client, tok)
    text = overview(app_client, tok["admin"]).text
    assert MARK not in text and "8483" not in text and "05473" not in text and "@example" not in text
    assert not re.search(r"CL-\d\d-\d{7}", text), "no claim numbers in the overview"
    low = text.lower()
    for bad in ("claim_no", "payable_amount", "phone", "email", "question", "answer", "full_name", "aadhaar"):
        assert f'"{bad}"' not in low, bad
    assert not re.search(r"\d{10,}", re.sub(r"[0-9a-f]{16,}", "", text))        # no phone-length digit runs (hashes removed)


def test_the_view_api_still_refuses_administrator_tokens(app_client, tok):
    for path in ("/view/me", "/view/claims", "/view/summary"):
        assert app_client.get(path, headers=bearer(tok["admin"])).status_code == 401
