"""Fixtures for the audit tests: a fresh audit directory and spend ledger per test, the real answer engine (loaded once), a model
client with a scripted fake provider, and real signed tokens made from throw-away keys."""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lanesure.api import create_app
from lanesure.audit import events as audit
from lanesure.auth.issue import generate_keypair, issue_token
from lanesure.pipeline import Pipeline
from audit_helpers import AUD, CHAIN, ISS, scripted
from lanesure.settings import Settings, load_settings

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def shared_engine(built_index):
    p = Pipeline(dataclasses.replace(load_settings(), audit_dir=Path(__file__).parent / ".unused"))
    assert p.engine is not None, "index or database missing"
    return p.engine


@pytest.fixture()
def settings(tmp_path, keys, monkeypatch):
    monkeypatch.setenv("AUDIT_T_KEY", "test-key")
    audit.reset()
    return dataclasses.replace(
        load_settings(), audit_dir=tmp_path / "audit", ledger_file=tmp_path / "ledger.json", log_salt="audit-test-salt",
        auth_issuer=ISS, auth_audience=AUD, auth_public_keys=json.dumps({"k1": keys["k1"][1]}),
        token_max_lifetime={"user": 3600, "application": 86400, "administrator": 3600}, revoked_file=str(tmp_path / "revoked.json"),
        llm_chain=CHAIN, daily_cap_usd=5.0, index_dir=ROOT / ".index", rate_limit_per_credential=None, rate_limit_per_source=None)


@pytest.fixture()
def make_pipeline(settings, shared_engine):
    def _make(script=("{}",), stages=None, **overrides):
        s = dataclasses.replace(settings, **overrides) if overrides else settings
        factory = scripted(list(script))
        pipe = Pipeline(s, stages=stages, engine=shared_engine, client_factory=factory)
        pipe.factory = factory
        return pipe
    return _make


@pytest.fixture(scope="session")
def keys():
    return {"k1": generate_keypair()}


@pytest.fixture()
def mint(keys):
    def _mint(typ="user", sub="CU-10146", role="customer", ttl=600, **kw):
        if typ == "application":
            kw.setdefault("act_roles", ["customer", "claims_executive", "claims_manager"])
        if typ != "user":
            role = None
        return issue_token(keys["k1"][0], "k1", typ=typ, sub=sub, role=role, issuer=ISS, audience=AUD, ttl=ttl, **kw)
    return _mint


@pytest.fixture()
def app_client(settings, make_pipeline):
    pipe = make_pipeline()
    app = create_app(settings=settings, pipeline=pipe)
    with TestClient(app) as c:
        c.pipe, c.settings = pipe, settings
        yield c
