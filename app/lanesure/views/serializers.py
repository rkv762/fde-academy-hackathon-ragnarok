"""Per-role field allow-lists (data-model.md). A role receives exactly the keys listed for it and nothing else, so a column added to a
table can never reach a screen by accident. Sections a role may not see are ABSENT, not empty."""
from __future__ import annotations

LIST_FIELDS = {
    "customer": ("claim_no", "status", "loss_date", "intimation_date", "loss_city", "amount", "amount_basis", "last_updated"),
    "claims_executive": ("claim_no", "status", "loss_date", "intimation_date", "loss_city", "amount", "amount_basis", "last_updated",
                         "policy_no", "garage_id", "garage_name", "approver", "decision_status"),
    "claims_manager": ("claim_no", "status", "loss_date", "intimation_date", "loss_city", "amount", "amount_basis", "last_updated",
                       "policy_no", "garage_id", "garage_name", "approver", "flagged", "decision_status"),
}
SUMMARY_FIELDS = {r: ("claim_no", "status", "loss_date", "intimation_date", "loss_city", "amount", "amount_basis", "last_updated")
                  for r in ("customer",)}
SUMMARY_FIELDS["claims_executive"] = LIST_FIELDS["claims_executive"]
SUMMARY_FIELDS["claims_manager"] = LIST_FIELDS["claims_manager"]

# the sections of a claim detail each role may receive
DETAIL_SECTIONS = {
    "customer": ("summary", "timeline", "items", "payout", "garage", "grievances"),
    "claims_executive": ("summary", "timeline", "items", "payout", "garage", "grievances", "survey_remarks", "contact", "authority", "decisions"),
    "claims_manager": ("summary", "timeline", "items", "payout", "garage", "grievances", "survey_remarks", "contact", "authority", "restricted", "decisions"),
}
ITEM_FIELDS = ("part_name", "material", "category", "part_cost", "labour_cost")
GARAGE_FIELDS = {"customer": ("garage_id", "name", "city"), "claims_executive": ("garage_id", "name", "city", "cashless", "basis", "source"),
                 "claims_manager": ("garage_id", "name", "city", "cashless", "basis", "source")}
CONTACT_FIELDS = ("full_name", "phone", "email", "city", "preferred_language")


def pick(row: dict, fields: tuple[str, ...]) -> dict:
    return {k: row[k] for k in fields if k in row}


def list_row(role: str, row: dict) -> dict:
    return pick(row, LIST_FIELDS[role])
