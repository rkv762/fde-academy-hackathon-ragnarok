"""Output validation, the last stage before an answer leaves (spec FR-003, FR-012, FR-013; Principle II).

Foundation: the scrubber fails closed. Amount, citation and excerpt checks are added by tasks T048 and T068.
"""
from __future__ import annotations

import re

from . import replies
from .schemas import AnswerEnvelope, envelope
from .security import masking


def leaks_restricted(text: str, restricted: list[dict]) -> bool:
    """True when the draft repeats a sentence of restricted (investigation) text the caller may not see."""
    norm = _n(text).lower()
    for c in restricted:
        for sentence in re.split(r"(?<=[.!?])\s+", _n(c.get("text", ""))):
            if len(sentence) >= 40 and sentence.lower() in norm:
                return True
    return False


def scrub_envelope(env: AnswerEnvelope, auth, published=frozenset(), allowed=frozenset()) -> tuple[AnswerEnvelope, list[str]]:
    """Block values this caller may not see. If only a quoted excerpt trips the check, drop the excerpt and re-check the rest
    (findings then read ["excerpt_dropped"]); a trip anywhere else returns the safe reply, never the failing draft."""
    value_text = env.value if isinstance(env.value, str) else ""
    findings = masking.scrub(env.answer + " " + value_text, auth, published, allowed).findings
    if not findings:
        return env, []
    stripped = re.sub(r"\s{2,}", " ", _QUOTE.sub("", env.answer)).strip()
    if stripped != env.answer and not masking.scrub(stripped + " " + value_text, auth, published, allowed).findings:
        return envelope(stripped, env.value, env.sources, env.refused), ["excerpt_dropped"]
    return envelope(replies.INTERNAL), findings


_QUOTE = re.compile(r'"([^"]{25,})"')


def _n(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def check_excerpts(env: AnswerEnvelope, used_chunks: list[dict]) -> tuple[AnswerEnvelope, list[str]]:
    """Every quoted excerpt must be a whitespace-normalised, word-for-word piece of a chunk actually used (spec FR-003).
    A quotation that is not (a model slip or an edit) is dropped, so the answer cites the clause and quotes nothing."""
    texts = [_n(c["text"]) for c in used_chunks]
    findings, answer = [], env.answer

    def keep(m: re.Match) -> str:
        body = _n(m.group(1)).removesuffix(" ...").rstrip()
        if any(body in t for t in texts):
            return m.group(0)
        findings.append("EXCERPT_NOT_VERBATIM")
        return ""

    answer = _QUOTE.sub(keep, answer)
    if findings:
        answer = re.sub(r"\s{2,}", " ", answer).strip()
        env = envelope(answer, env.value, env.sources, env.refused)
    return env, findings


def check_sources(env: AnswerEnvelope, allowed: list[str]) -> tuple[AnswerEnvelope, list[str]]:
    """Every source entry must be one the engine actually used; anything else is removed (spec FR-003)."""
    keep = [s for s in env.sources if s in allowed]
    if len(keep) == len(env.sources):
        return env, []
    return envelope(env.answer, env.value, keep, env.refused), ["SOURCE_NOT_USED"]


_AMOUNT = re.compile(r"\u20b9\s?([0-9][0-9,]*)")


def amounts_in(text: str) -> list[int]:
    return [int(m.group(1).replace(",", "")) for m in _AMOUNT.finditer(text)]


def check_amounts(env: AnswerEnvelope, allowed: set[int]) -> tuple[AnswerEnvelope, list[str]]:
    """Every rupee figure the answer states, outside quoted excerpts, must be a figure the code computed or read (T099).
    A figure that is not is never shown: the answer is replaced by the safe reply."""
    stated = amounts_in(_QUOTE.sub("", env.answer))
    if all(a in allowed for a in stated):
        return env, []
    return envelope(replies.INTERNAL), ["AMOUNT_NOT_COMPUTED"]
