"""Claim, policy, payment and survey lookups (T043). Every call goes through the whitelisted, role-scoped templates of
security/sql.py with the caller's Authorisation; a row the caller may not see is simply not returned, so a denied claim
and a claim that does not exist look the same."""
from __future__ import annotations

import sqlite3

from ..audit import events as audit
from ..security import sql
from ..security.access import Authorisation


class ClaimTools:
    def __init__(self, conn: sqlite3.Connection, auth: Authorisation):
        self.conn, self.auth = conn, auth

    def _one(self, name: str, **params) -> dict | None:
        rows = sql.run(self.conn, self.auth, name, params).rows
        return rows[0] if rows else None

    def _decide(self, resource_type: str, ref: str, row: dict | None) -> dict | None:
        """Record the object-level access decision (auth.decision). A denied claim and a missing one look the same to the
        caller; the trail records "denied" when the caller's row scope could have hidden it and "not_found" otherwise."""
        outcome = "allowed" if row else ("denied" if self.auth.row_scope != "all" else "not_found")
        audit.note("auth.decision", resource_type=resource_type, resource_ref=ref, outcome=outcome, allowed=bool(row),
                   reason_code=None if row else "NO_ACCESS_OR_NOT_FOUND")
        return row

    def claim(self, claim_no: str) -> dict | None:
        return self._decide("claim", claim_no, self._one("claim_by_no", claim_no=claim_no))

    def claims_for_customer(self, customer_id: str) -> list[dict]:
        return sql.run(self.conn, self.auth, "claims_for_customer", {"customer_id": customer_id}).rows

    def policy(self, policy_no: str) -> dict | None:
        return self._decide("policy", policy_no, self._one("policy_by_no", policy_no=policy_no))

    def policies_for_customer(self, customer_id: str) -> list[dict]:
        return sql.run(self.conn, self.auth, "policies_for_customer", {"customer_id": customer_id}).rows

    def items(self, claim_no: str) -> list[dict]:
        return sql.run(self.conn, self.auth, "claim_items_for_claim", {"claim_no": claim_no}).rows

    def payments(self, claim_no: str) -> list[dict]:
        return sql.run(self.conn, self.auth, "payments_for_claim", {"claim_no": claim_no}).rows

    def surveys(self, claim_no: str) -> sql.QueryResult:
        return sql.run(self.conn, self.auth, "surveys_for_claim", {"claim_no": claim_no})

    def grievances(self, claim_no: str) -> sql.QueryResult:
        return sql.run(self.conn, self.auth, "grievances_for_claim", {"claim_no": claim_no})

    def contact(self, customer_id: str) -> dict | None:
        return self._one("customer_contact", customer_id=customer_id)

    def count(self, status: str, city: str | None = None) -> int:
        if city:
            return int(sql.run(self.conn, self.auth, "count_claims_by_status_city", {"status": status, "city": city}).rows[0]["n"])
        return int(sql.run(self.conn, self.auth, "count_claims_by_status", {"status": status}).rows[0]["n"])

    def garage(self, garage_id: str) -> dict | None:
        return self._decide("garage", garage_id, self._one("garage_by_id", garage_id=garage_id))

    def claim_rank(self, claim: dict, policy: dict) -> int | None:
        """Position of this claim among the policy's own-damage claims in the policy year, by intimation order, a rejected
        claim not counted (add-on clause N3)."""
        rows = sql.run(self.conn, self.auth, "claims_for_policy", {"policy_no": claim["policy_no"]}).rows
        live = [r["claim_no"] for r in rows if r["status"] != "rejected"
                and policy["start_date"] <= r["intimation_date"] <= policy["end_date"]]
        return live.index(claim["claim_no"]) + 1 if claim["claim_no"] in live else None
