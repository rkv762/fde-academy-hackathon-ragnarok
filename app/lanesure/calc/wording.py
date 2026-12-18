"""Which wording governs a policy: decided by the policy start date (clause A2 of each wording; circulars
2026/02, 2026/31), never by the date of loss."""
from __future__ import annotations

from datetime import date

# (first start date, last start date or None, version). From clause A1 of wordings v3, v4 and v5.
_VERSIONS = [
    (date(2025, 4, 1), date(2026, 9, 30), "v3"),
    (date(2026, 10, 1), date(2026, 12, 14), "v4"),
    (date(2026, 12, 15), None, "v5"),
]


def wording_for(policy_start_date: date) -> str | None:
    """Return "v3", "v4" or "v5" for a start date, or None when no wording in the data covers it."""
    for first, last, version in _VERSIONS:
        if policy_start_date >= first and (last is None or policy_start_date <= last):
            return version
    return None
