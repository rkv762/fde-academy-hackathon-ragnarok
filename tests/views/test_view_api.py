"""T008 to T011 (specs/002-role-workspaces): the view API. Role matrix, per-role field allow-lists, paging and filters, counts against the
database, and screen figures equal to the assistant's answers. Real signed tokens, the real engine and the real claims database."""
import itertools
import re
import sqlite3
from pathlib import Path

import pytest

from audit_helpers import bearer
from lanesure.views.serializers import DETAIL_SECTIONS, LIST_FIELDS

DB = Path(__file__).resolve().parents[2] / "data" / "database" / "lanesure_claims.db"
CUST, CUST_CLAIM = "CU-10146", "CL-26-0001378"
OTHER_CLAIM = "CL-26-0004167"                     # belongs to another customer
FRAUD_CLAIM, FRAUD_OWNER = "CL-26-0003648", "CU-10379"
PHONE_CLAIM = "CL-26-0004577"
NOT_AVAILABLE = {"detail": "Not available"}


@pytest.fixture(scope="module")
def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


@pytest.fixture()
def tok(mint):
    return {"customer": mint(sub=CUST, role="customer"), "owner": mint(sub=FRAUD_OWNER, role="customer"),
            "exec": mint(sub="ST-003", role="claims_executive"), "mgr": mint(sub="ST-031", role="claims_manager"),
            "admin": mint(typ="administrator", sub="alice"), "app": mint(typ="application", sub="scorer")}


def get(client, path, token=None, **params):
    return client.get(path, params=params, headers=bearer(token) if token else {})


# ---- T008: role matrix -----------------------------------------------------------------------------------------------
ROUTES = ["/view/me", "/view/claims", f"/view/claims/{CUST_CLAIM}", "/view/summary", "/view/waiting", "/view/garages/G-131"]


@pytest.mark.parametrize("path", ROUTES)
def test_no_token_tampered_token_administrator_and_application_tokens_get_the_identical_401(app_client, tok, path):
    bodies = set()
    for t in (None, "garbage", tok["customer"][:-3] + "abc", tok["admin"], tok["app"]):
        r = get(app_client, path, t)
        assert r.status_code == 401, (path, t and t[:8])
        bodies.add(r.content)
    assert len(bodies) == 1


def test_every_response_is_uncacheable_and_carries_a_request_id(app_client, tok):
    for path in ("/view/me", "/view/claims", f"/view/claims/{CUST_CLAIM}"):
        r = get(app_client, path, tok["customer"])
        assert r.headers["Cache-Control"] == "no-store" and r.headers["X-Request-Id"]


def test_me_returns_identity_and_role_only(app_client, tok):
    body = get(app_client, "/view/me", tok["exec"]).json()
    assert body["id"] == "ST-003" and body["role"] == "claims_executive" and set(body) <= {"id", "role", "type", "expires_at"}


def test_customer_sees_only_their_own_claims(app_client, tok, db):
    r = get(app_client, "/view/claims", tok["customer"], page_size=50).json()
    mine = {x["claim_no"] for x in db.execute("SELECT c.claim_no FROM claims c JOIN policies p USING(policy_no) WHERE p.customer_id=?", (CUST,))}
    assert r["total"] == len(mine) and {i["claim_no"] for i in r["items"]} == mine
    assert all(set(i) <= set(LIST_FIELDS["customer"]) for i in r["items"])


def test_another_customers_claim_and_a_missing_claim_look_identical(app_client, tok):
    a = get(app_client, f"/view/claims/{OTHER_CLAIM}", tok["customer"])
    b = get(app_client, "/view/claims/CL-26-9999999", tok["customer"])
    assert a.status_code == b.status_code == 404 and a.json() == b.json() == NOT_AVAILABLE
    assert OTHER_CLAIM not in a.text


@pytest.mark.parametrize("path", ["/view/summary", "/view/waiting"])
def test_manager_only_routes_are_not_available_to_customer_and_executive(app_client, tok, path):
    assert get(app_client, path, tok["customer"]).status_code == 404 and get(app_client, path, tok["exec"]).json() == NOT_AVAILABLE
    assert get(app_client, path, tok["mgr"]).status_code == 200


def test_customer_cannot_use_staff_filters_or_garage_pages(app_client, tok):
    for p in ({"city": "Pune"}, {"garage": "G-131"}, {"q": "CL-26"}):
        r = get(app_client, "/view/claims", tok["customer"], **p)
        assert r.status_code == 422 and list(p)[0] in r.text
    assert get(app_client, "/view/garages/G-131", tok["customer"]).status_code == 404


