"""Word reading (T030), including tracked changes read from the XML. A tracked change is a proposal (manual 2.4):
the text "as issued" keeps deleted text and drops inserted text. A file marked under review cannot decide an answer."""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass
class DocxResult:
    paragraphs: list[str] = field(default_factory=list)   # the document as issued (tracked changes not accepted)
    proposed: list[str] = field(default_factory=list)     # descriptions of tracked changes, for the record only
    has_tracked_changes: bool = False
    error: str | None = None


def read_docx(path: str) -> DocxResult:
    res = DocxResult()
    try:
        xml = zipfile.ZipFile(path).read("word/document.xml")
        root = ET.fromstring(xml)
    except Exception as exc:
        res.error = type(exc).__name__
        return res
    ins = list(root.iter(f"{_W}ins"))
    dele = list(root.iter(f"{_W}del"))
    res.has_tracked_changes = bool(ins or dele)
    for el in ins:
        res.proposed.append("inserted: " + "".join(t.text or "" for t in el.iter(f"{_W}t")))
    for el in dele:
        res.proposed.append("deleted: " + "".join(t.text or "" for t in el.iter(f"{_W}delText")))
    for p in root.iter(f"{_W}p"):
        # text of the paragraph as issued: skip runs inside <w:ins>, keep <w:delText>
        parts = []
        for el in p.iter():
            if el.tag in (f"{_W}t", f"{_W}delText"):
                parts.append((el.tag, el))
        txt = []
        ins_ids = {id(t) for i in p.iter(f"{_W}ins") for t in i.iter(f"{_W}t")}
        for tag, el in parts:
            if tag == f"{_W}t" and id(el) in ins_ids:
                continue
            txt.append(el.text or "")
        line = re.sub(r"\s+", " ", "".join(txt)).strip()
        if line:
            res.paragraphs.append(line)
    return res
