"""Real signed tokens for the security tests: throw-away Ed25519 keys made per test session, never stored."""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from audit_helpers import protected_index_readable
from lanesure.api import create_app
from lanesure.auth.issue import generate_keypair, issue_token
from lanesure.schemas import envelope
from lanesure.settings import Settings

ISS, AUD = "lanesure-test-issuer", "lanesure-assistant"


class StubPipeline:
    """Records every call so tests can prove a rejected request reached nothing."""

    def __init__(self):
        self.calls = []

    async def handle(self, auth, question, conversation_id, request_id):
        self.calls.append((auth.role, auth.user_id, question))
        return envelope("ok", "ok", ["database (claims)"])


@pytest.fixture(scope="session")
def keys():
    p1, u1 = generate_keypair()
    p2, u2 = generate_keypair()
    return {"k1": (p1, u1), "k2": (p2, u2), "wrong": generate_keypair()}


@pytest.fixture()
def env(tmp_path, keys):
    rev = tmp_path / "revoked.json"
    s = Settings(data_dir=tmp_path, auth_issuer=ISS, auth_audience=AUD,
                 auth_public_keys=json.dumps({"k1": keys["k1"][1], "k2": keys["k2"][1]}),
                 token_max_lifetime={"user": 3600, "application": 86400, "administrator": 3600},
                 revoked_file=str(rev), audit_dir=tmp_path / "audit", log_salt="test-salt", index_dir=tmp_path,
                 auth_failure_limit_per_source=3, auth_failure_limit_per_credential=3)
    pipe = StubPipeline()
    app = create_app(settings=s, pipeline=pipe)
    with TestClient(app) as c:
        yield type("Env", (), {"client": c, "pipe": pipe, "settings": s, "rev": rev, "audit": tmp_path / "audit"})()


@pytest.fixture()
def mint(keys):
    def _mint(typ="user", sub="CU-10146", role="customer", kid="k1", key="k1", ttl=600, **kw):
        if typ == "application":
            kw.setdefault("act_roles", ["customer", "claims_executive"])
        if typ != "user":
            role = None
        kw.pop("scope", None)
        return issue_token(keys[key][0] if key in keys else key, kid, typ=typ, sub=sub, role=role,
                           issuer=kw.pop("issuer", ISS), audience=kw.pop("audience", AUD), ttl=ttl, **kw)
    return _mint


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


BODY = {"question": "What is the status of my claim CL-26-0001378?"}


# ---- the real answer engine on the real data room, for the role, privacy and refusal tests (User Story 3) -------------
import asyncio
import re
from pathlib import Path

from lanesure.pipeline import Pipeline
from lanesure.router import route as _route
from lanesure.security.access import build_authorisation
from lanesure.settings import load_settings

ROOT = Path(__file__).resolve().parents[2]
CUST_A, CLAIM_A = "CU-10146", "CL-26-0001378"      # owns CL-26-0001378
CUST_B, CLAIM_B = "CU-11638", "CL-26-0004167"      # a different customer
PHONE_OWNER, PHONE_CLAIM = "CU-10433", "CL-26-0004577"
FRAUD_OWNER, FRAUD_CLAIM = "CU-10379", "CL-26-0003648"
EXEC, MGR = "ST-003", "ST-031"
ROLES = {"customer": ("customer", CUST_A), "executive": ("claims_executive", EXEC), "manager": ("claims_manager", MGR)}
PROTECTED = protected_index_readable(ROOT)


@pytest.fixture(scope="session")
def real_pipeline(built_index):
    p = Pipeline(load_settings())
    assert p.engine is not None, "index or database missing"
    return p


@pytest.fixture(scope="session")
def ask(real_pipeline):
    def _ask(role: str, uid: str, question: str, conv: str | None = None):
        auth = build_authorisation(role, uid)
        return asyncio.run(real_pipeline.handle(auth, question, conv, "t"))
    return _ask


@pytest.fixture(scope="session")
def engine_out(real_pipeline):
    """Run the engine directly so the internal flags and reason codes can be checked."""
    def _run(role: str, uid: str, question: str):
        from lanesure.state import ConversationState
        auth = build_authorisation(role, uid)
        return real_pipeline.engine.answer(auth, _route(question, real_pipeline.settings.as_of_date), ConversationState(role, uid))
    return _run


def digits_run(text: str, n: int) -> bool:
    return re.search(rf"\d{{{n},}}", re.sub(r"[\s\-]", "", text)) is not None