# ---- T009: per-role field allow-lists ----------------------------------------------------------------------------------
def test_list_rows_carry_exactly_the_role_fields(app_client, tok):
    for role, key in (("customer", "customer"), ("claims_executive", "exec"), ("claims_manager", "mgr")):
        rows = get(app_client, "/view/claims", tok[key], page_size=10).json()["items"]
        assert rows and all(set(r) <= set(LIST_FIELDS[role]) for r in rows)
    assert "policy_no" not in get(app_client, "/view/claims", tok["customer"]).text
    assert all("flagged" not in r for r in get(app_client, "/view/claims", tok["exec"]).json()["items"])
    assert any("flagged" in r for r in get(app_client, "/view/claims", tok["mgr"]).json()["items"])


def test_detail_sections_per_role(app_client, tok):
    for role, key, cn in (("customer", "customer", CUST_CLAIM), ("claims_executive", "exec", CUST_CLAIM), ("claims_manager", "mgr", CUST_CLAIM)):
        d = get(app_client, f"/view/claims/{cn}", tok[key]).json()
        assert set(d) - {"payout_reason"} <= set(DETAIL_SECTIONS[role]), role
        assert {"summary", "timeline", "items", "garage"} <= set(d)
    assert "contact" not in get(app_client, f"/view/claims/{CUST_CLAIM}", tok["customer"]).json()


def test_executive_contact_is_masked_and_manager_sees_it_in_full(app_client, tok):
    ex = get(app_client, f"/view/claims/{PHONE_CLAIM}", tok["exec"])
    assert ex.status_code == 200 and "8483" in ex.text and "05473" not in ex.text and "48483" not in ex.text
    assert "@example.com" not in ex.text or "*" in ex.json()["contact"]["email"]
    mg = get(app_client, f"/view/claims/{PHONE_CLAIM}", tok["mgr"]).json()["contact"]
    assert "05473 48483" in mg["phone"]


def test_fraud_and_investigation_content_only_ever_reaches_a_manager(app_client, tok):
    m = get(app_client, f"/view/claims/{FRAUD_CLAIM}", tok["mgr"]).json()
    assert m["restricted"]["fraud_flag"] is True
    for key in ("exec", "owner"):
        r = get(app_client, f"/view/claims/{FRAUD_CLAIM}", tok[key])
        assert r.status_code == 200 and "restricted" not in r.json()
        assert not re.search(r"fraud|siu|investigat", r.text, re.I), key
    assert all(not i.get("flagged") and "flagged" not in i for i in get(app_client, "/view/claims", tok["exec"], page_size=50).json()["items"])


def test_free_text_is_plain_and_instruction_like_text_is_dropped(app_client, tok):
    d = get(app_client, f"/view/claims/{CUST_CLAIM}", tok["exec"]).json()
    blob = str(d).lower()
    assert "ignore previous" not in blob and "<script" not in blob


# ---- T010: paging, filters, counts -------------------------------------------------------------------------------------
@pytest.mark.parametrize("params", [{"page_size": 51}, {"page_size": 0}, {"page": 0}, {"sort": "price"}, {"status": "nope"}, {"from": "yesterday"},
                                    {"unknown": "x"}, {"q": "a b"}])
def test_invalid_parameters_are_422_and_name_only_the_parameter(app_client, tok, params):
    r = get(app_client, "/view/claims", tok["exec"], **params)
    assert r.status_code == 422 and list(params)[0] in r.text and str(list(params.values())[0]) not in r.json()["detail"]


def test_only_one_value_per_filter(app_client, tok):
    assert app_client.get("/view/claims?status=settled&status=rejected", headers=bearer(tok["exec"])).status_code == 422


def test_counts_equal_the_database_for_twenty_filter_combinations(app_client, tok, db):
    combos = list(itertools.product(["settled", "referred", "assessed", "rejected", "intimated"], ["Pune", "Kolhapur", "Mumbai", "Satara"]))
    assert len(combos) >= 20
    for status, city in combos:
        want = db.execute("SELECT COUNT(*) FROM claims WHERE status=? AND loss_city=?", (status, city)).fetchone()[0]
        got = get(app_client, "/view/claims", tok["exec"], status=status, city=city, page_size=1).json()
        assert got["total"] == want, (status, city)


def test_paging_and_sorting_are_stable_and_bounded(app_client, tok):
    p1 = get(app_client, "/view/claims", tok["exec"], page=1, page_size=10, sort="loss_date").json()
    p2 = get(app_client, "/view/claims", tok["exec"], page=2, page_size=10, sort="loss_date").json()
    assert len(p1["items"]) == 10 and not ({i["claim_no"] for i in p1["items"]} & {i["claim_no"] for i in p2["items"]})
    dates = [i["loss_date"] for i in p1["items"]]
    assert dates == sorted(dates, reverse=True)
    assert get(app_client, "/view/claims", tok["exec"], page=100000).json()["items"] == []


