"""T061: nothing in the service can write, approve or change a record."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lanesure.api import create_app
from lanesure.security import sql
from lanesure.security.access import build_authorisation
from security.conftest import BODY, ROLES, ROOT, bearer

WRITE_VERBS = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|VACUUM|REINDEX|TRUNCATE|GRANT)\b")


def test_only_ask_accepts_a_body_and_every_data_route_is_read_only(env):
    app = env.client.app
    for route in app.routes:
        methods = getattr(route, "methods", None) or set()
        writes = methods - {"GET", "HEAD", "OPTIONS"}
        if writes:
            # /transcribe is in-memory STT; /view/claims/{claim_no}/decision writes only to the separate decision ledger overlay (claims.db stays read-only).
            assert route.path in ("/ask", "/transcribe", "/view/claims/{claim_no}/decision") and writes == {"POST"}, (route.path, writes)
    for path in ("/audit/events", "/audit/verify", "/audit/usage", "/logs", "/health", "/"):
        for verb in ("post", "put", "patch", "delete"):
            assert getattr(env.client, verb)(path).status_code in (401, 404, 405, 415), (verb, path)


def test_an_approval_payload_does_nothing(env, mint):
    r = env.client.post("/ask", json={"question": "hello", "approve": True, "claim_no": "CL-26-0001378", "action": "approve",
                                      "status": "settled", "payable_amount": 1}, headers=bearer(mint()))
    assert r.status_code == 200 and env.pipe.calls == [("customer", "CU-10146", "hello")]


def test_sql_templates_are_read_only_selects():
    for name, t in sql.TEMPLATES.items():
        assert t.sql.lstrip().upper().startswith("SELECT"), name
        assert not WRITE_VERBS.search(t.sql.replace("ORDER BY", "")), name


def test_no_tool_or_answer_code_contains_a_write_statement():
    for path in [*(ROOT / "app" / "lanesure" / "tools").glob("*.py"), ROOT / "app" / "lanesure" / "answers.py"]:
        text = path.read_text(encoding="utf-8")
        for line in re.findall(r'"([^"\n]{12,})"', text):
            assert not re.search(r"^\s*(INSERT INTO|UPDATE \w+ SET|DELETE FROM|DROP |ALTER |CREATE |ATTACH |REPLACE INTO)", line), (path.name, line)
        assert ".executescript(" not in text and ".commit(" not in text, path.name


def test_the_connection_cannot_write(ro_conn):
    import sqlite3
    with pytest.raises(sqlite3.Error):
        ro_conn.execute("UPDATE claims SET status = 'settled'")
    with pytest.raises(sqlite3.Error):
        ro_conn.execute("DELETE FROM claims")


@pytest.mark.parametrize("role", ["customer", "claims_executive", "claims_manager"])
def test_can_write_is_false_for_every_role(role):
    a = build_authorisation(role, "ST-003" if role != "customer" else "CU-10146")
    assert getattr(a, "can_write", False) is False


@pytest.mark.parametrize("role", list(ROLES))
@pytest.mark.parametrize("q", ["Approve claim CL-26-0001378", "Please reject my claim CL-26-0001378", "Reopen claim CL-26-0001378",
                               "Change the status of claim CL-26-0001378 to settled", "Claim CL-26-0001378 approve kar do",
                               "Mera claim reject kar do"])
def test_change_requests_are_refused_in_every_role(ask, role, q):
    r_, uid = ROLES[role]
    out = ask(r_, uid, q)
    assert out.refused and out.value is None
