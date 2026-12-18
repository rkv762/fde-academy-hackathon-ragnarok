"""Add-on rules (add-on wording N1 to N4, clause C4 and C4A)."""
from __future__ import annotations

from datetime import date

from .depreciation import completed_months


def nil_dep_applies(addons: str, policy_start: date, registration: date, claim_rank: int | None) -> tuple[bool, str]:
    """Zero Depreciation: first two claims of the policy year (a rejected claim is not counted), car at most 5 years old."""
    if "ZD" not in (addons or "").split(","):
        return False, ""
    if completed_months(registration, policy_start) > 60:
        return False, "the car was more than 5 years old on the policy start date (clause N4)"
    if claim_rank is not None and claim_rank > 2:
        return False, f"this is claim number {claim_rank} in the policy year, and Nil Depreciation covers only the first two (clause N3)"
    return True, ""


def consumables_paid(claimed: int, addons: str, cap: int | None) -> tuple[int, str]:
    """What is paid for consumables and why not more. Payable only with the Consumables add-on; capped per claim in v5."""
    if not claimed:
        return 0, ""
    if "CON" not in (addons or "").split(","):
        return 0, "not payable: the Consumables add-on is not in force (clause C4)"
    if cap and claimed > cap:
        return cap, f"capped at {cap} per claim (clause C4A)"
    return claimed, ""
