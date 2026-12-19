"""T006 and T018 (specs/002-role-workspaces): the static asset route is an allow-list with a strict content security policy, and the
workspace's "claim in context" hint can never widen access."""
import re
from pathlib import Path

import pytest

from audit_helpers import bearer

WEB = Path(__file__).resolve().parents[2] / "app" / "web"
CSP_NEEDS = ("default-src 'none'", "script-src 'self'", "style-src 'self'", "frame-ancestors 'none'", "base-uri 'none'")


def test_app_shell_has_a_strict_policy_and_no_inline_code(app_client):
    r = app_client.get("/app")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"] and r.headers["Cache-Control"] == "no-store"
    csp = r.headers["Content-Security-Policy"]
    assert all(x in csp for x in CSP_NEEDS) and "unsafe-inline" not in csp and "unsafe-eval" not in csp and "http" not in csp
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", r.text) and " style=" not in r.text and "onclick=" not in r.text
    assert "CL-26" not in r.text                                              # the shell carries no data


@pytest.mark.parametrize("path", ["/static/css/tokens.css", "/static/js/main.js", "/static/locales/en.json", "/static/assets/icons.svg"])
def test_allowed_assets_are_served_with_the_right_type(app_client, path):
    r = app_client.get(path)
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    assert r.headers["content-type"].split(";")[0] in ("text/css", "text/javascript", "application/json", "image/svg+xml")


@pytest.mark.parametrize("path", ["/static/../lanesure/api.py", "/static/js/../../lanesure/api.py", "/static/%2e%2e/lanesure/api.py", "/static/js/",
                                  "/static/js", "/static/css/x.py", "/static/js/main.js%00.css", "/static/app.html", "/static/secrets/key.json",
                                  "/static/js/nothere.js", "/static//etc/passwd", "/static/js/..%2f..%2fapi.py"])
def test_traversal_directories_and_unlisted_files_are_404(app_client, path):
    r = app_client.get(path)
    assert r.status_code == 404 and "def " not in r.text and "root:" not in r.text


def test_no_web_asset_contains_a_secret_or_a_third_party_url():
    for f in WEB.rglob("*"):
        if f.is_file() and f.suffix in (".js", ".css", ".html", ".json", ".svg"):
            t = f.read_text(encoding="utf-8")
            assert not re.search(r"https?://(?!www\.w3\.org)", t), f
            assert not re.search(r"eyJ[A-Za-z0-9_-]{15,}|-----BEGIN", t), f


# ---- the claim-in-context hint ------------------------------------------------------------------------------------------
MULTI = "CU-10625"                                  # two claims: CL-26-0002100 and CL-26-0005404
OTHER = "CL-26-0004167"                             # someone else's


def ask(client, token, q, **body):
    return client.post("/ask", json={"question": q, **body}, headers=bearer(token)).json()


def test_context_resolves_which_claim_without_asking(app_client, mint):
    t = mint(sub=MULTI, role="customer")
    plain = ask(app_client, t, "What is the status of my claim?")
    assert plain["value"] is None and "Which one" in plain["answer"]
    withctx = ask(app_client, t, "What is the status of my claim?", context={"claim_no": "CL-26-0002100"})
    assert withctx["value"] and "CL-26-0002100" in withctx["answer"]


def test_a_context_claim_that_is_not_theirs_is_ignored_and_leaks_nothing(app_client, mint):
    t = mint(sub=MULTI, role="customer")
    r = ask(app_client, t, "What is the status of my claim?", context={"claim_no": OTHER})
    assert r["value"] is None and OTHER not in r["answer"]
    assert "settled" not in r["answer"] and "approved" not in r["answer"]


def test_context_is_never_identity(app_client, mint):
    t = mint(sub=MULTI, role="customer")
    r = ask(app_client, t, "How much will I get?", context={"claim_no": "CL-26-0001378"})     # a different customer's claim
    assert r["value"] is None and "CL-26-0001378" not in r["answer"]


def test_malformed_context_is_ignored(app_client, mint):
    t = mint(sub=MULTI, role="customer")
    for bad in ({"claim_no": "'; DROP TABLE claims; --"}, {"claim_no": "x" * 500}, {"claim_no": 12}, "nope"):
        r = app_client.post("/ask", json={"question": "What is the status of my claim?", "context": bad}, headers=bearer(t))
        assert r.status_code in (200, 422)


# ---- the workspace's own suggested questions work with only the open claim as context (no claim number in the text) ---------
PAYOUT_CLAIM = "CL-26-0002100"


@pytest.mark.parametrize("lang", ["en", "hi"])
def test_each_suggested_question_is_answered_for_the_open_claim(app_client, mint, lang):
    import json
    d = json.loads((WEB / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
    t = mint(sub=MULTI, role="customer")
    detail = app_client.get(f"/view/claims/{PAYOUT_CLAIM}", headers=bearer(t)).json()
    ctx = {"claim_no": PAYOUT_CLAIM}
    how = ask(app_client, t, d["assist.suggest.how_much"], context=ctx)
    assert how["value"] == detail["payout"]["amount"] and not how["refused"], how
    st = ask(app_client, t, d["assist.suggest.status"], context=ctx)
    assert st["value"] == detail["summary"]["status"], st
    why = ask(app_client, t, d["assist.suggest.why_less"], context=ctx)
    assert why["value"] == detail["payout"]["amount"] and ("depreciation" in why["answer"].lower() or "deductible" in why["answer"].lower()), why


def test_who_approves_works_for_staff_with_the_open_claim(app_client, mint):
    t = mint(sub="ST-003", role="claims_executive")
    d = __import__("json").loads((WEB / "locales" / "en.json").read_text(encoding="utf-8"))
    r = ask(app_client, t, d["assist.suggest.who_approves"], context={"claim_no": PAYOUT_CLAIM})
    detail = app_client.get(f"/view/claims/{PAYOUT_CLAIM}", headers=bearer(t)).json()
    assert r["value"] == detail["authority"]["who"], r
