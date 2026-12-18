"""Output validation, the last stage before an answer leaves (spec FR-003, FR-012, FR-013; Principle II).

Foundation: the scrubber fails closed. Amount, citation and excerpt checks are added by tasks T048 and T068.
"""
from __future__ import annotations

from . import replies
from .schemas import AnswerEnvelope, envelope
from .security import masking


def scrub_envelope(env: AnswerEnvelope, auth, published=frozenset(), allowed=frozenset()) -> tuple[AnswerEnvelope, list[str]]:
    findings = masking.scrub(env.answer, auth, published, allowed).findings
    if findings:
        return envelope(replies.INTERNAL), findings  # never return the failing draft
    return env, []
