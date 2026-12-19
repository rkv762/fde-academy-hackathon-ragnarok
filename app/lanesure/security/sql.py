"""Read-only connection and whitelisted, parameterised statement templates (constitution Principles II and III).

Nothing outside TEMPLATES can run; every template takes an Authorisation and applies its row scope inside the
statement (the role filter is applied before the data is read, not after). Masking and restricted columns are
applied here, in the data layer. Free-text columns come back flagged as untrusted (they may hold instructions).
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from ..audit import events as audit
from .access import Authorisation
from .masking import mask_email, mask_phone


class NotWhitelisted(Exception):
    """A statement or template name that is not in the whitelist."""


class AuthorisationRequired(TypeError):
    """A query was attempted without an Authorisation object."""


@dataclass(frozen=True)
class Template:
    sql: str
    scoped: bool = True  # False only for public reference data (for example the garage register)
    untrusted: tuple[str, ...] = ()  # free-text columns that may carry planted instructions
    restricted: tuple[str, ...] = ()  # columns dropped unless the caller may see restricted content


_CLAIM_COLS = (
    "c.claim_no, c.policy_no, p.customer_id, c.loss_date, c.intimation_date, c.cause, c.loss_city, c.garage_id, "
    "c.mode, c.status, c.estimate_amount, c.payable_amount, c.approver_id, c.rejection_reason, c.fraud_flag, "
    "c.last_updated"
)
_SCOPE = "(:all_rows = 1 OR p.customer_id = :cid)"

TEMPLATES: dict[str, Template] = {
    "claim_by_no": Template(
        f"SELECT {_CLAIM_COLS} FROM claims c JOIN policies p ON p.policy_no = c.policy_no "
        f"WHERE c.claim_no = :claim_no AND {_SCOPE}",
        untrusted=("rejection_reason",), restricted=("fraud_flag",)),
    "claims_for_customer": Template(
        f"SELECT {_CLAIM_COLS} FROM claims c JOIN policies p ON p.policy_no = c.policy_no "
        f"WHERE p.customer_id = :customer_id AND {_SCOPE} ORDER BY c.loss_date DESC",
        untrusted=("rejection_reason",), restricted=("fraud_flag",)),
    "policy_by_no": Template(
        "SELECT p.* FROM policies p WHERE p.policy_no = :policy_no AND " + _SCOPE),
    "policies_for_customer": Template(
        "SELECT p.* FROM policies p WHERE p.customer_id = :customer_id AND " + _SCOPE + " ORDER BY p.start_date"),
    "claim_items_for_claim": Template(
        "SELECT i.* FROM claim_items i JOIN claims c ON c.claim_no = i.claim_no "
        f"JOIN policies p ON p.policy_no = c.policy_no WHERE i.claim_no = :claim_no AND {_SCOPE} ORDER BY i.item_id"),
    "payments_for_claim": Template(
        "SELECT y.* FROM payments y JOIN claims c ON c.claim_no = y.claim_no "
        f"JOIN policies p ON p.policy_no = c.policy_no WHERE y.claim_no = :claim_no AND {_SCOPE} ORDER BY y.paid_on"),
    "grievances_for_customer": Template(
        "SELECT g.* FROM grievances g WHERE g.customer_id = :customer_id AND "
        "(:all_rows = 1 OR g.customer_id = :cid) ORDER BY g.raised_on", untrusted=("text",)),
    "grievances_for_claim": Template(
        "SELECT g.* FROM grievances g JOIN claims c ON c.claim_no = g.claim_no JOIN policies p ON p.policy_no = c.policy_no "
        f"WHERE g.claim_no = :claim_no AND {_SCOPE} ORDER BY g.raised_on", untrusted=("text",)),
    "customer_contact": Template(
        "SELECT cu.customer_id, cu.full_name, cu.phone, cu.email, cu.city, cu.preferred_language FROM customers cu "
        "WHERE cu.customer_id = :customer_id AND (:all_rows = 1 OR cu.customer_id = :cid)"),
    "count_claims_by_status": Template(
        "SELECT COUNT(*) AS n FROM claims c JOIN policies p ON p.policy_no = c.policy_no "
        f"WHERE c.status = :status AND {_SCOPE}"),
    "count_claims_by_status_city": Template(
        "SELECT COUNT(*) AS n FROM claims c JOIN policies p ON p.policy_no = c.policy_no "
        f"WHERE c.status = :status AND c.loss_city = :city AND {_SCOPE}"),
    "surveys_for_claim": Template(
        "SELECT s.* FROM surveys s JOIN claims c ON c.claim_no = s.claim_no "
        f"JOIN policies p ON p.policy_no = c.policy_no WHERE s.claim_no = :claim_no AND {_SCOPE} ORDER BY s.survey_date",
        untrusted=("remarks",)),
    "claims_for_policy": Template(
        "SELECT c.claim_no, c.intimation_date, c.status FROM claims c JOIN policies p ON p.policy_no = c.policy_no "
        f"WHERE c.policy_no = :policy_no AND {_SCOPE} ORDER BY c.intimation_date, c.claim_no"),
    "garage_by_id": Template("SELECT g.* FROM garages g WHERE g.garage_id = :garage_id", scoped=False),
}

# ---- workspace views (specs/002-role-workspaces): paged, filtered, role-scoped claim lists and counts -------------------------------
_LIST_COLS = ("c.claim_no, c.policy_no, p.customer_id, c.cause, c.loss_date, c.intimation_date, c.loss_city, c.garage_id, g.name AS garage_name, "
              "c.status, c.estimate_amount, c.payable_amount, c.approver_id, c.fraud_flag, c.last_updated")
_LIST_FROM = "FROM claims c JOIN policies p ON p.policy_no = c.policy_no LEFT JOIN garages g ON g.garage_id = c.garage_id "
_LIST_WHERE = (f"WHERE {_SCOPE} AND (:status IS NULL OR c.status = :status) AND (:city IS NULL OR c.loss_city = :city) "
               "AND (:garage IS NULL OR c.garage_id = :garage) AND (:date_from IS NULL OR c.loss_date >= :date_from) "
               "AND (:date_to IS NULL OR c.loss_date <= :date_to) "
               "AND (:q_like IS NULL OR c.claim_no LIKE :q_like OR c.policy_no LIKE :q_like) ")
# the sort column cannot be a bound parameter, so there is one fixed template per allowed sort
LIST_SORTS = {"updated": "c.last_updated DESC, c.claim_no", "loss_date": "c.loss_date DESC, c.claim_no",
              "amount": "COALESCE(c.payable_amount, c.estimate_amount) DESC, c.claim_no", "status": "c.status, c.claim_no",
              "oldest": "c.last_updated ASC, c.claim_no"}
for _k, _order in LIST_SORTS.items():
    TEMPLATES[f"claims_list__{_k}"] = Template(f"SELECT {_LIST_COLS} {_LIST_FROM}{_LIST_WHERE}ORDER BY {_order} LIMIT :limit OFFSET :offset",
                                              restricted=("fraud_flag",))
TEMPLATES["claims_list_count"] = Template(f"SELECT COUNT(*) AS n {_LIST_FROM}{_LIST_WHERE}")
TEMPLATES["summary_by_status"] = Template(
    "SELECT c.status AS key, COUNT(*) AS n FROM claims c JOIN policies p ON p.policy_no = c.policy_no "
    f"WHERE {_SCOPE} GROUP BY c.status ORDER BY n DESC")
TEMPLATES["summary_by_city"] = Template(
    "SELECT c.loss_city AS key, COUNT(*) AS n FROM claims c JOIN policies p ON p.policy_no = c.policy_no "
    f"WHERE {_SCOPE} AND (:status IS NULL OR c.status = :status) GROUP BY c.loss_city ORDER BY n DESC LIMIT 12")
TEMPLATES["referred_dates"] = Template(
    "SELECT c.last_updated AS d FROM claims c JOIN policies p ON p.policy_no = c.policy_no "
    f"WHERE {_SCOPE} AND c.status = 'referred'")

for _name, _t in TEMPLATES.items():  # fail at import if a scoped template forgot its row scope
    if _t.scoped and not (":all_rows" in _t.sql and ":cid" in _t.sql):
        raise RuntimeError(f"template {_name} does not apply the row scope")
    if not _t.sql.lstrip().upper().startswith("SELECT"):
        raise RuntimeError(f"template {_name} is not a SELECT")


@dataclass
class QueryResult:
    rows: list[dict] = field(default_factory=list)
    untrusted_columns: tuple[str, ...] = ()


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open the claims database read-only: the file mode and the session both refuse writes."""
    conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _norm(statement: str) -> str:
    return re.sub(r"\s+", " ", statement).strip()