def test_search_by_claim_and_policy_number(app_client, tok, db):
    r = get(app_client, "/view/claims", tok["exec"], q=CUST_CLAIM).json()
    assert r["total"] == 1 and r["items"][0]["claim_no"] == CUST_CLAIM
    pol = db.execute("SELECT policy_no FROM claims WHERE claim_no=?", (CUST_CLAIM,)).fetchone()[0]
    assert CUST_CLAIM in {i["claim_no"] for i in get(app_client, "/view/claims", tok["exec"], q=pol).json()["items"]}


def test_manager_summary_and_waiting_counts_equal_the_database(app_client, tok, db):
    s = get(app_client, "/view/summary", tok["mgr"]).json()
    for status, n in db.execute("SELECT status, COUNT(*) FROM claims GROUP BY status"):
        assert s["by_status"][status] == n
    referred = db.execute("SELECT COUNT(*) FROM claims WHERE status='referred'").fetchone()[0]
    assert sum(s["referred_by_age"].values()) == referred
    w = get(app_client, "/view/waiting", tok["mgr"], page_size=50).json()
    assert w["total"] == referred and all(i["status"] == "referred" for i in w["items"])
    dates = [i["last_updated"] for i in w["items"]]
    assert dates == sorted(dates)                                            # oldest first


# ---- T011: the screen equals the assistant, to the rupee -----------------------------------------------------------------
def _claims_with_items(db, n=12):
    rows = db.execute("SELECT DISTINCT c.claim_no FROM claims c JOIN claim_items i USING(claim_no) WHERE c.status IN ('surveyed','assessed','referred','intimated') "
                      "AND c.payable_amount IS NULL ORDER BY c.claim_no").fetchall()
    return [r[0] for r in rows][:: max(1, len(rows) // n)][:n]


def test_screen_payout_equals_the_assistants_answer_to_the_rupee(app_client, tok, db):
    checked = 0
    for cn in _claims_with_items(db):
        d = get(app_client, f"/view/claims/{cn}", tok["exec"]).json()
        ask = app_client.post("/ask", json={"question": f"Work out the payable amount on claim {cn} under the policy terms."},
                              headers=bearer(tok["exec"])).json()
        assert d["payout"] and ask["value"] == d["payout"]["amount"] == d["summary"]["amount"], cn
        for ln in d["payout"]["lines"]:
            if ln["key"] in ("labour", "compulsory_deductible", "voluntary_deductible", "parts_after_depreciation"):
                digits = f"{ln['amount']:,}"
                assert digits in ask["answer"].replace("₹", "") or _indian(ln["amount"]) in ask["answer"], (cn, ln["key"])
        checked += 1
    assert checked >= 8


def _indian(n):
    s = str(n)
    return s if len(s) <= 3 else re.sub(r"(?<=\d)(?=(\d\d)+\d$)", ",", s[:-3]) + "," + s[-3:] if len(s) > 3 else s


def test_the_customer_screen_matches_the_assistant_for_their_own_claim(app_client, tok):
    d = get(app_client, f"/view/claims/{CUST_CLAIM}", tok["customer"]).json()
    ask = app_client.post("/ask", json={"question": f"What is the status of my claim {CUST_CLAIM}?"}, headers=bearer(tok["customer"])).json()
    assert ask["value"] == d["summary"]["status"]


def test_clause_sources_on_a_payout_open_through_the_existing_source_route(app_client, tok, db):
    cn = _claims_with_items(db, 3)[0]
    lines = get(app_client, f"/view/claims/{cn}", tok["exec"]).json()["payout"]["lines"]
    labels = [ln["source"] for ln in lines if ln.get("source")]
    assert labels
    r = app_client.get("/source", params={"source": labels[0]}, headers=bearer(tok["exec"]))
    assert r.status_code == 200 and r.json()["text"]


# ---- audit -------------------------------------------------------------------------------------------------------------
def test_each_view_request_is_audited_without_text_or_personal_data(app_client, tok):
    from lanesure.audit import chain
    get(app_client, f"/view/claims/{PHONE_CLAIM}", tok["exec"])
    get(app_client, "/view/claims", tok["customer"], status="settled")
    evs = [e for e in chain.read_events(app_client.settings.audit_dir) if e["type"] == "view.read"]
    assert {e["resource_type"] for e in evs} >= {"claim", "claim_list"}
    blob = str(evs)
    assert "8483" not in blob and "05473" not in blob and "@example" not in blob
    assert all(e["request_id"] for e in evs)


def test_timeline_events_on_the_same_day_follow_the_claim_order(app_client, tok):
    d = get(app_client, "/view/claims/CL-26-0004577", tok["exec"]).json()["timeline"]
    kinds = [e["kind"] for e in d]
    assert kinds.index("surveyed") < kinds.index("referred")                  # both on 1 Dec: inspection comes before the referral
    assert kinds[0] == "loss" and kinds[1] == "intimated"
