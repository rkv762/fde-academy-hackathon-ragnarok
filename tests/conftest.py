"""Shared fixtures: the three roles' Authorisation objects, known ids from the claims database (read-only),
and a client for the API with a stand-in identity so tests need no real token (security tests use real tokens)."""
from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

import pytest

# Tests never write the audit trail or the spend ledger into the repository: point them at a throw-away directory.
_AUDIT_TMP = tempfile.mkdtemp(prefix="lanesure-audit-")
os.environ["AUDIT_DIR"] = _AUDIT_TMP
os.environ["LEDGER_FILE"] = str(Path(_AUDIT_TMP) / "ledger.json")

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "database" / "lanesure_claims.db"

# Known ids, taken from data/database/lanesure_claims.db (claims, policies, customers, staff).
KNOWN = {
    "customer_a": "CU-10146",       # owns CL-26-0001378 (settled)
    "claim_a": "CL-26-0001378",
    "customer_b": "CU-11638",       # owns CL-26-0004167, a different customer from customer_a
    "claim_b": "CL-26-0004167",
    "fraud_claim": "CL-26-0003648",  # fraud_flag = 1
    "fraud_owner": "CU-10379",
    "phone_claim": "CL-26-0004577",
    "phone_owner": "CU-10433",
    "phone_last4": "8483",
    "executive": "ST-003",
    "manager": "ST-031",
}


@pytest.fixture(scope="session")
def known() -> dict:
    return dict(KNOWN)


@pytest.fixture(scope="session")
def db_path() -> Path:
    assert DB_PATH.exists(), "claims database missing from data/database"
    return DB_PATH


@pytest.fixture()
def ro_conn(db_path):
    from lanesure.security.sql import connect

    conn = connect(db_path)
    yield conn
    conn.close()


@pytest.fixture()
def customer_auth(known):
    from lanesure.security.access import build_authorisation

    return build_authorisation("customer", known["customer_a"])


@pytest.fixture()
def executive_auth(known):
    from lanesure.security.access import build_authorisation

    return build_authorisation("claims_executive", known["executive"])


@pytest.fixture()
def manager_auth(known):
    from lanesure.security.access import build_authorisation

    return build_authorisation("claims_manager", known["manager"])


# ---- API client with a stand-in identity (real signed tokens are tested in tests/security) ----
FAKE_PREFIX = "Bearer fake|"


def fake_header(role: str, sub: str, typ: str = "user") -> dict:
    return {"Authorization": f"{FAKE_PREFIX}{typ}|{role}|{sub}"}


@pytest.fixture()
def api_client(tmp_path, monkeypatch):
    """A test client whose verifier accepts only 'Bearer fake|<type>|<role>|<sub>' (fails closed otherwise)."""
    from fastapi.testclient import TestClient

    from lanesure.api import create_app
    from lanesure.auth.tokens import AuthError, Credential

    def verifier(authorization: str | None, **_):
        if not authorization or not authorization.startswith(FAKE_PREFIX):
            raise AuthError("bad")
        typ, role, sub = authorization[len(FAKE_PREFIX):].split("|")
        return Credential(sub=sub, typ=typ, role=role or None, jti=f"jti-{sub}", scope="ask")

    monkeypatch.setenv("AUDIT_DIR", str(tmp_path / "audit"))
    app = create_app(verifier=verifier)
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="session")
def built_index():
    """Build the public index once per test run (OCR and speech results are cached by file hash)."""
    from pathlib import Path

    from lanesure.ingest.run import build

    import os

    from lanesure.settings import load_env_file

    load_env_file()  # picks up SIU_PDF_KEY from the gitignored app/.env so a local run never replaces a protected index
    root = Path(__file__).resolve().parents[1]
    # When SIU_PDF_KEY is set (a local protected build), tests build protected so the investigation scenario can run.
    key = os.environ.get("SIU_PDF_KEY")
    return build(root / "data" / "documents", root / ".index", protected=bool(key), siu_key=key or None)


# ---- the real answer engine on the real data room (used by the answer and payout tests) ----
@pytest.fixture(scope="session")
def pipe(built_index):
    from lanesure.pipeline import Pipeline
    from lanesure.settings import load_settings

    p = Pipeline(load_settings())
    assert p.engine is not None, "index or database missing"
    return p


@pytest.fixture(scope="session")
def ask(pipe):
    import asyncio

    from lanesure.security.access import build_authorisation

    def _ask(role, uid, q, conv=None):
        return asyncio.run(pipe.handle(build_authorisation(role, uid), q, conv, "t"))
    return _ask