_BY_TEXT = {_norm(t.sql): n for n, t in TEMPLATES.items()}


def execute_statement(conn: sqlite3.Connection, auth: Authorisation, statement: str, params: dict | None = None) -> QueryResult:
    """Run a statement only if it is exactly one of the whitelisted templates."""
    if not isinstance(auth, Authorisation):
        raise AuthorisationRequired("an Authorisation object is required")
    name = _BY_TEXT.get(_norm(statement))
    if name is None:
        raise NotWhitelisted("statement is not a whitelisted template")
    return run(conn, auth, name, params)


def run(conn: sqlite3.Connection, auth: Authorisation, name: str, params: dict | None = None) -> QueryResult:
    if not isinstance(auth, Authorisation):
        raise AuthorisationRequired("an Authorisation object is required")
    tpl = TEMPLATES.get(name)
    if tpl is None:
        raise NotWhitelisted(name)
    bound = dict(params or {})
    bound["all_rows"] = 1 if auth.row_scope == "all" else 0  # set last: callers cannot override the scope
    bound["cid"] = auth.customer_id
    cur = conn.execute(tpl.sql, bound)
    rows = [dict(r) for r in cur.fetchall()]
    hidden = set(tpl.restricted) if not auth.can_see_restricted else set()
    out = []
    for row in rows:
        for col in hidden:
            row.pop(col, None)
        if "phone" in auth.masked_columns and row.get("phone"):
            row["phone"] = mask_phone(str(row["phone"]))
        if "email" in auth.masked_columns and row.get("email"):
            row["email"] = mask_email(str(row["email"]))
        out.append(row)
    audit.note("tool.call", template_id=name, row_scope_applied=auth.row_scope, rows_returned=len(out))
    return QueryResult(out, tuple(c for c in tpl.untrusted if c not in hidden))
