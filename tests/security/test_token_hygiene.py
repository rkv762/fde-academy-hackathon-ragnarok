"""T075: no token appears in a log, audit event, error body or response header; query-string tokens follow the rules."""
import json

from security.conftest import BODY, bearer


def test_no_token_in_logs_audit_errors_or_headers(env, mint, capsys):
    tokens = [mint(), mint(typ="application", sub="scorer"), "x.y.z", mint(ttl=99999)]
    responses = []
    for t in tokens:
        responses.append(env.client.post("/ask", json={**BODY, "user": {"id": "CU-1", "role": "customer"}}, headers=bearer(t)))
        responses.append(env.client.get("/logs", headers=bearer(t)))
    blob = "".join(r.text + json.dumps(dict(r.headers)) for r in responses)
    blob += capsys.readouterr().out + capsys.readouterr().err
    blob += "".join(f.read_text() for f in env.audit.glob("*.jsonl"))
    for t in tokens:
        assert t not in blob
        assert t.split(".")[-1] not in blob or len(t.split(".")[-1]) < 3


def test_query_token_refused_by_default(env, mint):
    t = mint(typ="application", sub="scorer")
    r = env.client.post(f"/ask?access_token={t}", json={**BODY, "user": {"id": "CU-10146", "role": "customer"}})
    assert r.status_code == 401 and env.pipe.calls == []


def test_query_token_only_for_application_when_enabled(env, mint):
    env.settings.allow_token_in_query = True
    user = {**BODY, "user": {"id": "CU-10146", "role": "customer"}}
    t = mint(typ="application", sub="scorer")
    assert env.client.post(f"/ask?access_token={t}", json=user).status_code == 200
    assert env.client.post(f"/ask?access_token={mint()}", json=BODY).status_code == 401      # user token never from the query
    assert env.client.get(f"/logs?access_token={mint(typ='administrator', sub='a')}").status_code == 401
    text = "".join(f.read_text() for f in env.audit.glob("*.jsonl"))
    assert t not in text and "access_token" not in text
