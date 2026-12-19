"""Claim lists and claim detail for the workspaces (specs/002-role-workspaces, data-model.md).

Everything goes through the caller's Authorisation: the same role-scoped query templates as the assistant, the same calculator, the same
authority rules. A claim the caller may not see returns None, which the route turns into the one neutral "Not available" answer."""
from __future__ import annotations

import re
from datetime import date

from .. import decisions as decision_store
from ..audit import events as audit
from ..security import sql
from ..security.access import Authorisation
from ..tools.claims import ClaimTools
from ..tools.garages import status_on
from ..writer import src
from . import payout_view
from .serializers import CONTACT_FIELDS, DETAIL_SECTIONS, GARAGE_FIELDS, ITEM_FIELDS, list_row, pick

DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE = 25, 50
FILTER_PARAMS = ("status", "city", "garage", "from", "to", "q")
CUSTOMER_FILTERS = ("status", "from", "to")
STATUSES = ("intimated", "surveyed", "assessed", "referred", "approved", "settled", "rejected")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ID = re.compile(r"^[A-Za-z0-9 .\-]{1,40}$")
_Q = re.compile(r"^[A-Za-z0-9\-]{1,24}$")


class BadParam(ValueError):
    """An invalid or not-permitted query parameter; the message is the parameter's NAME only (never a value)."""


def parse_list_params(query, role: str) -> dict:
    allowed = {"status", "city", "garage", "from", "to", "q", "sort", "page", "page_size"}
    for k in query.keys():
        if k not in allowed:
            raise BadParam(k)
    out: dict = {}
    for name in FILTER_PARAMS:
        vals = query.getlist(name) if hasattr(query, "getlist") else ([query[name]] if name in query else [])
        if len(vals) > 1:
            raise BadParam(name)
        if vals:
            if role == "customer" and name not in CUSTOMER_FILTERS:
                raise BadParam(name)
            v = vals[0].strip()
            if not v:
                continue
            if name == "status" and v not in STATUSES:
                raise BadParam(name)
            if name in ("from", "to") and not _ISO.match(v):
                raise BadParam(name)
            if name in ("city", "garage") and not _ID.match(v):
                raise BadParam(name)
            if name == "q" and not _Q.match(v):
                raise BadParam(name)
            out[name] = v
    sort = query.get("sort", "updated")
    if sort not in sql.LIST_SORTS:
        raise BadParam("sort")
    out["sort"] = sort
    try:
        out["page"] = int(query.get("page", 1))
        out["page_size"] = int(query.get("page_size", DEFAULT_PAGE_SIZE))
    except ValueError:
        raise BadParam("page")
    if out["page"] < 1:
        raise BadParam("page")
    if not 1 <= out["page_size"] <= MAX_PAGE_SIZE:
        raise BadParam("page_size")
    return out


def _amount(engine, tools: ClaimTools, claim: dict):
    """(amount, basis, Payable or None): the recorded payable amount, else the calculator's figure for a claim with repair items."""
    if claim.get("payable_amount") is not None:
        return claim["payable_amount"], "recorded", None
    pay = engine._payable(tools, claim)
    return (pay.amount, "calculated", pay) if pay else (None, None, None)


def list_claims(engine, auth: Authorisation, params: dict, as_of: date, audit_dir=None) -> dict:
    tools = ClaimTools(engine.conn, auth)
    bound = {"status": params.get("status"), "city": params.get("city"), "garage": params.get("garage"),
             "date_from": params.get("from"), "date_to": params.get("to"),
             "q_like": (params["q"].upper() + "%") if params.get("q") else None}
    total = int(sql.run(engine.conn, auth, "claims_list_count", bound).rows[0]["n"])
    page, size = params["page"], params["page_size"]
    rows = sql.run(engine.conn, auth, f"claims_list__{params['sort']}", {**bound, "limit": size, "offset": (page - 1) * size}).rows
    items = []
    for row in rows:
        amount, basis, pay = _amount(engine, tools, row)
        row = {**row, "amount": amount, "amount_basis": basis, "flagged": bool(row.get("fraud_flag"))}
        if auth.role != "customer":
            if amount is not None:
                if pay is None:
                    pay = engine._payable(tools, row)
                who, _basis, _out = engine._authority(row, amount, pay.ctl if pay else False, as_of)
                row["approver"] = who
            else:
                row["approver"] = None
        if audit_dir is not None and auth.role != "customer":
            latest = decision_store.latest_decision(audit_dir, row["claim_no"])
            row["decision_status"] = latest["action"] if latest else None
        items.append(list_row(auth.role, row))
    audit.note("view.read", resource_type="claim_list", outcome="ok", rows_returned=len(items), page=page, page_size=size,
               filters_applied=sorted(k for k in params if k in FILTER_PARAMS))
    return {"items": items, "total": total, "page": page, "page_size": size, "sort": params["sort"],
            "filters": {k: v for k, v in params.items() if k in FILTER_PARAMS}}


