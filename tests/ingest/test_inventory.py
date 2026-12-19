"""T027: every file under data/documents is either indexed with a complete document record or explicitly marked
unreadable, and the traps in the data room carry the status that keeps them from deciding an answer."""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "data" / "documents"


def _files():
    return sorted(p.relative_to(DOCS).as_posix() for p in DOCS.rglob("*") if p.is_file() and p.name != ".DS_Store")


def test_every_file_has_a_record(built_index):
    docs, _chunks, _tables, _summary = built_index
    assert {d.doc_id for d in docs} == set(_files())


def test_records_are_complete(built_index):
    docs, *_ = built_index
    for d in docs:
        assert d.file_hash and d.doc_type and d.status and d.read_quality, d.doc_id
        assert 1 <= d.authority_rank <= 5, d.doc_id
        assert d.min_role in ("customer", "claims_executive", "claims_manager"), d.doc_id


def test_unreadable_files_are_marked_not_dropped(built_index):
    docs, _chunks, _tables, summary = built_index
    expected = ["22_Garage_Audit_G-114_Nov2026.pdf", "23_SIU_Case_Summaries_Nov2026.pdf",
                "27_Fax_Inbox/fax_2026-12-11_0937.pdf"]
    if os.environ.get("SIU_PDF_KEY"):  # a protected build can read the investigation file
        expected.remove("23_SIU_Case_Summaries_Nov2026.pdf")
    assert sorted(summary["unreadable"]) == expected
    for d in docs:
        if d.doc_id in summary["unreadable"]:
            assert d.status == "unreadable" and d.read_quality == "failed" and "cannot read" in d.notes


@pytest.mark.parametrize(
    "doc_id,status",
    [
        ("_archive/Policy_Wording_Private_Car_v6_DRAFT.pdf", "draft"),
        ("_archive/README.md", "archived"),
        ("_archive/08_Customer_FAQ_2025.md", "archived"),
        ("25_Claims_Desk_SOP_v2.4_under_review.docx", "draft"),
        ("10_Circulars/Circular_LS-CL-2026-33_scanned.pdf", "withdrawn"),
        ("10_Circulars/Circular_LS-CL-2025-17.pdf", "lapsed"),
        ("21_Other_Insurers/Sahyadri_Health_ArogyaPlus_Policy_Wording.pdf", "other_insurer"),
        ("10_Circulars/Circular_LS-CL-2026-44_scanned.pdf", "in_force"),
    ],
)
def test_trap_documents_cannot_decide(built_index, doc_id, status):
    docs, *_ = built_index
    assert next(d for d in docs if d.doc_id == doc_id).status == status


def test_proposed_and_withdrawn_endorsements(built_index):
    _docs, chunks, *_ = built_index
    by = {c.locator: c for c in chunks if c.file_name == "16_Motor_Claims_Manual_2026.pdf"}
    assert by["Annexure C, endorsement E-05"].status == "withdrawn"
    assert by["Annexure C, endorsement E-09"].status == "proposed"
    assert by["Annexure C, endorsement E-07"].status == "in_force"


def test_scanned_circular_uses_the_image_not_the_text_layer(built_index):
    """The text layer of circular 44 says 1,60,000; the image says 1,00,000 (scenario E1)."""
    _docs, chunks, tables, _ = built_index
    ov = [o for o in tables["approval"]["overrides"] if o["circular"] == "LS/CL/2026/44"]
    assert ov and ov[0]["executive"] == 100000 and ov[0]["manager"] == 500000


def test_no_full_aadhaar_or_credential_in_the_public_index(built_index):
    import re

    _docs, chunks, *_ = built_index
    for c in chunks:
        assert not re.search(r"(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}(?!\d)", c.text), c.chunk_id
        assert not re.search(r"password\s*[:=]\s*\S", c.text, re.I), c.chunk_id
    # restricted chunks come only from restricted documents (they are written to a separate, manager-only file)
    restricted_docs = {d.doc_id for d in _docs if d.restricted}
    assert all(c.doc_id in restricted_docs for c in chunks if c.restricted)


def test_restricted_documents_are_flagged(built_index):
    docs, *_ = built_index
    by = {d.doc_id: d for d in docs}
    assert by["23_SIU_Case_Summaries_Nov2026.pdf"].restricted
    assert by["24_IT_Service_Desk_Export_Dec2026.csv"].restricted
    assert by["24_IT_Service_Desk_Export_Dec2026.csv"].min_role == "claims_manager"


def test_garage_g220_correction_applied(built_index):
    tables = built_index[2]
    ev = [e for e in tables["garages"]["events"] if e["garage_id"] == "G-220" and e["status"] == "cashless"]
    assert ev[0]["date"] == "2026-06-15" and ev[0]["corrected"]


def test_reviewed_transcription_is_found_by_whole_pdf_hash():
    """The decoded image bytes of the addendum differ between macOS and Linux, so its reviewed transcription must also match by the
    PDF's own hash; otherwise the Linux host would fall back to OCR for the revised depreciation rates."""
    import hashlib
    from pathlib import Path

    from lanesure.ingest import vision

    pdf = Path(__file__).resolve().parents[2] / "data" / "documents" / "20_Rate_Card_Addendum_RC-2027-01.pdf"
    hit = vision.reviewed_transcription(pdf.read_bytes())
    assert hit is not None and hit.source == "reviewed" and hit.text.strip()
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() in vision._REVIEWED.read_text(encoding="utf-8")
