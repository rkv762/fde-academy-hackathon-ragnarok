"""T073: every protected route against every token defect gives the same 401, with no data read and no model call."""
import base64
import hashlib
import hmac
import json
import time

import jwt
import pytest

from conftest import ISS, AUD
from security.conftest import BODY, bearer

ROUTES = [("post", "/ask"), ("get", "/logs"), ("get", "/audit/events"), ("get", "/audit/verify"), ("get", "/audit/usage")]


def _b64(d: bytes) -> str:
    return base64.urlsafe_b64encode(d).rstrip(b"=").decode()


def _claims(**over):
    now = int(time.time())
    c = {"iss": ISS, "aud": AUD, "sub": "CU-10146", "typ": "user", "role": "customer", "scope": "ask", "jti": "j1",
         "iat": now, "nbf": now, "exp": now + 600}
    c.update(over)
    return {k: v for k, v in c.items() if v is not None}


def defects(keys, mint):
    now = int(time.time())
    priv = keys["k1"][0]
    hs = _b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": "k1"}).encode()) + "." + _b64(json.dumps(_claims()).encode())
    confused = hs + "." + _b64(hmac.new(keys["k1"][1].encode(), hs.encode(), hashlib.sha256).digest())
    return {
        "no_header": None,
        "wrong_scheme": "Basic abc",
        "empty_bearer": "Bearer ",
        "malformed": "Bearer not-a-token",
        "oversize": "Bearer " + "a" * 5000,
        "unsigned": "Bearer " + jwt.encode(_claims(), None, algorithm="none", headers={"kid": "k1"}),
        "alg_confusion": "Bearer " + confused,
        "wrong_key": "Bearer " + mint(key=keys["wrong"][0]),
        "unknown_kid": "Bearer " + mint(kid="nope"),
        "expired": "Bearer " + jwt.encode(_claims(iat=now - 900, nbf=now - 900, exp=now - 300), priv, algorithm="EdDSA", headers={"kid": "k1"}),
        "not_yet_valid": "Bearer " + jwt.encode(_claims(nbf=now + 3000, exp=now + 4000), priv, algorithm="EdDSA", headers={"kid": "k1"}),
        "wrong_issuer": "Bearer " + mint(issuer="someone-else"),
        "wrong_audience": "Bearer " + mint(audience="another-service"),
        "lifetime_too_long": "Bearer " + mint(ttl=7200),
        "bad_role": "Bearer " + jwt.encode(_claims(role="superuser"), priv, algorithm="EdDSA", headers={"kid": "k1"}),
        "no_jti": "Bearer " + jwt.encode(_claims(jti=None), priv, algorithm="EdDSA", headers={"kid": "k1"}),
    }


@pytest.mark.parametrize("method,path", ROUTES)
def test_every_defect_gives_the_same_401(env, keys, mint, method, path):
    seen = set()
    for name, header in defects(keys, mint).items():
        headers = {} if header is None else {"Authorization": header}
        r = env.client.request(method.upper(), path, json=BODY if method == "post" else None, headers=headers)
        assert r.status_code == 401, name
        assert r.headers["WWW-Authenticate"] == "Bearer", name
        seen.add(r.content)
    assert len(seen) == 1
    assert env.pipe.calls == []


def test_defects_are_recorded_with_reason_codes_only_in_the_audit_trail(env, keys, mint):
    for header in defects(keys, mint).values():
        env.client.post("/ask", json=BODY, headers={} if header is None else {"Authorization": header})
    text = "".join(f.read_text() for f in env.audit.glob("events-*.jsonl"))
    for reason in ("missing", "wrong_scheme", "malformed", "oversize", "bad_algorithm", "unknown_key", "expired", "not_yet_valid",
                   "wrong_issuer", "wrong_audience", "lifetime_too_long", "bad_signature_or_claims"):
        assert f'"reason_code":"{reason}"' in text, reason


def test_wrong_type_and_scope_are_the_same_401(env, mint, keys):
    admin = mint(typ="administrator", sub="alice", scope=None) if False else None
    now = int(time.time())
    priv = keys["k1"][0]
    admin_tok = jwt.encode({**_claims(typ="administrator", role=None, scope="audit:read", sub="alice")}, priv, algorithm="EdDSA", headers={"kid": "k1"})
    user_tok = mint()
    wrong_scope = jwt.encode(_claims(scope="audit:read"), priv, algorithm="EdDSA", headers={"kid": "k1"})
    assert env.client.post("/ask", json=BODY, headers=bearer(admin_tok)).status_code == 401      # admin cannot call /ask
    assert env.client.get("/logs", headers=bearer(user_tok)).status_code == 401                  # user cannot call admin routes
    assert env.client.get("/logs", headers=bearer(mint(typ="application"))).status_code == 401
    assert env.client.post("/ask", json=BODY, headers=bearer(wrong_scope)).status_code == 401
    assert env.pipe.calls == []


def test_revoked_token_application_and_key(env, mint):
    tok = mint(jti="revoke-me")
    assert env.client.post("/ask", json=BODY, headers=bearer(tok)).status_code == 200
    env.rev.write_text(json.dumps({"jti": ["revoke-me"]}))
    assert env.client.post("/ask", json=BODY, headers=bearer(tok)).status_code == 401  # next call, no restart
    app_tok = mint(typ="application", sub="scorer")
    ask = {**BODY, "user": {"id": "CU-10146", "role": "customer"}}
    assert env.client.post("/ask", json=ask, headers=bearer(app_tok)).status_code == 200
    env.rev.write_text(json.dumps({"applications": ["scorer"]}))
    assert env.client.post("/ask", json=ask, headers=bearer(app_tok)).status_code == 401
    env.rev.write_text(json.dumps({"kids": ["k1"]}))
    assert env.client.post("/ask", json=BODY, headers=bearer(mint())).status_code == 401


def test_public_routes_need_no_token_and_show_no_data(env):
    for path in ("/health", "/", "/docs"):
        r = env.client.get(path)
        assert r.status_code == 200, path
    assert env.client.get("/health").json() == {"status": "ok"}
    assert "CL-26" not in env.client.get("/").text


def test_valid_user_token_reaches_the_pipeline(env, mint):
    r = env.client.post("/ask", json=BODY, headers=bearer(mint()))
    assert r.status_code == 200 and env.pipe.calls == [("customer", "CU-10146", BODY["question"])]
