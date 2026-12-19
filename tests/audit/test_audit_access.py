"""T115: every /audit/* and /logs route needs an administrator-type token; each attempt is an `admin.access` event; no response or log
line holds a token, a question or an answer."""
import json

import pytest

from audit_helpers import ask, bearer
from lanesure.audit import chain
from lanesure.logging import redact

ROUTES = ["/audit/events", "/audit/usage", "/audit/verify", "/audit/register", "/audit/caller?user_id=CU-10146", "/audit/requests/abc", "/logs"]


def access_events(client):
    return [e for e in chain.read_events(client.settings.audit_dir) if e["type"] == "admin.access"]


@pytest.mark.parametrize("path", ROUTES)
def test_no_token_user_token_and_application_token_get_401(app_client, mint, path):
    for headers in ({}, bearer(mint()), bearer(mint(typ="application")), bearer("garbage")):
        r = app_client.get(path, headers=headers)
        assert r.status_code == 401 and r.json() == {"detail": "Unauthorized"}
    assert app_client.post(path.split("?")[0], headers=bearer(mint(typ="administrator", sub="alice"))).status_code in (404, 405)


@pytest.mark.parametrize("path", ROUTES)
def test_an_administrator_token_is_accepted_and_the_token_is_never_echoed(app_client, mint, path):
    tok = mint(typ="administrator", sub="alice")
    r = app_client.get(path, headers=bearer(tok))
    assert r.status_code == 200 and tok not in r.text and "X-Request-Id" in r.headers
    assert "Authorization" not in r.headers


def test_each_attempt_success_or_failure_is_an_admin_access_event(app_client, mint):
    admin = mint(typ="administrator", sub="alice")
    app_client.get("/audit/usage", headers=bearer(admin))
    app_client.get("/audit/usage", headers=bearer(mint()))                  # a user token: denied
    app_client.get("/audit/events")                                         # none
    app_client.get("/audit/register", headers=bearer("garbage"))
    evs = access_events(app_client)
    assert [(e["detail"]["endpoint"], e["detail"]["success"]) for e in evs] == [
        ("/audit/usage", True), ("/audit/usage", False), ("/audit/events", False), ("/audit/register", False)]
    assert evs[0]["detail"]["actor"] == "alice" and "actor" not in evs[1]["detail"]
    assert all(e["detail"]["client_hash"] for e in evs) and evs[0]["outcome"] == "ok" and evs[1]["outcome"] == "denied"
    blob = json.dumps(list(chain.read_events(app_client.settings.audit_dir)))
    assert admin not in blob and "garbage" not in blob


def test_caller_lookup_works_and_the_id_is_not_written_to_the_audit_trail(app_client, mint):
    r = ask(app_client, mint())
    rid = r.headers["X-Request-Id"]
    out = app_client.get("/audit/caller?user_id=CU-10146", headers=bearer(mint(typ="administrator", sub="alice"))).json()
    assert rid in out["requests"] and len(out["caller_hash"]) == 32 and "CU-10146" not in out["caller_hash"]
    assert "CU-10146" not in open(next(app_client.settings.audit_dir.glob("events-*.jsonl"))).read()
    none = app_client.get("/audit/caller?user_id=CU-00000", headers=bearer(mint(typ="administrator", sub="alice"))).json()
    assert none["requests"] == []


def test_logs_have_no_question_answer_or_key_strings(app_client, mint):
    marker = "ZEBRAQUARTZ-77"
    user = mint()
    r = ask(app_client, user, f"What is the status of my claim CL-26-0001378? {marker}")
    answer = r.json()["answer"]
    lines = app_client.get("/logs?limit=500", headers=bearer(mint(typ="administrator", sub="alice"))).json()["lines"]
    assert lines
    for ln in lines:
        assert marker not in ln and answer not in ln and user not in ln and "eyJ" not in ln and "Bearer" not in ln
        json.loads(ln)                                                      # each line is one structured request summary
    assert any(r.headers["X-Request-Id"] in ln for ln in lines)


def test_redaction_removes_anything_key_like():
    dirty = 'Bearer abcdef eyJhbGciOiJFZERTQSJ9.payload.sig sk-abcdefghijklmnop -----BEGIN PRIVATE KEY-----'
    clean = redact(dirty)
    assert "eyJ" not in clean and "sk-abc" not in clean and "Bearer" not in clean and "BEGIN" not in clean


def test_the_admin_page_is_static_and_carries_no_data(app_client):
    page = app_client.get("/admin/audit")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"] and "script-src 'self'" in page.headers["content-security-policy"]
    assert "CL-26" not in page.text and "ST-0" not in page.text
    js = app_client.get("/admin/audit.js")
    assert js.status_code == 200 and "localStorage" not in js.text and "document.cookie" not in js.text
    assert "sessionStorage.setItem" not in js.text and "sessionStorage.removeItem" not in js.text      # may read the tab's login session, never write one
