"""Payable amount for an own-damage claim, in code (constitution Principle II; clause C8 order).

parts less depreciation, plus labour, plus consumables where clause C4 allows, less the compulsory deductible, less the
voluntary deductible; rounded to the nearest rupee, never below zero. A repair estimate above 75% of IDV is a
constructive total loss (C7). Rates and thresholds come from the tables parsed from the wordings (tables.json); nothing
numeric is typed in here except the structure of the clauses.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .wording import wording_for

PLASTIC_LIKE = {"plastic", "rubber", "nylon"}


def completed_months(start: date, end: date) -> int:
    m = (end.year - start.year) * 12 + end.month - start.month
    if end.day < start.day:
        m -= 1
    return max(m, 0)


def metal_rate(bands: list, months: int) -> float:
    for limit, rate in bands:
        if limit is None or months <= limit:
            return rate
    return bands[-1][1]


def rupees(x: Decimal | float) -> int:
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass
class Line:
    part: str
    material: str
    part_cost: int
    rate: float
    depreciation: int
    labour: int


@dataclass
class Payable:
    amount: int
    ctl: bool
    version: str
    lines: list[Line] = field(default_factory=list)
    parts_after_dep: int = 0
    labour: int = 0
    consumables_claimed: int = 0
    consumables_paid: int = 0
    compulsory: int = 0
    voluntary: int = 0
    nil_dep: bool = False
    nil_dep_note: str = ""
    consumables_note: str = ""
    age_months: int = 0
    idv: int = 0
    estimate: int = 0
    sources: list[tuple[str, str]] = field(default_factory=list)  # (file, locator) of every clause or table used


def nil_dep_applies(addons: str, policy_start: date, registration: date, claim_rank: int | None) -> tuple[bool, str]:
    """Add-on N1 to N4: first two claims of the policy year (a rejected claim is not counted), car at most 5 years old."""
    if "ZD" not in (addons or "").split(","):
        return False, ""
    if completed_months(registration, policy_start) > 60:
        return False, "the car was more than 5 years old on the policy start date (clause N4)"
    if claim_rank is not None and claim_rank > 2:
        return False, f"this is claim number {claim_rank} in the policy year, and Nil Depreciation covers only the first two (clause N3)"
    return True, ""


def compute(items: list[dict], policy: dict, loss_date: date, tables: dict, claim_rank: int | None = None) -> Payable:
    start = date.fromisoformat(policy["start_date"])
    ver = wording_for(start) or "v5"
    w = tables["wordings"][ver]
    sched_a, sched_b = w["schedule_a"], w["schedule_b"]
    reg = date.fromisoformat(policy["registration_date"])
    months = completed_months(reg, loss_date)
    addons = policy.get("addons") or ""
    nil_dep, nd_note = nil_dep_applies(addons, start, reg, claim_rank)
    idv = int(policy["idv"])

    lines, parts_after, labour, cons_claimed, gross = [], Decimal(0), 0, 0, 0
    for it in items:
        cost, lab = int(it["part_cost"]), int(it["labour_cost"] or 0)
        gross += cost + lab
        mat = it["material"]
        if mat == "consumable" or it["category"] == "consumable":
            cons_claimed += cost
            labour += lab
            continue
        if mat in PLASTIC_LIKE:
            rate = sched_a["plastic"]
        elif mat in ("tyre", "battery"):
            rate = sched_a["tyre_battery"]
        elif mat == "fibreglass":
            rate = sched_a["fibreglass"]
        elif mat == "glass":
            rate = sched_a["glass"]
        else:
            rate = metal_rate(sched_a["metal"], months)
        if nil_dep and mat not in ("tyre", "battery"):  # N1; N2 keeps tyres, tubes and batteries depreciated
            rate = 0.0
        dep = Decimal(cost) * Decimal(str(rate))
        parts_after += Decimal(cost) - dep
        labour += lab
        lines.append(Line(it["part_name"], mat, cost, rate, rupees(dep), lab))

    cc = int(policy["engine_cc"])
    compulsory = sched_b["up_to_1500cc"] if cc <= 1500 else sched_b["above_1500cc"]
    voluntary = int(policy.get("voluntary_deductible") or 0)

    cons_paid, cons_note = 0, ""
    if cons_claimed and "CON" in addons.split(","):
        cap = w["consumables"].get("cap")
        cons_paid = min(cons_claimed, cap) if cap else cons_claimed
        if cap and cons_claimed > cap:
            cons_note = f"capped at {cap} per claim (clause C4A)"
    elif cons_claimed:
        cons_note = "not payable: the Consumables add-on is not in force (clause C4)"

    sources = [(w["file"], "clause C8"), (sched_a["source"]["file"], sched_a["source"]["locator"]),
               (sched_b["source"]["file"], sched_b["source"]["locator"])]
    ctl = gross + 0 > idv * w["ctl_threshold_pct"] / 100
    p = Payable(0, ctl, ver, lines, rupees(parts_after), labour, cons_claimed, cons_paid, compulsory, voluntary, nil_dep,
                nd_note, cons_note, months, idv, gross, sources)
    if ctl:
        p.amount = max(rupees(idv - compulsory - voluntary), 0)
        p.sources.append((w["file"], "clause C7"))
        return p
    p.amount = max(rupees(parts_after + labour + cons_paid - compulsory - voluntary), 0)
    return p
