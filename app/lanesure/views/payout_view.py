"""The payout breakdown a screen shows. It is built from the SAME `calc.payout.Payable` that produces the assistant's answer, so the amount
and every line are identical by construction; nothing is computed in the browser."""
from __future__ import annotations

from ..writer import src


def build(pay) -> dict:
    """{amount, version, ctl, lines[], notes[]}. Each line: label key, amount (rupees), sign (+1, -1, 0), clause text and source label."""
    lines: list[dict] = []
    wording = pay.sources[0][0] if pay.sources else ""
    sched_a = next(((f, loc) for f, loc in pay.sources if loc == "Schedule A"), None)
    sched_b = next(((f, loc) for f, loc in pay.sources if loc == "Schedule B"), None)
    c8 = next(((f, loc) for f, loc in pay.sources if loc == "clause C8"), (wording, "clause C8"))
    if pay.ctl:
        c7 = next(((f, loc) for f, loc in pay.sources if loc == "clause C7"), (wording, "clause C7"))
        lines += [{"key": "idv", "amount": pay.idv, "sign": 1, "clause": c7[1], "source": src(*c7)},
                  {"key": "compulsory_deductible", "amount": pay.compulsory, "sign": -1, "clause": "Schedule B",
                   "source": src(*sched_b) if sched_b else None},
                  {"key": "voluntary_deductible", "amount": pay.voluntary, "sign": -1, "clause": "Policy schedule", "source": None}]
    else:
        for ln in pay.lines:
            if ln.depreciation:
                lines.append({"key": "depreciation", "part": ln.part, "material": ln.material, "rate_pct": round(ln.rate * 100),
                              "base": ln.part_cost, "amount": ln.depreciation, "sign": -1, "clause": "Schedule A",
                              "source": src(*sched_a) if sched_a else None})
        lines += [{"key": "parts_after_depreciation", "amount": pay.parts_after_dep, "sign": 1, "clause": "Schedule A",
                   "source": src(*sched_a) if sched_a else None},
                  {"key": "labour", "amount": pay.labour, "sign": 1, "clause": "clause C8", "source": src(*c8)}]
        if pay.consumables_claimed:
            lines.append({"key": "consumables", "amount": pay.consumables_paid, "claimed": pay.consumables_claimed, "sign": 1,
                          "clause": "clause C4", "source": None, "note": pay.consumables_note})
        lines += [{"key": "compulsory_deductible", "amount": pay.compulsory, "sign": -1, "clause": "Schedule B",
                   "source": src(*sched_b) if sched_b else None},
                  {"key": "voluntary_deductible", "amount": pay.voluntary, "sign": -1, "clause": "Policy schedule", "source": None}]
    notes = [n for n in (pay.nil_dep_note, pay.consumables_note) if n]
    return {"amount": pay.amount, "version": pay.version, "ctl": pay.ctl, "estimate": pay.estimate, "idv": pay.idv,
            "age_months": pay.age_months, "nil_dep": pay.nil_dep, "floored": pay.floored, "lines": lines, "notes": notes,
            "order_source": src(*c8)}
