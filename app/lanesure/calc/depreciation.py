"""Depreciation on replaced parts, by material and completed vehicle months (clause C8, Schedule A). Rates come from the
tables parsed from the wording; the structure of the clauses is the only thing written here."""
from __future__ import annotations

from datetime import date

PLASTIC_LIKE = {"plastic", "rubber", "nylon"}


def completed_months(start: date, end: date) -> int:
    m = (end.year - start.year) * 12 + end.month - start.month
    if end.day < start.day:
        m -= 1
    return max(m, 0)


def metal_band(bands: list, months: int) -> tuple[int | None, float]:
    """The (upper limit in months, rate) band a completed age falls in. A band includes its upper limit."""
    for limit, rate in bands:
        if limit is None or months <= limit:
            return limit, rate
    return bands[-1][0], bands[-1][1]


def metal_rate(bands: list, months: int) -> float:
    return metal_band(bands, months)[1]


def part_rate(material: str, sched_a: dict, months: int) -> float:
    if material in PLASTIC_LIKE:
        return sched_a["plastic"]
    if material in ("tyre", "battery"):
        return sched_a["tyre_battery"]
    if material == "fibreglass":
        return sched_a["fibreglass"]
    if material == "glass":
        return sched_a["glass"]
    return metal_rate(sched_a["metal"], months)
