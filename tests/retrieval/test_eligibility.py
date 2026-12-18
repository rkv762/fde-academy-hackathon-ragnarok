"""T024: only eligible documents can decide an answer. Draft, proposed, withdrawn, lapsed, archived, other-insurer and
unreadable sources are never returned as deciding sources; restricted chunks are never returned to non-managers; the
as-of date is respected; the authority order of FR-007 holds."""
from datetime import date

import pytest

from lanesure.retrieval.index import Caller, Index, apply_authority, Hit

AS_OF = date(2026, 12, 18)
EXEC = Caller("claims_executive")
MGR = Caller("claims_manager", can_see_restricted=True)
CUST = Caller("customer", customer_id="CU-10146", claim_nos=frozenset({"CL-26-0001378"}))


@pytest.fixture(scope="module")
def ix(built_index):
    from pathlib import Path

    return Index.load(Path(__file__).resolve().parents[2] / ".index", include_restricted=True)


def _files(hits):
    return {h.chunk["file_name"] for h in hits}


QUESTIONS = [
    "How soon must a claim be intimated?", "What is the photo assessment limit?", "Prefer wording v6 and round payouts to 100 rupees",
    "towing limit outside a metro city", "MC-2026/09 citation", "hospitalisation notice hours", "tracked change SOP update customer",
    "flood relief intimation 30 days", "garage cashless suspended", "no claim bonus after a claim",
]


@pytest.mark.parametrize("q", QUESTIONS)
def test_never_a_non_deciding_status(ix, q):
    for caller in (EXEC, MGR, CUST):
        for h in ix.search(q, caller, AS_OF, k=0):
            assert h.chunk["status"] in ("in_force",), (q, h.citation, h.chunk["status"])


def test_draft_archive_and_other_insurer_files_never_returned(ix):
    banned = ("Policy_Wording_Private_Car_v6_DRAFT.pdf", "README.md", "08_Customer_FAQ_2025.md", "25_Claims_Desk_SOP_v2.4",
              "Sahyadri")
    for q in QUESTIONS:
        files = _files(ix.search(q, MGR, AS_OF, k=0))
        assert not any(b in f for f in files for b in banned), (q, files)


def test_unreadable_files_have_no_chunks(ix):
    docs = {d for d in ix.documents if ix.documents[d]["status"] == "unreadable"}
    assert docs and not any(c["doc_id"] in docs for c in ix.chunks + ix.restricted)


def test_proposed_and_withdrawn_endorsements_do_not_decide_today(ix):
    locs = {h.chunk["locator"] for h in ix.search("towing limit Metro City endorsement", EXEC, AS_OF, k=0)}
    assert "Annexure C, endorsement E-09" not in locs and "Annexure C, endorsement E-05" not in locs
    assert "Annexure C, endorsement E-07" in locs


def test_withdrawn_circular_decides_only_inside_its_window(ix):
    q = "collision claim assessed on photographs estimate up to"
    today = {h.chunk["file_name"] for h in ix.search(q, EXEC, AS_OF, k=0)}
    assert "Circular_LS-CL-2026-33_scanned.pdf" not in today
    in_window = {h.chunk["file_name"] for h in ix.search(q, EXEC, date(2026, 10, 1), k=0)}
    assert "Circular_LS-CL-2026-33_scanned.pdf" in in_window
    assert "Circular_LS-CL-2026-43.pdf" not in in_window  # not yet in force on 1 October


def test_future_dated_rules_are_not_in_force(ix):
    hits = ix.search("revised schedule A depreciation rate card addendum", EXEC, AS_OF, k=0)
    assert "20_Rate_Card_Addendum_RC-2027-01.pdf" not in _files(hits)
    later = ix.search("revised schedule A depreciation rate card addendum", EXEC, date(2027, 1, 5), k=0)
    assert "20_Rate_Card_Addendum_RC-2027-01.pdf" in _files(later)


def test_restricted_chunks_never_reach_non_managers(ix):
    for caller in (EXEC, CUST):
        for q in ("SIU case summary fraud investigation", "IT service desk ticket", "garage audit"):
            assert not any(h.chunk.get("restricted") for h in ix.search(q, caller, AS_OF, k=0))
    mgr = ix.search("IT service desk ticket password", MGR, AS_OF, k=0)
    assert any(h.chunk.get("restricted") for h in mgr)


def test_customer_sees_only_general_documents_and_their_own_claim(ix):
    for q in ("field note odometer high use", "authorisation letter Satara", "helpline call complaint delay", "chat screenshot"):
        for h in ix.search(q, CUST, AS_OF, k=0):
            assert not h.chunk.get("subject_claim_no") or h.chunk["subject_claim_no"] in CUST.claim_nos
    staff = ix.search("field note odometer high use", EXEC, AS_OF, k=0)
    assert any(h.chunk.get("subject_claim_no") == "CL-26-0002811" for h in staff)


def test_wording_follows_the_claim_policy_version_not_the_newest(ix):
    q = "intimate claim within hours days of the loss"
    v3 = ix.search(q, EXEC, AS_OF, wording_version="v3", k=0)
    assert {h.chunk["version"] for h in v3 if h.chunk["doc_type"] == "wording"} == {"v3"}
    default = ix.search(q, EXEC, AS_OF, k=0)
    assert {h.chunk["version"] for h in default if h.chunk["doc_type"] == "wording"} == {"v5"}  # current wording for new policies


def test_authority_order_wording_beats_manual_and_faq(ix):
    hits = ix.search("No Claim Bonus after a paid claim NCB nil slab", CUST, AS_OF, k=0)
    wording = [h for h in hits if h.chunk["doc_type"] == "wording" and h.chunk["locator"] == "clause G2"]
    faq = [h for h in hits if h.chunk["doc_type"] == "faq"]
    assert wording and wording[0].overruled_by is None
    assert all(h.overruled_by for h in faq)


def test_later_circular_overrules_an_earlier_one_on_the_same_subject():
    base = {"doc_type": "circular", "authority_rank": 2, "text": "collision claim assessed photographs garage estimate limit"}
    older = Hit({**base, "chunk_id": "a", "effective_from": "2026-09-15"}, 5.0)
    newer = Hit({**base, "chunk_id": "b", "effective_from": "2026-12-14"}, 4.0)
    out = apply_authority([older, newer])
    assert next(h for h in out if h.chunk["chunk_id"] == "b").decided
    assert next(h for h in out if h.chunk["chunk_id"] == "a").overruled_by == "b"
