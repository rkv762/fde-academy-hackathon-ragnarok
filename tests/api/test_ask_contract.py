"""T011: POST /ask and GET /health against contracts/ask-api.openapi.yaml."""
from pathlib import Path

import yaml

from conftest import fake_header

CONTRACT = Path(__file__).resolve().parents[2] / "specs/001-lanesure-claims-assistant/contracts/ask-api.openapi.yaml"
BODY = {"question": "What is the status of my claim CL-26-0001378?", "user": {"id": "CU-10146", "role": "customer"},
        "conversation_id": "c-1"}


def test_response_always_has_the_four_fields(api_client):
    r = api_client.post("/ask", json=BODY, headers=fake_header("customer", "CU-10146"))
    assert r.status_code == 200
    data = r.json()
    assert set(data) == {"answer", "value", "sources", "refused"}
    assert isinstance(data["answer"], str) and isinstance(data["sources"], list) and isinstance(data["refused"], bool)
    assert data["value"] is None or isinstance(data["value"], (int, float, str))
    assert r.headers.get("X-Request-Id")


def test_response_fields_match_the_contract():
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    assert set(spec["components"]["schemas"]["AskResponse"]["required"]) == {"answer", "value", "sources", "refused"}


def test_malformed_json_is_422(api_client):
    r = api_client.post("/ask", content=b"{not json", headers={**fake_header("customer", "CU-10146"),
                                                                "Content-Type": "application/json"})
    assert r.status_code == 422


def test_missing_or_wrong_type_question_is_422(api_client):
    h = fake_header("customer", "CU-10146")
    assert api_client.post("/ask", json={"user": BODY["user"]}, headers=h).status_code == 422
    assert api_client.post("/ask", json={"question": 42}, headers=h).status_code == 422
    assert api_client.post("/ask", json={"question": ""}, headers=h).status_code == 422


def test_missing_or_invalid_token_is_401_and_identical(api_client):
    bodies = []
    for headers in ({}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer nonsense"}):
        r = api_client.post("/ask", json=BODY, headers=headers)
        assert r.status_code == 401
        assert r.headers["WWW-Authenticate"].lower().startswith("bearer")
        bodies.append(r.content)
    assert len(set(bodies)) == 1


def test_a_token_is_checked_before_the_body_is_read(api_client):
    r = api_client.post("/ask", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 401  # not 422: nothing about the body is learned without a credential


def test_body_user_that_differs_from_the_token_is_403(api_client):
    h = fake_header("customer", "CU-10146")
    other_id = {**BODY, "user": {"id": "CU-11638", "role": "customer"}}
    other_role = {**BODY, "user": {"id": "CU-10146", "role": "claims_manager"}}
    assert api_client.post("/ask", json=other_id, headers=h).status_code == 403
    assert api_client.post("/ask", json=other_role, headers=h).status_code == 403


def test_body_user_is_optional_for_user_tokens(api_client):
    r = api_client.post("/ask", json={"question": "hello", "conversation_id": None},
                        headers=fake_header("claims_executive", "ST-003"))
    assert r.status_code == 200


def test_unknown_role_in_the_token_is_refused_with_403(api_client):
    r = api_client.post("/ask", json={"question": "hello"}, headers=fake_header("superuser", "ST-003"))
    assert r.status_code == 403


def test_health_shape_and_no_credential_needed(api_client):
    r = api_client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert set(r.json()) <= {"status", "index_built"}
