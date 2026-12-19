"""Tests for optional ID + password login (`POST /auth/login`) and the scrypt credential store."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lanesure.api import create_app
from lanesure.auth.credentials import hash_password, set_user, verify_password
from lanesure.auth.issue import generate_keypair
from lanesure.auth.tokens import TokenVerifier
from lanesure.schemas import envelope
from lanesure.settings import REPO_ROOT, Settings

ISS = "https://auth.example.test"
AUD = "lanesure-test"


class StubPipeline:
    def __init__(self):
        self.calls = []

    async def handle(self, auth, question, conversation_id, request_id):
        self.calls.append((auth.role, auth.user_id, question))
        return envelope(f"ok:{auth.user_id}", None, [], False)


def _make_login_app(tmp_path: Path, *, enabled: bool = True, max_user_fail: int = 3):
    priv, pub = generate_keypair()
    key_file = tmp_path / "ed25519.pem"
    key_file.write_text(priv, encoding="utf-8")
    cred_file = tmp_path / "users.json"
    set_user(cred_file, user_id="CU-10020", password="Correct-Horse-1!", typ="user", role="customer")
    set_user(cred_file, user_id="CU-10146", password="Other-Password-2!", typ="user", role="customer", active=False)
    set_user(cred_file, user_id="admin", password="Admin-Password-3!", typ="administrator")
    audit_dir = tmp_path / "audit"
    audit_dir.mkdir()
    settings = Settings(
        data_dir=REPO_ROOT / "data",
        auth_issuer=ISS,
        auth_audience=AUD,
        auth_public_keys=json.dumps({"k1": pub}),
        token_max_lifetime={"user": 3600, "application": 3600, "administrator": 3600},
        audit_dir=audit_dir,
        log_salt="test-salt",
        auth_login_enabled=enabled,
        credentials_file=str(cred_file),
        auth_signing_key_file=str(key_file),
        auth_signing_kid="k1",
        auth_login_ttl_s=3600,
        auth_login_failure_limit_per_source=10,
        auth_login_failure_limit_per_user=max_user_fail,
    )
    pipe = StubPipeline()
    app = create_app(verifier=TokenVerifier.from_settings(settings), settings=settings, pipeline=pipe)
    return TestClient(app), pipe, audit_dir


def test_scrypt_hash_and_verify():
    h = hash_password("MySecret123!")
    assert h.startswith("scrypt$") and "MySecret123!" not in h
    assert verify_password("MySecret123!", h)
    assert not verify_password("WrongPassword", h)


def test_set_user_refuses_path_inside_repo():
    with pytest.raises(ValueError, match="outside the repository"):
        set_user(REPO_ROOT / "app" / "users.json", user_id="CU-1", password="Password123!", typ="user", role="customer")


def test_login_disabled_by_default(tmp_path):
    client, _, _ = _make_login_app(tmp_path, enabled=False)
    assert client.get("/auth/config").json() == {"login_enabled": False}
    r = client.post("/auth/login", json={"user_id": "CU-10020", "password": "Correct-Horse-1!"})
    assert r.status_code in (404, 405)


def test_valid_customer_login_mints_working_token_and_never_logs_secrets(tmp_path):
    client, pipe, audit_dir = _make_login_app(tmp_path)
    assert client.get("/auth/config").json() == {"login_enabled": True}
    r = client.post("/auth/login", json={"user_id": "CU-10020", "password": "Correct-Horse-1!"})
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["token_type"] == "Bearer" and body["expires_in"] == 3600
    assert body["user"] == {"id": "CU-10020", "type": "user", "role": "customer"}
    tok = body["token"]

    ask = client.post("/ask", json={"question": "hello"}, headers={"Authorization": f"Bearer {tok}"})
    assert ask.status_code == 200 and pipe.calls == [("customer", "CU-10020", "hello")]

    audit_text = "".join(f.read_text(encoding="utf-8") for f in audit_dir.glob("*.jsonl"))
    assert "Correct-Horse-1!" not in audit_text and tok not in audit_text


def test_invalid_unknown_and_inactive_accounts_return_identical_401(tmp_path):
    client, _, _ = _make_login_app(tmp_path)
    responses = [
        client.post("/auth/login", json={"user_id": "CU-10020", "password": "wrong"}),
        client.post("/auth/login", json={"user_id": "CU-99999", "password": "wrong"}),
        client.post("/auth/login", json={"user_id": "CU-10146", "password": "Other-Password-2!"}),
    ]
    assert all(r.status_code == 401 for r in responses)
    assert len({r.content for r in responses}) == 1
    assert responses[0].json() == {"detail": "Invalid ID or password."}


def test_admin_login_works_on_audit_only_and_is_rejected_on_ask(tmp_path):
    client, _, _ = _make_login_app(tmp_path)
    r = client.post("/auth/login", json={"user_id": "admin", "password": "Admin-Password-3!"})
    assert r.status_code == 200
    tok = r.json()["token"]
    assert client.get("/audit/verify", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    assert client.post("/ask", json={"question": "hello"}, headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_login_rate_limits_repeated_failures(tmp_path):
    client, _, _ = _make_login_app(tmp_path, max_user_fail=3)
    for _ in range(3):
        assert client.post("/auth/login", json={"user_id": "CU-10020", "password": "bad"}).status_code == 401
    blocked = client.post("/auth/login", json={"user_id": "CU-10020", "password": "Correct-Horse-1!"})
    assert blocked.status_code == 429 and blocked.headers["retry-after"] == "60"
