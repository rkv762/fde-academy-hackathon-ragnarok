"""Masking and the output scrubber (spec FR-012, FR-013; constitution Principle III).

Masking happens in the data layer for structured fields (security/sql.py) and here for text. The scrubber is
the last check before an answer leaves: it reports any value the caller may not see.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .access import Authorisation

# Phone: Indian mobile (5+5 digits, optional +91) or a grouped number such as 1800 123 4567. Not preceded by a
# letter, digit, plus or hyphen, so claim numbers (CL-26-0004577) and dates are not mistaken for phones.
_PHONE = re.compile(r"(?<![\w+\-])(?:\+?91[\s\-]?)?(?:\d{5}[\s\-]?\d{5}|\d{3,4}[\s\-]\d{3}[\s\-]\d{4})(?![\w\-])")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_AADHAAR = re.compile(r"(?<![\w+\-])\d{4}[ \-]?\d{4}[ \-]?\d{4}(?![\w\-])")
_SECRETS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"gsk_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]*"),
    re.compile(r"-----BEGIN [A-Z ]+-----[\s\S]*?(?:-----END [A-Z ]+-----|$)"),
    re.compile(r"(?i)\b(?:password|passwd|pwd|secret|api[_\- ]?key|token)\s*[:=]\s*\S+"),
]
_MASK = "X"


def mask_phone(value: str) -> str:
    """Keep only the last four characters (digits), mask the rest and drop spacing and the country code."""
    digits = re.sub(r"\D", "", value)
    return _MASK * max(len(digits) - 4, 6) + digits[-4:]


def mask_email(value: str) -> str:
    """Keep the last four characters of the address; nothing identifying remains."""
    return "*" * max(len(value) - 4, 4) + value[-4:]


def mask_aadhaar(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    return "XXXX XXXX " + digits[-4:]


def load_published_contacts(path: str) -> frozenset[str]:
    """LaneSure's own published helpline numbers and claims-desk emails (not personal data), one per line."""
    if not path:
        return frozenset()
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return frozenset()
    return frozenset(l.strip() for l in lines if l.strip() and not l.lstrip().startswith("#"))


def _published(match: str, published: frozenset[str]) -> bool:
    norm = re.sub(r"[\s\-]", "", match).lower()
    return any(re.sub(r"[\s\-]", "", p).lower() == norm for p in published)


def _strip_secrets(text: str) -> str:
    for pat in _SECRETS:
        text = pat.sub("[removed]", text)
    return text


def mask_text(text: str, auth: Authorisation, published: frozenset[str] = frozenset()) -> str:
    """Apply the caller's masking rules to free text; strip secret-like strings for every role."""
    text = _strip_secrets(text)
    text = _AADHAAR.sub(lambda m: mask_aadhaar(m.group(0)), text)
    if "phone" in auth.masked_columns:
        text = _PHONE.sub(lambda m: m.group(0) if _published(m.group(0), published) else mask_phone(m.group(0)), text)
    if "email" in auth.masked_columns:
        text = _EMAIL.sub(lambda m: m.group(0) if _published(m.group(0), published) else mask_email(m.group(0)), text)
    return text


@dataclass
class ScrubResult:
    findings: list[str] = field(default_factory=list)  # kinds: phone, email, aadhaar, secret

    @property
    def clean(self) -> bool:
        return not self.findings


def scrub(text: str, auth: Authorisation, published: frozenset[str] = frozenset(),
          allowed: frozenset[str] = frozenset()) -> ScrubResult:
    """Report values in `text` that this caller may not see.

    `published`: LaneSure's own contact details, never personal data. `allowed`: values the caller may see
    (for a customer, their own phone and email).
    """
    res = ScrubResult()
    if any(p.search(text) for p in _SECRETS):
        res.findings.append("secret")
    if _AADHAAR.search(text):
        res.findings.append("aadhaar")
    phone_ok = "phone" not in auth.masked_columns and auth.role != "customer"
    email_ok = "email" not in auth.masked_columns and auth.role != "customer"
    for m in _PHONE.finditer(text):
        if not (phone_ok or _published(m.group(0), published) or _published(m.group(0), allowed)):
            res.findings.append("phone")
            break
    for m in _EMAIL.finditer(text):
        if not (email_ok or _published(m.group(0), published) or _published(m.group(0), allowed)):
            res.findings.append("email")
            break
    return res
