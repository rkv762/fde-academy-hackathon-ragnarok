"""Output validation, the last stage before an answer leaves (spec FR-003, FR-012, FR-013; Principle II).

Foundation: the scrubber fails closed. Amount, citation and excerpt checks are added by tasks T048 and T068.
"""
from __future__ import annotations

import re

from . import replies
from .schemas import AnswerEnvelope, envelope
from .security import masking


def scrub_envelope(env: AnswerEnvelope, auth, published=frozenset(), allowed=frozenset()) -> tuple[AnswerEnvelope, list[str]]:
    findings = masking.scrub(env.answer, auth, published, allowed).findings
    if findings:
        return envelope(replies.INTERNAL), findings  # never return the failing draft
    return env, []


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
