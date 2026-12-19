"""Optional HTTP Basic Auth for /docs, /redoc and /openapi.json via DOCS_AUTH_USER / DOCS_AUTH_PASSWORD."""
from __future__ import annotations

import base64
import json

import pytest
from fastapi.testclient import TestClient

from lanesure.api import create_app
from lanesure.settings import Settings, load_settings
from security.conftest import AUD, ISS, StubPipeline

DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


def _basic(user: str, password: str, scheme: str = "Basic") -> dict[str, str]:
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"{scheme} {token}"}


def _client(tmp_path, keys, *, user: str = "", password: str = "") -> TestClient:
    s = Settings(
        data_dir=tmp_path,
        auth_issuer=ISS,
        auth_audience=AUD,
        auth_public_keys=json.dumps({"k1": keys["k1"][1]}),
        token_max_lifetime={"user": 3600, "application": 86400, "administrator": 3600},
        revoked_file=str(tmp_path / "revoked.json"),
        audit_dir=tmp_path / "audit",
        log_salt="test-salt",
        index_dir=tmp_path,
        docs_auth_user=user,
        docs_auth_password=password,
    )
    return TestClient(create_app(settings=s, pipeline=StubPipeline()))


def test_docs_open_when_unconfigured(tmp_path, keys):
    with _client(tmp_path, keys) as c:
        for path in DOCS_PATHS:
            assert c.get(path).status_code == 200, path


@pytest.mark.parametrize("path", DOCS_PATHS)
def test_docs_reject_missing_and_invalid_basic_auth(tmp_path, keys, path):
    with _client(tmp_path, keys, user="docs-user", password="s3cret:value") as c:
        bad_headers = [
            {},
            {"Authorization": "Bearer not-basic"},
            {"Authorization": "Basic !!!invalid!!!"},
            {"Authorization": "Basic " + base64.b64encode(b"no-colon").decode("ascii")},
            _basic("wrong", "s3cret:value"),
            _basic("docs-user", "wrong"),
            _basic("docs-user", "s3cret"),
            {"Authorization": "Basic " + "A" * 1025},
        ]
        for headers in bad_headers:
            r = c.get(path, headers=headers)
            assert r.status_code == 401, (path, headers)
            assert r.headers["WWW-Authenticate"] == 'Basic realm="LaneSure API docs"'
            assert r.headers["Cache-Control"] == "no-store"


def test_docs_trailing_slash_also_protected(tmp_path, keys):
    with _client(tmp_path, keys, user="docs-user", password="s3cret:value") as c:
        r = c.get("/docs/", follow_redirects=False)
        assert r.status_code == 401
        r = c.get("/docs/oauth2-redirect", follow_redirects=False)
        assert r.status_code == 401


def test_docs_allow_valid_credentials_and_leave_health_open(tmp_path, keys):
    with _client(tmp_path, keys, user="docs-user", password="s3cret:value") as c:
        assert c.get("/health").status_code == 200
        for path in DOCS_PATHS:
            r = c.get(path, headers=_basic("docs-user", "s3cret:value"))
            assert r.status_code == 200, path
        r_lower = c.get("/docs", headers=_basic("docs-user", "s3cret:value", scheme="basic"))
        assert r_lower.status_code == 200
        assert "cdn.jsdelivr.net" in r_lower.headers["Content-Security-Policy"]


def test_load_settings_reads_docs_auth_env(monkeypatch):
    monkeypatch.setenv("DOCS_AUTH_USER", "env-user")
    monkeypatch.setenv("DOCS_AUTH_PASSWORD", "env-pass")
    s = load_settings()
    assert s.docs_auth_user == "env-user"
    assert s.docs_auth_password == "env-pass"
