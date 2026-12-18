"""PDF reading (T029): native text with page locators; scanned pages are flagged for OCR; damaged or protected
files come back with an error instead of empty text, so the assistant can say "cannot read" and never guess."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from pypdf import PdfReader

_FOOTER = re.compile(
    r"^(LaneSure General Insurance Limited .*|Fictional document created.*|.*is not a real company\.?|.*Page \d+ of \d+)$")


@dataclass
class PdfResult:
    pages: list[str] = field(default_factory=list)        # text per page ("" for a scanned page)
    scanned_pages: list[int] = field(default_factory=list)  # 1-based pages with no text layer
    error: str | None = None                              # damaged | encrypted
    images: dict[int, list[bytes]] = field(default_factory=dict)  # page -> embedded image bytes (for OCR)


def clean_page_text(text: str) -> str:
    """Drop page footers and the fictional-document notice; keep everything else verbatim."""
    return "\n".join(l for l in text.splitlines() if not _FOOTER.match(l.strip())).strip()


def read_pdf(path: str, key: str | None = None, want_images: bool = True) -> PdfResult:
    res = PdfResult()
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            ok = reader.decrypt(key) if key else 0
            if not ok:
                res.error = "encrypted"
                return res
        for n, page in enumerate(reader.pages, 1):
            text = clean_page_text(page.extract_text() or "")
            res.pages.append(text)
            if len(text) < 20:  # a scan, or an empty page
                res.scanned_pages.append(n)
            if want_images and (len(text) < 20 or True):
                try:
                    imgs = [im.data for im in page.images]
                except Exception:
                    imgs = []
                if imgs:
                    res.images[n] = imgs
    except Exception as exc:  # truncated or corrupted file
        res.error = "damaged" if not res.pages else res.error
        res.error = res.error or type(exc).__name__
        if not res.pages:
            res.pages = []
    return res
