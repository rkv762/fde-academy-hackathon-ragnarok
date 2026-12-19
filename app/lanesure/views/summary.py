"""Manager portfolio summary: counts by status and city, and referred claims by age. Every count comes from a role-scoped query, so each
equals the database count for the same filter."""
from __future__ import annotations

from datetime import date

from ..audit import events as audit
from ..security import sql
from ..security.access import Authorisation

BUCKETS = (("0-2", 0, 2), ("3-7", 3, 7), ("8+", 8, 10**6))


def portfolio(engine, auth: Authorisation, as_of: date) -> dict:
    by_status = {r["key"]: r["n"] for r in sql.run(engine.conn, auth, "summary_by_status", {}).rows}
    by_city = {r["key"]: r["n"] for r in sql.run(engine.conn, auth, "summary_by_city", {"status": None}).rows}
    ages = {k: 0 for k, _, _ in BUCKETS}
    for r in sql.run(engine.conn, auth, "referred_dates", {}).rows:
        days = (as_of - date.fromisoformat(r["d"][:10])).days
        for k, lo, hi in BUCKETS:
            if lo <= days <= hi:
                ages[k] += 1
                break
    audit.note("view.read", resource_type="summary", outcome="ok", rows_returned=len(by_status))
    return {"by_status": by_status, "by_city": by_city, "referred_by_age": ages, "basis": "days since the claim was last updated"}