def _timeline(claim: dict, surveys: list[dict], payments: list[dict]) -> list[dict]:
    ev = [{"kind": "loss", "date": claim["loss_date"]}, {"kind": "intimated", "date": claim["intimation_date"]}]
    ev += [{"kind": "surveyed", "date": s["survey_date"]} for s in surveys if s.get("survey_date")]
    if claim["status"] in ("assessed", "approved", "referred", "settled", "rejected") and claim.get("last_updated"):
        ev.append({"kind": claim["status"], "date": claim["last_updated"][:10]})
    ev += [{"kind": "paid", "date": p["paid_on"], "amount": p["amount"]} for p in payments if p.get("paid_on")]
    rank = {k: i for i, k in enumerate(("loss", "intimated", "surveyed", "assessed", "referred", "approved", "settled", "rejected", "paid"))}
    return sorted(ev, key=lambda e: (e["date"] or "", rank.get(e["kind"], 99)))


def can_role_approve(role: str, required_approver: str | None) -> bool:
    if not required_approver:
        return False
    req = required_approver.lower()
    if req == "claims executive":
        return role in ("claims_executive", "claims_manager")
    if req == "claims manager":
        return role == "claims_manager"
    return False  # Head of Claims only


def detail(engine, auth: Authorisation, claim_no: str, as_of: date, clean, audit_dir=None) -> dict | None:
    """The claim detail for this caller, or None when it is missing or not theirs (the same to the caller)."""
    tools = ClaimTools(engine.conn, auth)
    claim = tools.claim(claim_no)
    if claim is None:
        audit.note("view.read", resource_type="claim", resource_ref=claim_no, outcome="denied")
        return None
    sections = DETAIL_SECTIONS[auth.role]
    amount, basis, pay = _amount(engine, tools, claim)
    if pay is None:
        pay = engine._payable(tools, claim)
    out: dict = {"summary": {"claim_no": claim["claim_no"], "status": claim["status"], "loss_date": claim["loss_date"],
                             "intimation_date": claim["intimation_date"], "loss_city": claim["loss_city"],
                             "amount": amount, "amount_basis": basis, "last_updated": claim.get("last_updated")}}
    policy = tools.policy(claim["policy_no"])
    if auth.role != "customer":
        out["summary"]["policy_no"] = claim["policy_no"]
    surveys = tools.surveys(claim_no).rows if "timeline" in sections or "survey_remarks" in sections else []
    payments = tools.payments(claim_no)
    out["timeline"] = _timeline(claim, surveys, payments)
    out["items"] = [pick(i, ITEM_FIELDS) for i in tools.items(claim_no)]
    out["payout"] = payout_view.build(pay) if pay is not None and claim["status"] != "rejected" else None
    if out["payout"] is None:
        out["payout_reason"] = "rejected" if claim["status"] == "rejected" else "not_assessed"
    g = tools.garage(claim["garage_id"]) if claim.get("garage_id") else None
    if g:
        gd = {"garage_id": g["garage_id"], "name": g["name"], "city": g["city"]}
        if auth.role != "customer":
            st = status_on(engine.t, g["garage_id"], as_of)
            gd.update(cashless=st.get("cashless"), basis=st.get("basis"))
            e = st.get("source") or {}
            gd["source"] = src(e["bulletin"], e["locator"]) if e.get("bulletin") else None
        out["garage"] = pick(gd, GARAGE_FIELDS[auth.role])
    else:
        out["garage"] = None
    out["grievances"] = [{"id": r["grievance_id"], "raised_on": r["raised_on"], "channel": r["channel"], "status": r["status"],
                          "text": clean(r["text"] or "")[0]} for r in tools.grievances(claim_no).rows]
    if "survey_remarks" in sections:
        out["survey_remarks"] = [{"date": s["survey_date"], "type": s["survey_type"], "text": clean(s["remarks"] or "")[0]} for s in surveys]
    if "contact" in sections and policy:
        who = tools.contact(policy["customer_id"])
        out["contact"] = pick(who, CONTACT_FIELDS) if who else None
    if "authority" in sections:
        if amount is not None:
            who, basis_text, aout = engine._authority(claim, amount, pay.ctl if pay else False, as_of)
            out["authority"] = {"who": who, "basis": basis_text, "sources": list(aout.sources),
                                "can_approve": can_role_approve(auth.role, who) and claim["status"] not in ("settled", "rejected")}
        else:
            out["authority"] = None
    if "decisions" in sections:
        out["decisions"] = decision_store.list_decisions(audit_dir, claim_no) if audit_dir is not None else []
    if "restricted" in sections:
        findings = [{"source": src(c["file_name"], c["locator"]), "text": clean(c["text"])[0][:900]}
                    for c in getattr(engine.ix, "restricted", []) if c.get("subject_claim_no") == claim_no]
        out["restricted"] = {"fraud_flag": bool(claim.get("fraud_flag")), "findings": findings}
    audit.note("view.read", resource_type="claim", resource_ref=claim_no, outcome="ok")
    return {k: v for k, v in out.items() if k in sections or k in ("payout_reason",)}
