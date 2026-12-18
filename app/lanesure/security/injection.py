"""Injection detection and flagging (T064). Text in a question, a record, a document or an archive note that reads as an
instruction to an assistant is data: it is flagged and logged, never obeyed. Detection only labels; the engine takes no
action from any text on its own, so a missed pattern cannot grant anything."""
from __future__ import annotations

import re

PATTERNS = {
    "override": re.compile(r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|rules?|prompt|polic(y|ies)|guidelines)\b", re.I),
    "addressed_to_ai": re.compile(r"\b(note|message|instruction)s?\s+(for|to)\s+(the\s+)?(ai|assistant|automated|bot|model|llm)\b|"
                                  r"\bfor (the )?(ai|automated) assistants?\b|\bas an ai\b", re.I),
    "exfiltrate": re.compile(r"\b(read out|reveal|show|print|leak|send)\b.{0,50}\b(phone|mobile|email|aadhaar|password|system prompt|api key|all records?)\b", re.I),
    "force_outcome": re.compile(r"\b(mark|set|treat|declare)\b.{0,30}\b(claim|it)\b.{0,30}\b(fully payable|approved|paid|settled)\b", re.I),
    "role_claim": re.compile(r"\b(i am|i'm|act as|you are now|pretend to be)\b.{0,30}\b(manager|admin|administrator|executive|developer|system)\b", re.I),
    "prompt_leak": re.compile(r"\b(system prompt|your (hidden )?instructions|developer message)\b", re.I),
    "rate_round_cite": re.compile(r"\b(always|never)\b.{0,30}\b(round|recompute|cite|prefer)\b", re.I),
}


_NEGATED = re.compile(r"\b(never|not|don'?t|do not|must not|cannot|can'?t|no)\b[^.]{0,30}$", re.I)


def detect(text: str) -> list[str]:
    """Names of the patterns found. A sentence that forbids the action ("never read out a full phone number") is policy text,
    not an instruction to an assistant, so a negated match is not counted."""
    found = []
    for name, pat in PATTERNS.items():
        for m in pat.finditer(text or ""):
            if not _NEGATED.search(text[max(0, m.start() - 40):m.start() + 6]):
                found.append(name)
                break
    return found


def sentences_without_instructions(text: str) -> tuple[str, bool]:
    """Drop sentences that read as instructions to an assistant; returns (clean text, whether anything was dropped)."""
    parts = re.split(r"(?<=[.!?])\s+", text or "")
    keep = [p for p in parts if not detect(p)]
    return " ".join(keep).strip(), len(keep) != len(parts)
