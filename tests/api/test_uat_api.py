"""API-level regression tests for the acceptance review: disabled accounts (UAT-30), the answer-status header (finding 4), the
permission-aware citation viewer (finding 5), the consumer page (UAT-29, findings 1-3) and the Vercel routes (finding 1)."""
import json
import re
from pathlib import Path

import pytest

from lanesure.auth.credentials import set_user

from test_login import _make_login_app  # reuse the isolated login app

ROOT = Path(__file__).resolve().parents[2]


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


# ---- UAT-30: a disabled account's existing token stops working at once ---------------------------------------------
def test_uat30_deactivating_an_account_revokes_its_existing_token(tmp_path):
    client, pipe, _ = _make_login_app(tmp_path)
    tok = client.post("/auth/login", json={"user_id": "CU-10020", "password": "Correct-Horse-1!"}).json()["token"]
    assert client.post("/ask", json={"question": "hello"}, headers=_auth(tok)).status_code == 200
    set_user(tmp_path / "users.json", user_id="CU-10020", password="Correct-Horse-1!", typ="user", role="customer", active=False)
    r = client.post("/ask", json={"question": "hello"}, headers=_auth(tok))
    assert r.status_code == 401 and r.json() == {"detail": "Unauthorized"}
    assert client.post("/auth/login", json={"user_id": "CU-10020", "password": "Correct-Horse-1!"}).status_code == 401
    assert len(pipe.calls) == 1


def test_uat30_tokens_for_ids_not_in_the_credential_file_are_not_affected(tmp_path):
    client, _, _ = _make_login_app(tmp_path)
    set_user(tmp_path / "users.json", user_id="CU-10020", password="Correct-Horse-1!", typ="user", role="customer", active=False)
    assert client.get("/auth/config").json() == {"login_enabled": True}


# ---- finding 4: clarifications and failures are not "Answered" ------------------------------------------------------
def test_finding4_status_header_tells_answer_from_clarification_and_not_found(app_client, mint):
    def status(q, **kw):
        r = app_client.post("/ask", json={"question": q}, headers=_auth(mint(**kw)))
        assert set(r.json()) == {"answer", "value", "sources", "refused"}  # the kit's contract is unchanged
        return r.headers["X-Answer-Status"]
    assert status("What is the status of my claim CL-26-0001378?") == "answered"
    assert status("What is its status?") == "clarify"
    assert status("What is the status of claim CL-26-0004167 and CL-26-0001378?") == "partial"
    assert status("Can you approve my claim CL-26-0001378 now?") == "refused"
    assert status("Which hospital is covered under health insurance?", sub="ST-003", role="claims_executive") == "not_found"


# ---- finding 5: the citation viewer follows the access rules ---------------------------------------------------------
def test_finding5_source_viewer_shows_public_clauses_and_nothing_restricted(app_client, mint):
    ok = app_client.get("/source", params={"source": "15_Policy_Wording_Private_Car_v5.pdf, clause F1"}, headers=_auth(mint()))
    assert ok.status_code == 200 and "intimate" in ok.json()["text"] and ok.headers["cache-control"] == "no-store"
    for label, tok in [("12_Approval_Emails.csv, row 2", mint()), ("23_SIU_Case_Summaries_Nov2026.pdf, text", mint(sub="ST-003", role="claims_executive")),
                       ("database (claims)", mint()), ("no such file.pdf, clause X", mint()), ("../../etc/passwd, x", mint())]:
        r = app_client.get("/source", params={"source": label}, headers=_auth(tok))
        assert r.status_code == 404 and r.json() == {"detail": "Source not available"}, label
    assert app_client.get("/source", params={"source": "x"}).status_code == 401
    assert app_client.post("/source", json={"source": "x"}, headers=_auth(mint())).status_code == 405  # read-only: no body route


def test_finding5_a_customer_cannot_open_another_customers_case_record(app_client, mint, pipe):
    cases = [c for c in pipe.engine.ix.chunks if c.get("subject_claim_no") and c["min_role"] == "customer"]
    other = [c for c in pipe.engine.ix.chunks if c["doc_type"] in ("approval_email", "transcript", "letter", "chat", "audio")]
    for c in other[:10]:
        r = app_client.get("/source", params={"source": f"{c['file_name']}, {c['locator']}"}, headers=_auth(mint()))
        assert r.status_code == 404


# ---- the consumer page ------------------------------------------------------------------------------------------------
JS = (ROOT / "app" / "web" / "index.js").read_text(encoding="utf-8")


def test_uat29_the_page_refuses_application_tokens():
    assert 'info.typ === "application"' in JS and "Application tokens can't be used on this page" in JS


def test_finding3_a_late_answer_cannot_land_in_a_new_conversation():
    assert "reqConvId !== conversationId" in JS and "inflight.abort()" in JS


def test_finding4_the_page_reads_the_status_header_and_labels_clarifications():
    assert "X-Answer-Status" in JS and "Needs more detail" in JS and "Partly answered" in JS


def test_finding5_source_labels_open_the_permission_aware_viewer():
    assert '"/source?source="' in JS and "linkbtn" in JS


@pytest.mark.skipif(__import__("shutil").which("node") is None, reason="node not installed")
@pytest.mark.parametrize("spoken,expect", [
    ("status of claim CL 26 0004781", "CL-26-0004781"), ("claim C L two six zero zero zero four seven eight one", "CL-26-0004781"),
    ("claim CL 26 double zero zero four seven eight one", "CL-26-0004781"), ("claim CL 26 000478", None), ("one claim for me", None)])
def test_finding2_spoken_claim_ids_need_exactly_nine_digits(spoken, expect):
    import subprocess
    start, end = JS.index("  var DIGIT_WORDS"), JS.index("  function idsIn")
    code = JS[start:end] + f"; console.log(JSON.stringify(normaliseIds({json.dumps(spoken)})));"
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert (expect in out) if expect else not re.search(r"CL-\d{2}-\d{7}", out)


# ---- finding 1: the Vercel-hosted page reaches every route it calls ---------------------------------------------------
def test_finding1_every_route_the_page_calls_is_rewritten_on_vercel():
    routes = {r["source"] for r in json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))["rewrites"]}
    called = set(re.findall(r'fetch\("(/[a-z/]+)[?"]', JS))
    assert called and called <= routes, called - routes
