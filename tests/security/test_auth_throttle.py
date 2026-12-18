"""T077: repeated failures raise a security.alert, responses stay identical, a valid caller is unaffected."""
from security.conftest import BODY, bearer


def test_repeated_failures_alert_and_stay_identical(env, mint):
    bodies = {env.client.post("/ask", json=BODY, headers=bearer("bad.token.here")).content for _ in range(6)}
    assert len(bodies) == 1
    text = "".join(f.read_text() for f in env.audit.glob("*.jsonl"))
    assert text.count('"type":"security.alert"') == 1          # one alert per window, not one per request
    assert "auth_failures_source" in text


def test_valid_caller_is_never_throttled_by_failures(env, mint):
    for _ in range(10):
        env.client.post("/ask", json=BODY, headers=bearer("bad.token.here"))
    for _ in range(5):
        assert env.client.post("/ask", json=BODY, headers=bearer(mint())).status_code == 200
