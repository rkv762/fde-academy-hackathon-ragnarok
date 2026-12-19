"""Approval authority by payable amount (SOP section 5, manual 8.2), with circular overrides for a region and cause.

Regions come from manual sections 1.23 and 1.24 (West-3: Pune, Kolhapur, Satara; North-2: Delhi, Gurugram, Noida, Ghaziabad).
An override applies only to claims handled in its own region (manual 2.6), only for its cause, and only for claims intimated
inside the dates its circular or memo names.
"""
from __future__ import annotations

from datetime import date

# Region -> cities, and the cause and intimation window each region's circular or memo names.
# West-3: circular LS/CL/2026/44 paragraph 1 (heavy rainfall or flooding, intimated on or after 1 Dec 2026 and before 31 Jan 2027).
# North-2: memo NR-2/2026/14 paragraph 1 (flood and waterlogging, intimated on or after 1 Dec 2026).
REGION_RULES = {
    "West-3": {"cities": {"Pune", "Kolhapur", "Satara"}, "causes": ("flood", "rain"),
               "intimated_from": "2026-12-01", "intimated_before": "2027-01-31"},
    "North-2": {"cities": {"Delhi", "Gurugram", "Noida", "Ghaziabad"}, "causes": ("flood", "waterlog"),
                "intimated_from": "2026-12-01", "intimated_before": None},
}
REGION_CITIES = {name: rule["cities"] for name, rule in REGION_RULES.items()}  # kept for existing imports


def region_of_city(city: str | None) -> str | None:
    return next((name for name, rule in REGION_RULES.items() if city in rule["cities"]), None)


def cause_matches(region: str, cause: str | None) -> bool:
    low = (cause or "").lower()
    return any(w in low for w in REGION_RULES[region]["causes"])


def window_ok(region: str, intimated: str | None) -> bool | None:
    """True or False for a known intimation date (ISO text), None when it is not known."""
    if not intimated:
        return None
    rule = REGION_RULES[region]
    if intimated < rule["intimated_from"]:
        return False
    return not (rule["intimated_before"] and intimated >= rule["intimated_before"])


def override_in_force(tables: dict, region: str, on: date) -> dict | None:
    for ov in tables["approval"]["overrides"]:
        if ov["region"] != region or ov.get("doc_status", "in_force") != "in_force":
            continue
        frm = date.fromisoformat(ov["effective_from"])
        if on < frm or (ov.get("effective_to") and on > date.fromisoformat(ov["effective_to"])):
            continue
        return ov
    return None


def override_for(tables: dict, claim: dict, on: date) -> dict | None:
    """An approval override in force on the approval day that names this claim's region, cause and intimation date."""
    region = region_of_city(claim["loss_city"])
    if region is None or not cause_matches(region, claim["cause"]) or not window_ok(region, claim["intimation_date"]):
        return None
    return override_in_force(tables, region, on)


def decide(amount: int, ctl: bool, executive_limit: int, manager_limit: int) -> str:
    """The approver by payable amount. Every constructive total loss and any amount above the manager limit goes to the Head."""
    if ctl or amount > manager_limit:
        return "Head of Claims"
    return "claims executive" if amount <= executive_limit else "claims manager"
