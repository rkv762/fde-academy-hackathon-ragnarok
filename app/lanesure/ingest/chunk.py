"""Clause-aware chunking (T037). Splits each document at its own boundaries (clause, schedule, endorsement, numbered
paragraph, Q and A pair, heading, call, e-mail), keeps the text verbatim (never a summary), links each chunk to its
parent section and extracts cross-references. Locators are the citation strings answers will show."""
from __future__ import annotations

import re

from .metadata import iso, parse_date
from .records import Chunk, DocumentRecord, chunk_from_doc

_WS = re.compile(r"\s+")


def norm(text: str) -> str:
    return _WS.sub(" ", text).strip()


_REF_PATTERNS = [
    (re.compile(r"\bclauses? ([A-Z]\d{1,2}[A-Z]?)\b"), "clause {0}"),
    (re.compile(r"\b(?:SOP )?sections? (\d{1,2}(?:\.\d{1,2})?)\b", re.I), "section {0}"),
    (re.compile(r"\b(?:definition|paragraph) (\d{1,2}(?:\.\d{1,2})?)\b", re.I), "section {0}"),
    (re.compile(r"\b(E-\d{2})\b"), "endorsement {0}"),
    (re.compile(r"\bAnnexure ([A-E])\b"), "Annexure {0}"),
    (re.compile(r"\bSchedule ([A-C])\b"), "Schedule {0}"),
    (re.compile(r"\bLS/CL/(\d{4})/(\d+)\b"), None),
]


def extract_refs(text: str) -> list[str]:
    refs: list[str] = []
    for pat, fmt in _REF_PATTERNS:
        for m in pat.finditer(text):
            r = f"circular LS/CL/{m.group(1)}/{int(m.group(2)):02d}" if fmt is None else fmt.format(*m.groups())
            if r not in refs:
                refs.append(r)
    return refs


def _mk(doc, seq, locator, text, parent=None, context="", status=None) -> Chunk:
    text = text.strip()
    return chunk_from_doc(doc, seq, locator, text, parent_id=parent, context=context, refs=extract_refs(text),
                          status=status)


# ---- wordings, add-on wording, surveyor guidelines, grievance policy: lettered clauses ------------------------
_CLAUSE = re.compile(r"^([A-Z]{1,2})(\d{1,2})([A-Z]?)\s+(\S.*)$")
_PART = re.compile(r"^(Part [A-Z])\.\s*(.*)$")
_SCHEDULE = re.compile(r"^(Schedule [A-Z]):\s*(.*)$")
_ADDON = re.compile(r"^(.*add-on \(code ([A-Z]+)\))$")
_SECTION_NUM = re.compile(r"^\d{1,2}\.\s+[A-Z]")


def _next_clause(prev: tuple[str, int, str] | None, letters: str, num: int, suffix: str) -> bool:
    """A line starts a new clause only if its id follows the previous one (so a wrapped line that starts with a
    clause reference, such as 'C7 applies.', is not mistaken for a new clause)."""
    if prev is None:
        return True
    pl, pn, ps = prev
    if letters != pl:
        return num == 1
    return num == pn + 1 or (num == pn and suffix > ps)


