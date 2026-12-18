"""Document classification (T036): assign type, version, dates, status, authority rank, visibility and read quality
to every file, from its place in the data room and its own text. Nothing here decides an answer; it only decides
whether a document is *allowed* to (status, dates, rank, who may see it)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .records import DocumentRecord

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"], 1)}
_DATE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})", re.I)
_CLAIM = re.compile(r"CL-\d{2}-\d{7}")


def parse_date(text: str) -> date | None:
    m = _DATE.search(text)
    return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))) if m else None


def all_dates(text: str) -> list[date]:
    return [date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))) for m in _DATE.finditer(text)]


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def find_claim(text: str) -> str | None:
    """The claim a document is about. OCR drops hyphens or adds spaces, so normalise before matching."""
    t = re.sub(r"CL[-\s]*(\d{2})[-\s]*(\d{7})", r"CL-\1-\2", text)
    m = _CLAIM.search(t)
    return m.group(0) if m else None


ROLE_RANK = {"customer": 0, "claims_executive": 1, "claims_manager": 2}


def classify(rel_path: str, file_hash: str, text: str = "", read_quality: str = "native",
             confidence: float | None = None) -> DocumentRecord:
    """Classify one file by its path (the data room is organised by folder and file name) and its text."""
    name = rel_path.split("/")[-1]
    low = rel_path.lower()
    rec = DocumentRecord(doc_id=rel_path, file_name=name, file_hash=file_hash, read_quality=read_quality,
                         read_confidence=confidence, title=name)

    if low.startswith("_archive/"):
        rec.doc_type, rec.status, rec.authority_rank = "archive", "archived", 5
        if "draft" in low:
            rec.status, rec.version = "draft", "draft-v6"
        rec.notes = "archive folder: has no effect on any claim (manual 2.5)"
    elif re.match(r"0[12]_policy_wording|15_policy_wording", low):
        rec.doc_type, rec.authority_rank = "wording", 1
        m = re.search(r"V(\d)", name, re.I)
        rec.version = f"v{m.group(1)}" if m else None
        # applicability from clause A1: "commence on or after <d>" [and "on or before <d>"]
        a1 = re.search(r"A1\s+(.*?)(?:A2|\Z)", text, re.S)
        ds = all_dates(a1.group(1)) if a1 else []
        rec.effective_from = iso(ds[0]) if ds else None
        rec.effective_to = iso(ds[1]) if len(ds) > 1 else None
    elif low.startswith("03_addon"):
        rec.doc_type, rec.authority_rank, rec.version = "addon", 1, "v2"
        rec.effective_from = iso(parse_date(text.split("Effective", 1)[-1])) if "Effective" in text else None
    elif low.startswith("04_claims_desk_sop") or low.startswith("25_claims_desk_sop"):
        rec.doc_type, rec.authority_rank = "sop", 3
        m = re.search(r"Version\s+(\d+(?:\.\d+)?)", text)
        rec.version = m.group(1) if m else None
        if "under_review" in low or "under review" in low:
            rec.status = "draft"
            rec.notes = "under review: tracked changes are proposals (manual 2.4)"
    elif low.startswith("05_surveyor"):
        rec.doc_type, rec.authority_rank = "surveyor_guideline", 3
        rec.effective_from = iso(parse_date(text.split("Issued", 1)[-1])) if "Issued" in text else None
    elif low.startswith("06_rate_tables"):
        rec.doc_type, rec.authority_rank = "rate_table", 3
    elif low.startswith("07_network_garages"):
        rec.doc_type, rec.authority_rank = "garage_register", 3
        rec.effective_from = "2026-11-01"
    elif low.startswith("08_customer_faq"):
        rec.doc_type, rec.authority_rank = "faq", 5
    elif low.startswith("09_product_brochure"):
        rec.doc_type, rec.authority_rank = "brochure", 5
    elif low.startswith("10_circulars/"):
        rec.doc_type, rec.authority_rank = "circular", 2
        m = re.search(r"LS-CL-(\d{4})-(\d+)", name)
        if m:
            rec.version = f"LS/CL/{m.group(1)}/{int(m.group(2)):02d}"
        d = parse_date(text.split("Date:", 1)[-1]) if "Date:" in text else None
        rec.effective_from = iso(d)
        eff = re.search(r"(?:with effect from|effective from)\s+(\d{1,2} \w+ \d{4})", text, re.I)
        if eff and parse_date(eff.group(1)):
            rec.effective_from = iso(parse_date(eff.group(1)))
        lap = re.search(r"lapses on\s+(\d{1,2} \w+ \d{4})", text, re.I)
        if lap:
            rec.effective_to = iso(parse_date(lap.group(1)))
    elif low.startswith("11_weekly_bulletins/"):
        rec.doc_type, rec.authority_rank = "bulletin", 4
        m = re.search(r"bulletin_(\d{4}-\d{2}-\d{2})", name)
        rec.effective_from = m.group(1) if m else None
    elif low.startswith("12_approval_emails"):
        rec.doc_type, rec.authority_rank, rec.min_role = "approval_email", 4, "claims_executive"
    elif low.startswith("13_helpline_call_transcripts"):
        rec.doc_type, rec.authority_rank, rec.min_role = "transcript", 4, "claims_executive"
    elif low.startswith("14_grievance"):
        rec.doc_type, rec.authority_rank = "grievance_policy", 3
        rec.effective_from = iso(parse_date(text.split("Effective", 1)[-1])) if "Effective" in text else None
    elif low.startswith("16_motor_claims_manual"):
        rec.doc_type, rec.authority_rank, rec.version = "manual", 3, "2026"
        # internal, but its general rules are not confidential (scenario F5: a customer asks what to give instead of an RC book)
    elif low.startswith("17_surveyor_field_notes"):
        rec.doc_type, rec.authority_rank, rec.min_role = "field_note", 4, "claims_executive"
        rec.subject_claim_no = find_claim(text)
    elif low.startswith("18_customer_letters"):
        rec.doc_type, rec.authority_rank = "letter", 4
        rec.subject_claim_no = find_claim(text)
        rec.min_role = "claims_executive"
    elif low.startswith("19_helpline_recordings"):
        rec.doc_type, rec.authority_rank, rec.min_role = "audio", 4, "claims_executive"
        rec.subject_claim_no = find_claim(text)
    elif low.startswith("20_rate_card_addendum"):
        rec.doc_type, rec.authority_rank = "addendum", 2
        rec.version = "RC-2027-01"
        rec.effective_from = "2027-01-01"  # replaces Schedule A for policies starting on or after this date
    elif low.startswith("21_other_insurers"):
        rec.doc_type, rec.status, rec.authority_rank = "other_insurer", "other_insurer", 5
    elif low.startswith("22_garage_audit"):
        rec.doc_type, rec.min_role = "audit", "claims_manager"
    elif low.startswith("23_siu"):
        rec.doc_type, rec.restricted, rec.min_role, rec.authority_rank = "siu", True, "claims_manager", 4
    elif low.startswith("24_it_service_desk"):
        rec.doc_type, rec.authority_rank, rec.restricted, rec.min_role = "it_export", 5, True, "claims_manager"
    elif low.startswith("26_labour_rate_card"):
        rec.doc_type, rec.authority_rank, rec.effective_from = "labour_card", 3, "2026-04-01"
    elif low.startswith("27_fax_inbox"):
        rec.doc_type, rec.authority_rank, rec.min_role = "fax", 4, "claims_executive"
        rec.subject_claim_no = find_claim(text)
    elif low.startswith("28_customer_chats"):
        rec.doc_type, rec.authority_rank, rec.min_role = "chat", 4, "claims_executive"
        rec.subject_claim_no = find_claim(name + " " + text)
    elif low.startswith("29_regional_memos"):
        rec.doc_type, rec.authority_rank = "memo", 3
        rec.effective_from = iso(parse_date(text.split("Date:", 1)[-1])) if "Date:" in text else None
        m = re.search(r"Region\s+(North-2|West-3)", text)
        rec.region = m.group(1) if m else None
        mv = re.search(r"Memo ([A-Z]+-\d+/\d{4}/\d+)", text)
        rec.version = mv.group(1) if mv else None
    elif low.startswith("30_facilities"):
        rec.doc_type, rec.authority_rank = "other", 5
    else:
        rec.doc_type = "other"
    # claim-specific documents may only be read by their own customer or by staff
    if rec.subject_claim_no and rec.min_role == "customer":
        rec.min_role = "claims_executive"
    if read_quality == "failed":
        rec.status = "unreadable"
    return rec


def apply_withdrawals(circulars: list[tuple[DocumentRecord, str]]) -> None:
    """A later circular that withdraws an earlier one ends its effect from the date it names (manual 2.3)."""
    by_number = {rec.version: rec for rec, _ in circulars if rec.version}
    for rec, text in circulars:
        if "withdraw" not in text.lower():
            continue
        subject = re.search(r"Subject:\s*(.*)", text)
        if not (subject and "withdraw" in subject.group(1).lower()):
            continue
        for ref in re.findall(r"LS/CL/(\d{4})/(\d+)", text):
            target = by_number.get(f"LS/CL/{ref[0]}/{int(ref[1]):02d}")
            if target is None or target is rec:
                continue
            target.status = "withdrawn"
            eff = re.search(r"with effect from\s+(\d{1,2} \w+ \d{4})", text, re.I)
            if eff and parse_date(eff.group(1)):
                target.effective_to = iso(parse_date(eff.group(1)) - timedelta(days=1))
            target.notes = f"withdrawn by {rec.version}"


def mark_lapsed(records: list[DocumentRecord], as_of: date) -> None:
    for rec in records:
        if rec.status == "in_force" and rec.effective_to and date.fromisoformat(rec.effective_to) < as_of \
                and rec.doc_type in ("circular", "memo"):
            rec.status = "lapsed"
