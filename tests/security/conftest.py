"""Real signed tokens for the security tests: throw-away Ed25519 keys made per test session, never stored."""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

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
                 rate_limit_per_source=3, rate_limit_per_credential=3)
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
