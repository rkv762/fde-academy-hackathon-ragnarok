"""T076: protective headers, no wildcard CORS, HTTPS enforcement, method and route handling, request limits."""
from security.conftest import BODY, bearer


def test_headers_on_api_responses(env, mint):
    for r in (env.client.post("/ask", json=BODY, headers=bearer(mint())), env.client.post("/ask", json=BODY),
              env.client.get("/health"), env.client.get("/nope")):
        assert r.headers["Cache-Control"] == "no-store"
        assert r.headers["X-Content-Type-Options"] == "nosniff"
        assert r.headers["X-Frame-Options"] == "DENY"
        assert "access-control-allow-origin" not in r.headers


def test_preflight_does_not_grant_cross_origin_access(env):
    r = env.client.options("/ask", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers


def test_https_enforced_when_on(env, mint):
    env.settings.enforce_https = True
    # everything except the data-free /health (the load balancer's plain-HTTP health check) needs HTTPS
    assert env.client.get("/").status_code == 400
    assert env.client.post("/ask", json=BODY, headers=bearer(mint())).status_code == 400
    assert env.client.get("/health").json() == {"status": "ok"}
    r = env.client.get("/", headers={"X-Forwarded-Proto": "https"})
    assert r.status_code == 200 and "max-age" in r.headers["Strict-Transport-Security"]


def test_methods_and_routes(env, mint):
    assert env.client.get("/ask").status_code == 405
    assert env.client.put("/ask", json=BODY).status_code == 405
    assert env.client.post("/health").status_code == 405
    assert env.client.get("/nope").status_code == 404
    assert env.client.get("/audit/anything-else").status_code == 404


def test_request_limits(env, mint):
    h = bearer(mint())
    assert env.client.post("/ask", content=b"x" * 20000, headers={**h, "Content-Type": "application/json"}).status_code == 413
    assert env.client.post("/ask", content=b"question=hi", headers={**h, "Content-Type": "text/plain"}).status_code == 415
    deep = {"question": "q", "extra": {"a": {"b": {"c": {"d": {"e": {"f": {"g": {"h": {}}}}}}}}}}
    assert env.client.post("/ask", json=deep, headers=h).status_code == 422
    assert env.client.post("/ask", json={"question": "q" * 2001}, headers=h).status_code == 422
