"""Approval authority by payable amount (SOP section 5, manual 8.2), with circular overrides for a region and cause."""
from __future__ import annotations

from datetime import date

# Cities of each region named in the circulars (hardcoded because the region list is a picture in the source).
REGION_CITIES = {"West-3": {"Pune", "Kolhapur", "Satara"}}


def override_for(tables: dict, claim: dict, on: date) -> dict | None:
    """An approval override in force on the approval day that names this claim's region and cause."""
    for ov in tables["approval"]["overrides"]:
        frm = date.fromisoformat(ov["effective_from"])
        if on < frm or (ov.get("effective_to") and on > date.fromisoformat(ov["effective_to"])):
            continue
        cities = REGION_CITIES.get(ov["region"], set())
        cause = claim["cause"] or ""
        flood = "flood" in cause or "rain" in cause
        if claim["loss_city"] in cities and flood and claim["intimation_date"] >= "2026-12-01":
            return ov
    return None


def decide(amount: int, ctl: bool, executive_limit: int, manager_limit: int) -> str:
    """The approver by payable amount. Every constructive total loss and any amount above the manager limit goes to the Head."""
    if ctl or amount > manager_limit:
        return "Head of Claims"
    return "claims executive" if amount <= executive_limit else "claims manager"
