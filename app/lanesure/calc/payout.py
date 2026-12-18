"""Payable amount for an own-damage claim, in code (constitution Principle II; clause C8 order).

parts less depreciation, plus labour, plus consumables where clause C4 allows them, less the compulsory deductible, less
the voluntary deductible; rounded to the nearest rupee, never below zero. A repair estimate above 75% of IDV is a
constructive total loss (C7). Rates and thresholds come from the tables parsed from the wordings (tables.json); nothing
numeric is typed in here except the structure of the clauses.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from ..audit import events as audit
from .addons import consumables_paid, nil_dep_applies
from .depreciation import completed_months, metal_band, part_rate
from .wording import wording_for

log = logging.getLogger("lanesure.data")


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
    metal_limit: int | None = None  # upper limit (months) of the metal age band used, when a metal part was depreciated
    engine_cc: int = 0
    floored: bool = False  # the sum was below zero and is shown as nil (clause C8)

    @property
    def depreciation(self) -> int:
        return sum(l.depreciation for l in self.lines)

    def allowed_amounts(self) -> set[int]:
        """Every rupee figure an answer about this payable may state (T099)."""
        s = {self.amount, self.idv, self.estimate, self.parts_after_dep, self.labour, self.consumables_claimed, self.consumables_paid,
             self.compulsory, self.voluntary, self.depreciation, max(self.estimate - self.amount, 0), 0}
        for l in self.lines:
            s |= {l.part_cost, l.depreciation, l.labour, l.part_cost - l.depreciation}
        for m in (self.consumables_note,):
            s |= {int(t) for t in m.replace(",", "").split() if t.isdigit()}
        return s


def check_wording_version(policy: dict, derived: str | None) -> None:
    """data-model.md 1.1: the wording is decided by the start date; warn when the policy record names another one."""
    recorded = (policy.get("wording_version") or "").strip().lower()
    if recorded and derived and recorded != derived:
        log.warning("wording_version mismatch: policy %s records %s but its start date gives %s", policy.get("policy_no"), recorded, derived)


def compute(items: list[dict], policy: dict, loss_date: date, tables: dict, claim_rank: int | None = None) -> Payable:
    start = date.fromisoformat(policy["start_date"])
    ver = wording_for(start) or "v5"
    check_wording_version(policy, wording_for(start))
    w = tables["wordings"][ver]
    sched_a, sched_b = w["schedule_a"], w["schedule_b"]
    reg = date.fromisoformat(policy["registration_date"])
    months = completed_months(reg, loss_date)
    addons = policy.get("addons") or ""
    nil_dep, nd_note = nil_dep_applies(addons, start, reg, claim_rank)
    idv = int(policy["idv"])

    lines, parts_after, labour, cons_claimed, gross, metal_limit = [], Decimal(0), 0, 0, 0, None
    for it in items:
        cost, lab = int(it["part_cost"]), int(it["labour_cost"] or 0)
        gross += cost + lab
        mat = it["material"]
        if mat == "consumable" or it["category"] == "consumable":
            cons_claimed += cost
            labour += lab
            continue
        rate = part_rate(mat, sched_a, months)
        if nil_dep and mat not in ("tyre", "battery"):  # N1; N2 keeps tyres, tubes and batteries depreciated
            rate = 0.0
        elif mat not in ("plastic", "rubber", "nylon", "tyre", "battery", "fibreglass", "glass"):
            metal_limit = metal_band(sched_a["metal"], months)[0]
        dep = Decimal(cost) * Decimal(str(rate))
        parts_after += Decimal(cost) - dep
        labour += lab
        lines.append(Line(it["part_name"], mat, cost, rate, rupees(dep), lab))

    cc = int(policy["engine_cc"])
    compulsory = sched_b["up_to_1500cc"] if cc <= 1500 else sched_b["above_1500cc"]
    voluntary = int(policy.get("voluntary_deductible") or 0)
    cons_paid, cons_note = consumables_paid(cons_claimed, addons, w["consumables"].get("cap"))

    sources = [(w["file"], "clause C8"), (sched_a["source"]["file"], sched_a["source"]["locator"]),
               (sched_b["source"]["file"], sched_b["source"]["locator"])]
    ctl = gross > idv * w["ctl_threshold_pct"] / 100  # exactly at the threshold is not a total loss ("above 75%")
    p = Payable(0, ctl, ver, lines, rupees(parts_after), labour, cons_claimed, cons_paid, compulsory, voluntary, nil_dep,
                nd_note, cons_note, months, idv, gross, sources, metal_limit, cc)
    if ctl:
        raw = rupees(idv - compulsory - voluntary)
        p.amount, p.floored = max(raw, 0), raw < 0
        p.sources.append((w["file"], "clause C7"))
    else:
        raw = rupees(parts_after + labour + cons_paid - compulsory - voluntary)
        p.amount, p.floored = max(raw, 0), raw < 0
    audit.note("calc.run", calc_id="payable_amount", wording_version=ver, value=p.amount, source_ids=[f"{f}, {loc}" for f, loc in p.sources])
    return p
