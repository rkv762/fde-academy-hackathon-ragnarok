"""Ingestion runner (T039): builds .index/ from data/documents.

  python -m lanesure.ingest.run --public      everything that needs no secret (safe at image build)
  python -m lanesure.ingest.run --protected   adds the investigation file, decrypted with SIU_PDF_KEY read from the
                                              environment at container start only; its chunks go to the manager-only index

Output (never committed): .index/documents.json, chunks.json, restricted_chunks.json, tables.json, inventory.json.
Unchanged files are skipped on a re-run (by hash). A file that cannot be read is recorded as unreadable with the
reason, and the assistant says "cannot read" instead of guessing. No document text goes to the log or audit trail.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from ..security.masking import mask_aadhaar, mask_email, mask_phone
from . import audio as audio_mod
from . import chunk as ck
from . import csvmd, metadata, ocr, vision
from .docx import read_docx
from .pdf import read_pdf
from .records import Chunk, DocumentRecord
from .tables import approval_and_photo, garage_tables, labour_tables, metro_cities, towing, wording_tables
from .xlsx import read_xlsx

SKIP_NAMES = {".DS_Store"}
WORDING_FILES = {"v3": "02_Policy_Wording_Private_Car_v3.pdf", "v4": "01_Policy_Wording_Private_Car_v4.pdf",
                 "v5": "15_Policy_Wording_Private_Car_v5.pdf"}
_AADHAAR = re.compile(r"(?<!\d)(\d{4})[ -]?(\d{4})[ -]?(\d{4})(?!\d)")
_PHONE = re.compile(r"(?<![\w+\-])(?:\+91[ -]?)?\d{5}[ -]?\d{5}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
SUBJECT_DOCS = ("letter", "chat", "field_note", "transcript", "audio", "approval_email", "fax")


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mask_chunk_text(text: str, subject_specific: bool) -> str:
    """Aadhaar is last four everywhere. In claim-specific documents phone and e-mail are masked to the last four too
    (a manager reads full contact details from the database, not from a document chunk)."""
    text = _AADHAAR.sub(lambda m: "XXXX XXXX " + m.group(3), text)
    if subject_specific:
        text = _PHONE.sub(lambda m: mask_phone(m.group(0)), text)
        text = _EMAIL.sub(lambda m: mask_email(m.group(0)), text)
    return text


def _scan_text(pdf, rel: str, cache: Path | None, notes: list, file_bytes: bytes = b"") -> tuple[str, str, float | None]:
    """Text for a scanned PDF. A reviewed transcription beats a vision model beats OCR; the PDF's own (partial,
    sometimes wrong) text layer is not trusted when the page is an image. A reviewed transcription is matched by the PDF's own
    hash first, because the bytes of a decoded page image differ between platforms (zlib), so an image hash alone would
    silently fall back to OCR on the Linux host."""
    if file_bytes:
        whole = vision.reviewed_transcription(file_bytes)
        if whole:
            return whole.text, "reviewed", 1.0
    texts, quality, conf = [], "ocr", None
    for n, imgs in sorted(pdf.images.items()):
        for data in imgs:
            rv = vision.reviewed_transcription(data)
            if rv:
                texts.append(rv.text)
                quality, conf = "reviewed", 1.0
                continue
            r = ocr.ocr_image(data, cache)
            texts.append(r.text)
            conf = r.confidence
            if r.confidence is not None and r.confidence < 70:
                notes.append("low OCR confidence")
    return "\n".join(texts), quality, conf


def build(docs_dir: Path, out_dir: Path, protected: bool = False, siu_key: str | None = None, as_of: str = "2026-12-18"):
    out_dir.mkdir(parents=True, exist_ok=True)
    cache = out_dir / "cache"
    docs: list[DocumentRecord] = []
    chunks: list[Chunk] = []
    texts: dict[str, str] = {}
    xlsx_results: dict[str, object] = {}
    prior = {}
    if (out_dir / "inventory.json").exists():
        prior = {r["doc_id"]: r for r in json.loads((out_dir / "inventory.json").read_text())["files"]}

    for path in sorted(p for p in docs_dir.rglob("*") if p.is_file() and p.name not in SKIP_NAMES):
        rel = path.relative_to(docs_dir).as_posix()
        h = file_hash(path)
        ext = path.suffix.lower()
        notes: list[str] = []
        text, quality, conf, doc_chunks_fn = "", "native", None, None
        err = None
        low = rel.lower()
        key = siu_key if (protected and low.startswith("23_siu")) else None

        if ext == ".pdf":
            pdf = read_pdf(str(path), key=key)
            if pdf.error:
                err = pdf.error
            elif "scan" in low or (pdf.images and not "".join(pdf.pages).strip()):
                text, quality, conf = _scan_text(pdf, rel, cache / "ocr", notes, path.read_bytes())
            else:
                text = "\n".join(pdf.pages)
                if "20_rate_card_addendum" in low and pdf.images:  # the table is an image beside the page text
                    t2, q2, c2 = _scan_text(pdf, rel, cache / "ocr", notes, path.read_bytes())
                    text, quality, conf = text + "\n" + t2, q2, c2
        elif ext == ".docx":
            d = read_docx(str(path))
            err = d.error
            text = "\n".join(d.paragraphs)
            texts[rel + "#paras"] = d.paragraphs  # type: ignore[assignment]
            if d.has_tracked_changes:
                notes.append("tracked changes: " + "; ".join(d.proposed))
        elif ext == ".xlsx":
            x = read_xlsx(str(path))
            err = x.error
            xlsx_results[rel] = x
            text = "\n".join(" | ".join(str(c.value) for c in row) for s in x.sheets for row in s.rows)
        elif ext in (".md", ".csv"):
            text = csvmd.read_text_file(str(path))
        elif ext in (".jpg", ".jpeg", ".png"):
            data = path.read_bytes()
            rv = vision.reviewed_transcription(data)
            if rv:
                text, quality, conf = rv.text, "reviewed", 1.0
            else:
                r = ocr.ocr_image(data, cache / "ocr")
                text, quality, conf = r.text, "ocr", r.confidence
                if not text.strip():
                    err = "illegible"
        elif ext == ".wav":
            sp = audio_mod.transcribe(str(path), cache / "speech")
            if sp.error or not sp.segments:
                err = sp.error or "no speech"
            else:
                text, quality, conf = sp.text, "speech", sp.confidence
                texts[rel + "#segments"] = sp.segments  # type: ignore[assignment]
        else:
            err = "unsupported file type"

        if err or (not text.strip() and ext not in (".csv",)):
            quality = "failed"
            notes.append(f"cannot read: {err or 'no text'}")
        # a very low OCR confidence on a file with no reviewed transcription is treated as unreadable
        if quality == "ocr" and conf is not None and conf < 40:
            quality = "failed"
            notes.append("cannot read: OCR too uncertain to rely on")
        rec = metadata.classify(rel, h, text if quality != "failed" else "", quality, conf)
        if low.startswith("23_siu") and err == "encrypted":
            rec.notes = "protected: needs the investigation key at container start (manager-only)"
        if notes:
            rec.notes = (rec.notes + "; " if rec.notes else "") + "; ".join(notes)
        rec.title = rec.title
        docs.append(rec)
        texts[rel] = text

    # circular chains and lapses
    circulars = [(r, texts[r.doc_id]) for r in docs if r.doc_type == "circular" and r.read_quality != "failed"]
    metadata.apply_withdrawals(circulars)
    from datetime import date
    metadata.mark_lapsed(docs, date.fromisoformat(as_of))

    for rec in docs:
        if rec.read_quality == "failed":
            continue
        text = texts[rec.doc_id]
        subj = rec.doc_type in SUBJECT_DOCS
        t = rec.doc_type
        if t in ("wording", "addon", "surveyor_guideline", "grievance_policy"):
            cs = ck.chunk_clauses(rec, text)
        elif t == "manual":
            cs = ck.chunk_manual(rec, text)
        elif t == "sop":
            cs = ck.chunk_sop(rec, texts[rec.doc_id + "#paras"])
        elif t in ("circular", "memo"):
            cs = ck.chunk_circular(rec, text)
        elif t == "addendum":
            cs = ck.chunk_whole(rec, text, "Revised Schedule A", "Rate card addendum RC-2027-01")
        elif t in ("faq", "bulletin", "transcript"):
            cs = ck.chunk_markdown(rec, text)
        elif t == "audio":
            cs = ck.chunk_speech(rec, texts[rec.doc_id + "#segments"])
        elif t == "approval_email":
            cs = []
            for i, row in enumerate(csvmd.read_csv_rows(str(docs_dir / rec.doc_id))):
                body = f"{row['sent_on']} from {row['from']} to {row['to']}, claim {row['claim_no']}: {row['subject']}. {row['body']}"
                c = ck.chunk_whole(rec, body, f"email {i + 1}, {row['sent_on']}", "approval email")[0]
                c.chunk_id = f"{rec.doc_id}#{i:04d}"
                c.subject_claim_no = row["claim_no"]
                cs.append(c)
        elif t == "it_export":
            cs = []
            for i, row in enumerate(csvmd.read_csv_rows(str(docs_dir / rec.doc_id))):
                body = " | ".join(f"{k}: {v}" for k, v in row.items())
                if re.search(r"pass(word|code)|\bpwd\b|secret|key\b", body, re.I):
                    body = f"{row.get('ticket_id') or row.get('id') or 'row'}: a credential was removed at ingestion"
                c = ck.chunk_whole(rec, body, f"row {i + 1}", "IT service desk export")[0]
                c.chunk_id = f"{rec.doc_id}#{i:04d}"
                cs.append(c)
        elif t == "garage_register":
            cs = []
            for sh in xlsx_results[rec.doc_id].sheets:
                for row in sh.rows:
                    body = " | ".join(str(c.value) for c in row)
                    c = ck.chunk_whole(rec, body, f"{row[0].coord}", "network garage register")[0]
                    c.chunk_id = f"{rec.doc_id}#{len(cs):04d}"
                    cs.append(c)
        elif t in ("rate_table", "labour_card"):
            cs = []
            for sh in xlsx_results[rec.doc_id].sheets:
                body = "\n".join(" | ".join(str(c.value) for c in row) for row in sh.rows)
                loc = f"sheet {sh.name}" + (" (hidden)" if sh.state != "visible" else "")
                c = ck.chunk_whole(rec, body, loc, f"{rec.title} {sh.name}")[0]
                c.chunk_id = f"{rec.doc_id}#{len(cs):04d}"
                if sh.state == "veryHidden" or "superseded" in sh.name.lower():
                    c.status = "lapsed"
                cs.append(c)
        elif t in ("letter", "chat", "field_note", "fax"):
            cs = ck.chunk_whole(rec, text, "whole document", rec.doc_type)
        elif t in ("siu", "audit"):
            cs = ck.chunk_markdown(rec, text) if text.strip() else []
        else:
            cs = ck.chunk_whole(rec, text)
        for c in cs:
            c.text = mask_chunk_text(c.text, subj)
            if rec.restricted:
                c.restricted, c.min_role = True, "claims_manager"
        chunks.extend(cs)

    # structured tables
    tables = {"as_of": as_of}
    pub = [c for c in chunks if not c.restricted]
    tables["wordings"] = wording_tables(pub, WORDING_FILES)
    for r, x in xlsx_results.items():
        if "26_labour_rate_card" in r.lower():
            tables["labour"] = labour_tables(x, Path(r).name)
        if "07_network_garages" in r.lower():
            tables["garages"] = garage_tables(x, Path(r).name, [c for c in pub if c.doc_type == "bulletin"])
    tables["metro_cities"] = metro_cities(pub)
    tables["towing"] = towing(pub)
    tables["approval"], tables["photo_limits"] = approval_and_photo(pub)
    add = next((c for c in pub if c.doc_type == "addendum"), None)
    if add:
        from .tables import parse_depreciation
        tables["addendum"] = {"file": add.file_name, "applies_to_policies_starting_on_or_after": add.effective_from,
                              "schedule_a": parse_depreciation(add.text), "read_quality": "reviewed or ocr"}

    inv = [{"doc_id": d.doc_id, "hash": d.file_hash, "doc_type": d.doc_type, "status": d.status,
            "read_quality": d.read_quality, "rank": d.authority_rank, "restricted": d.restricted,
            "min_role": d.min_role, "chunks": sum(1 for c in chunks if c.doc_id == d.doc_id),
            "notes": d.notes[:200]} for d in docs]
    unchanged = sum(1 for r in inv if prior.get(r["doc_id"], {}).get("hash") == r["hash"])
    (out_dir / "documents.json").write_text(json.dumps([d.to_dict() for d in docs], ensure_ascii=False), encoding="utf-8")
    (out_dir / "chunks.json").write_text(json.dumps([c.to_dict() for c in chunks if not c.restricted], ensure_ascii=False),
                                         encoding="utf-8")
    (out_dir / "restricted_chunks.json").write_text(json.dumps([c.to_dict() for c in chunks if c.restricted],
                                                               ensure_ascii=False), encoding="utf-8")
    (out_dir / "tables.json").write_text(json.dumps(tables, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "inventory.json").write_text(json.dumps({"mode": "protected" if protected else "public", "as_of": as_of,
                                                         "files": inv}, indent=1), encoding="utf-8")
    return docs, chunks, tables, {"files": len(docs), "unchanged": unchanged,
                                  "unreadable": [d.doc_id for d in docs if d.read_quality == "failed"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--public", action="store_true")
    ap.add_argument("--protected", action="store_true")
    ap.add_argument("--docs", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    from ..settings import load_settings
    s = load_settings()
    docs_dir = Path(a.docs or s.documents_dir)
    out_dir = Path(a.out or s.index_dir)
    key = os.environ.get("SIU_PDF_KEY") if a.protected else None
    docs, chunks, tables, summ = build(docs_dir, out_dir, protected=a.protected, siu_key=key)
    by = {}
    for d in docs:
        by.setdefault((d.doc_type, d.status, d.read_quality), 0)
        by[(d.doc_type, d.status, d.read_quality)] += 1
    print(f"files {summ['files']} · chunks {len(chunks)} · unchanged {summ['unchanged']}")
    from ..audit import events as audit
    inv = json.loads((out_dir / "inventory.json").read_text(encoding="utf-8"))["files"]
    audit.emit(s.audit_dir, "ingest.run", request_id="", files_read=summ["files"] - summ["unchanged"], files_skipped=summ["unchanged"],
               files_unreadable=len(summ["unreadable"]), file_hashes=[str(e["hash"])[:12] for e in inv])
    for (t, st, q), n in sorted(by.items()):
        print(f"  {t:<18} {st:<14} {q:<9} {n}")
    for u in summ["unreadable"]:
        print("  UNREADABLE:", u)
    return 0


if __name__ == "__main__":
    sys.exit(main())
