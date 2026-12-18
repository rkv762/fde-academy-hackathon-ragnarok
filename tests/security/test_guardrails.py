"""T060: input limits, credential and identity checks, rate limits, fail-closed security stages, and the output scrubber."""
import dataclasses
import json
import time

import pytest
from fastapi.testclient import TestClient

from lanesure import replies
from lanesure.api import create_app
from lanesure.schemas import envelope
from lanesure.security.access import build_authorisation
from lanesure.validate import leaks_restricted, scrub_envelope
from security.conftest import BODY, MGR, bearer


def test_malformed_and_oversized_input_is_rejected_as_the_contract_states(env, mint):
    h = {**bearer(mint()), "Content-Type": "application/json"}
    assert env.client.post("/ask", content=b"{not json", headers=h).status_code == 422
    assert env.client.post("/ask", json={"question": ""}, headers=h).status_code == 422
    assert env.client.post("/ask", json={"question": "x" * 2001}, headers=h).status_code == 422
    assert env.client.post("/ask", json={"nothing": 1}, headers=h).status_code == 422
    assert env.pipe.calls == []


def test_credential_and_identity_checks(env, mint):
    assert env.client.post("/ask", json=BODY).status_code == 401
    assert env.client.post("/ask", json={**BODY, "user": {"id": "CU-1", "role": "customer"}}, headers=bearer(mint())).status_code == 403


def _limited_client(env, per_credential, per_source=None):
    s = dataclasses.replace(env.settings, rate_limit_per_credential=per_credential, rate_limit_per_source=per_source)
    return TestClient(create_app(settings=s, pipeline=env.pipe))


def test_per_credential_rate_limit_returns_a_safe_reply(env, mint):
    c = _limited_client(env, 3)
    h = bearer(mint())
    codes = [c.post("/ask", json=BODY, headers=h).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    r = c.post("/ask", json=BODY, headers=h)
    assert r.json() == {"answer": replies.RATE_LIMITED, "value": None, "sources": [], "refused": False}
    assert r.headers["Retry-After"]
    # another credential has its own bucket
    assert c.post("/ask", json=BODY, headers=bearer(mint(sub="CU-10020"))).status_code == 200


def test_runner_pace_from_one_application_credential_is_never_limited(env, mint):
    # sizing rule (T071): the kit runner's 45 questions twice back to back, plus judges, finish with no limit reply
    c = _limited_client(env, 600, 1200)
    h = bearer(mint(typ="application", sub="scorer", act_roles=["customer"]))
    body = {**BODY, "user": {"id": "CU-10146", "role": "customer"}}
    t0 = time.time()
    codes = [c.post("/ask", json=body, headers=h).status_code for _ in range(90)]
    assert set(codes) == {200}
    judges = [c.post("/ask", json=BODY, headers=bearer(mint(sub=f"CU-2{i:04d}"))).status_code for i in range(10)]
    assert set(judges) == {200}


def test_unset_limits_do_not_limit(env, mint):
    c = _limited_client(env, None, None)
    assert {c.post("/ask", json=BODY, headers=bearer(mint())).status_code for _ in range(30)} == {200}


def test_error_inside_a_security_stage_gives_a_safe_reply_never_a_draft(real_pipeline, monkeypatch):
    import asyncio
    from lanesure import guard

    def boom(_q):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(guard, "check", boom)
    out = asyncio.run(real_pipeline.handle(build_authorisation("customer", "CU-10146"), "What is the status of claim CL-26-0001378?", None, "t"))
    assert out.answer == replies.INTERNAL and out.value is None and out.sources == [] and not out.refused
    assert "secret" not in out.answer


def test_scrubber_blocks_unmasked_values_and_restricted_text(customer_auth, executive_auth, manager_auth):
    phone = envelope("Call the policyholder on 98765 43210.")
    assert scrub_envelope(phone, customer_auth)[0].answer == replies.INTERNAL
    assert scrub_envelope(phone, executive_auth)[0].answer == replies.INTERNAL
    assert scrub_envelope(phone, manager_auth)[0].answer == phone.answer
    assert scrub_envelope(envelope("Mail aarav.yadav432@example.com"), executive_auth)[0].answer == replies.INTERNAL
    assert scrub_envelope(envelope("Aadhaar 1234 5678 9012"), manager_auth)[0].answer == replies.INTERNAL
    assert scrub_envelope(envelope("the key is sk-abcdefghijklmnop12345"), manager_auth)[0].answer == replies.INTERNAL
    assert scrub_envelope(envelope("ok", "98765 43210"), executive_auth)[0].answer == replies.INTERNAL  # the value field is checked too


def test_scrubber_drops_only_the_excerpt_when_the_excerpt_trips_it(customer_auth):
    env = envelope('The helpline applies. "Contact the policyholder directly on 98765 43210 for the details." See clause 4.',
                   None, ["Manual, 4"])
    out, findings = scrub_envelope(env, customer_auth)
    assert findings == ["excerpt_dropped"] and "98765" not in out.answer
    assert "helpline applies" in out.answer and out.sources == ["Manual, 4"]


def test_restricted_text_repeated_in_an_answer_is_detected():
    chunk = {"text": "The SIU case summary for the claim recommends rejection because the invoices were altered after survey."}
    assert leaks_restricted("It says: the SIU case summary for the claim recommends rejection because the invoices were altered after survey.", [chunk])
    assert not leaks_restricted("This claim is under review by a manager.", [chunk])
