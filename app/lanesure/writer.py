"""Answer text helpers (T047). The model, when used at all, only phrases; amounts, sources and excerpts are placed by
code. An excerpt is copied word for word from a chunk's text, cut at a sentence boundary, never written or reworded."""
from __future__ import annotations

import re

_WS = re.compile(r"\s+")
_SENT = re.compile(r"(?<=[.;])\s+(?=[A-Z0-9\u20b9])")


def norm(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


def excerpt(chunk_text: str, max_chars: int = 420, sentences: int = 2) -> str:
    """First one or two sentences of the clause, whitespace-normalised, cut at a sentence boundary."""
    t = norm(chunk_text)
    parts = _SENT.split(t)
    out = ""
    for part in parts[:sentences]:
        if out and len(out) + len(part) + 1 > max_chars:
            break
        out = f"{out} {part}".strip()
    if len(out) > max_chars:  # one long sentence: cut at a word boundary, marked as a cut
        out = out[:max_chars].rsplit(" ", 1)[0] + " ..."
    return out


def quoted(chunk: dict) -> str:
    return f'{chunk["locator"]}: "{excerpt(chunk["text"])}"'


def inr(n: int | float) -> str:
    """Indian digit grouping with the rupee sign: 109200 -> ₹1,09,200."""
    n = int(round(n))
    s = str(abs(n))
    head, tail = s[:-3], s[-3:]
    if head:
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = f"{head},{tail}"
    return f"{'-' if n < 0 else ''}₹{s}"


def src(file_name: str, locator: str) -> str:
    return f"{file_name}, {locator}"