def chunk_clauses(doc: DocumentRecord, text: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    head = doc.title or doc.file_name
    parent = None
    cur: dict | None = None
    prev_id: tuple[str, int, str] | None = None

    def flush():
        nonlocal cur
        if cur and cur["lines"]:
            chunks.append(_mk(doc, len(chunks), cur["loc"], "\n".join(cur["lines"]), cur["parent"],
                              f"{head} {cur['parent'] or ''}", ))
        cur = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _CLAUSE.match(line)
        if _PART.match(line) or _ADDON.match(line) or _SECTION_NUM.match(line):
            flush()
            parent = line
            prev_id = None if not _SECTION_NUM.match(line) else prev_id
            continue
        s = _SCHEDULE.match(line)
        if s:
            flush()
            parent = line
            cur = {"loc": s.group(1), "parent": line, "lines": [line]}
            continue
        if m and _next_clause(prev_id, m.group(1), int(m.group(2)), m.group(3)):
            flush()
            prev_id = (m.group(1), int(m.group(2)), m.group(3))
            cur = {"loc": f"clause {m.group(1)}{m.group(2)}{m.group(3)}", "parent": parent, "lines": [line]}
            continue
        if cur is not None:
            cur["lines"].append(line)
    flush()
    return chunks


# ---- Motor Claims Manual -----------------------------------------------------------------------------------
_M_SECTION = re.compile(r"^(\d{1,2})\.\s+([A-Z].*)$")
_M_CLAUSE = re.compile(r"^(\d{1,2}\.\d{1,2})\s+(.*)$")
_M_ANNEX = re.compile(r"^Annexure ([A-E]):\s*(.*)$")


def _endorsement_chunks(doc, text: str, start_seq: int, parent: str) -> list[Chunk]:
    text = re.sub(r"E-\s*\n\s*(\d{2})", r"E-\1", text)
    entries, cur = [], None
    for raw in text.splitlines():
        line = raw.strip()
        if re.match(r"^E-\d{2}\b", line):
            cur = [line]
            entries.append(cur)
        elif cur is not None and line:
            cur.append(line)
    out = []
    for e in entries:
        body = norm(" ".join(e))
        eid = body.split()[0]
        status = "in_force"
        if re.search(r"Withdrawn", body):
            status = "withdrawn"
        elif re.search(r"Proposed", body):
            status = "proposed"
        d = parse_date(body)
        c = _mk(doc, start_seq + len(out), f"Annexure C, endorsement {eid}", body, parent, f"Motor Claims Manual {parent}",
                status=status)
        m = re.match(r"^E-\d{2}\s+((?:\d+\.\d+)|(?:Annexure\s+[A-E]))\b", body)
        if m and f"section {m.group(1)}" not in c.refs:
            c.refs.append(f"section {m.group(1)}" if m.group(1)[0].isdigit() else norm(m.group(1)))
        if d:
            c.effective_from = iso(d)
        if status == "withdrawn":
            ds = [x for x in re.findall(r"\d{1,2} \w+ \d{4}", body)]
            if len(ds) > 1 and parse_date(ds[-1]):
                c.effective_to = iso(parse_date(ds[-1]))  # withdrawn on this date
        out.append(c)
    return out


def chunk_manual(doc: DocumentRecord, text: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    section: str | None = None
    annex: str | None = None
    cur: dict | None = None
    annex_lines: list[str] = []
    footnotes: list[str] = []

    def add(loc, body, parent, ctx=""):
        chunks.append(_mk(doc, len(chunks), loc, body, parent, ctx))

    def flush_clause():
        nonlocal cur
        if cur:
            add(cur["loc"], "\n".join(cur["lines"]), cur["parent"], f"Motor Claims Manual {cur['parent'] or ''}")
        cur = None

    def flush_annex():
        nonlocal annex, annex_lines
        if annex is None:
            return
        body = "\n".join(annex_lines).strip()
        label = f"Annexure {annex}"
        if annex == "C":
            intro = body.split("No. Amends")[0].strip()
            if intro:
                add(f"{label}, introduction", intro, label)
            chunks.extend(_endorsement_chunks(doc, body, len(chunks), label))
        elif annex == "B":
            for m in re.split(r"(?m)^(?=Situation [A-Z]$)", body):
                mm = re.match(r"Situation ([A-Z])\n", m)
                if mm:
                    add(f"{label}, Situation {mm.group(1)}", m, label, "worked situation")
        elif annex == "D":
            qs = re.split(r"(?m)^(?=Q\. )", body)
            n = 0
            for q in qs:
                if q.startswith("Q. "):
                    n += 1
                    add(f"{label}, Q{n}", q, label, "questions the desk asks")
        elif annex == "E":
            tiers, _, parts = body.partition("\nPart Material group")
            add(f"{label}, city tiers", tiers, label)
            if parts:
                add(f"{label}, parts reference", "Part Material group" + parts, label)
        elif body:
            add(label, body, label)
        annex, annex_lines = None, []

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("†"):
            footnotes.append(line)
            continue
        a = _M_ANNEX.match(line)
        if a and (chunks or section):
            flush_clause()
            flush_annex()
            annex = a.group(1)
            annex_lines = [line]
            section = None
            continue
        if annex is not None:
            annex_lines.append(line)
            continue
        sec = _M_SECTION.match(line)
        if sec and not _M_CLAUSE.match(line):
            flush_clause()
            section = line
            continue
        cl = _M_CLAUSE.match(line)
        if cl and section:
            flush_clause()
            cur = {"loc": f"section {cl.group(1)}", "parent": section, "lines": [line]}
            continue
        if cur is not None:
            cur["lines"].append(line)
    flush_clause()
    flush_annex()
    # a footnote marked with a dagger belongs to the clause that carries the dagger
    for note in footnotes:
        for c in reversed(chunks):
            if "†" in c.text and note not in c.text:
                c.text += "\n" + note
                c.refs = extract_refs(c.text)
                break
    return chunks


# ---- SOP (Word), numbered sections --------------------------------------------------------------------------
def chunk_sop(doc: DocumentRecord, paragraphs: list[str]) -> list[Chunk]:
    chunks, cur = [], None

    def flush():
        if cur:
            chunks.append(_mk(doc, len(chunks), f"section {cur['n']}", "\n".join(cur["lines"]), None,
                              f"Claims Desk SOP version {doc.version or ''} {cur['title']}"))

    for p in paragraphs:
        m = re.match(r"^(\d{1,2})\.\s+([A-Z].{0,60})$", p)
        if m and len(p) < 70:
            flush()
            cur = {"n": m.group(1), "title": m.group(2), "lines": [p]}
        elif cur is not None:
            cur["lines"].append(p)
    flush()
    return chunks


# ---- circulars, memos, addendum text: numbered paragraphs ---------------------------------------------------
def chunk_circular(doc: DocumentRecord, text: str) -> list[Chunk]:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    subject = next((l[8:].strip() for l in lines if l.lower().startswith("subject:")), "")
    ctx = f"{doc.version or doc.file_name} {subject}".strip()
    chunks, cur = [], None
    first_numbered = next((i for i, l in enumerate(lines) if re.match(r"^\d+\.\s", l)), None)
    if first_numbered is None:  # no numbered paragraphs: keep the whole document
        return [_mk(doc, 0, "whole document", "\n".join(lines), None, ctx)]

    def flush():
        if cur:
            chunks.append(_mk(doc, len(chunks), f"paragraph {cur['n']}", "\n".join(cur["lines"]), None, ctx))

    for l in lines[first_numbered:]:
        m = re.match(r"^(\d+)\.\s+(.*)$", l)
        if m:
            flush()
            cur = {"n": m.group(1), "lines": [l]}
        elif re.match(r"^(Head of Claims|Regional Claims Head|LaneSure General Insurance Limited)", l):
            break
        elif cur is not None:
            cur["lines"].append(l)
    flush()
    return chunks


# ---- markdown (FAQ, bulletins, call transcripts) ------------------------------------------------------------
def chunk_markdown(doc: DocumentRecord, text: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    if doc.doc_type == "faq":
        for block in re.split(r"\n\s*\n", text):
            b = block.strip()
            m = re.match(r"^\*\*(.+?)\*\*\s*\n?(.*)$", b, re.S)
            if m:
                chunks.append(_mk(doc, len(chunks), f"question {len(chunks) + 1}", f"{m.group(1)}\n{m.group(2)}".strip(),
                                  None, "customer FAQ (stale)"))
        return chunks
    if doc.doc_type == "transcript":
        for part in re.split(r"(?m)^(?=## )", text):
            m = re.match(r"^## (Call \d+)", part)
            if m:
                chunks.append(_mk(doc, len(chunks), m.group(1), part, None, "helpline call transcript"))
        return chunks
    if doc.doc_type == "bulletin":
        for item in re.findall(r"(?m)^- (.*(?:\n  .*)*)", text):
            chunks.append(_mk(doc, len(chunks), f"item {len(chunks) + 1}", "- " + item, None,
                              f"Claims Desk Weekly Bulletin {doc.effective_from or ''}"))
        return chunks
    # generic: split on headings, else paragraphs
    for part in re.split(r"(?m)^(?=#{1,3} )", text):
        if part.strip():
            h = re.match(r"^#{1,3} (.*)", part)
            chunks.append(_mk(doc, len(chunks), h.group(1) if h else "text", part, None))
    return chunks


def chunk_whole(doc: DocumentRecord, text: str, locator: str = "whole document", context: str = "") -> list[Chunk]:
    return [_mk(doc, 0, locator, text, None, context or doc.title)] if text.strip() else []


def chunk_speech(doc: DocumentRecord, segments, window_s: float = 45.0) -> list[Chunk]:
    chunks, buf, t0 = [], [], None
    def fmt(t): return f"{int(t // 60):02d}:{int(t % 60):02d}"
    for s in segments:
        if t0 is None:
            t0 = s.start
        buf.append(s)
        if s.end - t0 >= window_s:
            chunks.append(_mk(doc, len(chunks), f"recording {fmt(t0)}-{fmt(s.end)}", " ".join(x.text for x in buf), None,
                              "helpline call recording"))
            buf, t0 = [], None
    if buf:
        chunks.append(_mk(doc, len(chunks), f"recording {fmt(buf[0].start)}-{fmt(buf[-1].end)}",
                          " ".join(x.text for x in buf), None, "helpline call recording"))
    return chunks
