"""Structured tables and events built from the chunks and spreadsheets (T038). Every value is parsed from the
documents and keeps the file and locator it came from, so an answer can cite it and nothing is typed in by hand.

Outputs (written to .index/tables.json by run.py):
  wordings        per version: intimation limit, Schedule A, Schedule B, consumables rule, sources
  addendum        the revised Schedule A (applies to policies starting on or after its date)
  labour          base rates, tier multipliers, computed tier rates (visible 2026 sheet only)
  metro_cities    from manual definition 1.14
  towing          base limits (manual 7.3) and endorsements that change them, with status and date
  approval        SOP section 5 limits and the circulars or memos that change them, with scope
  photo_limits    SOP section 4 limit and the circulars that change it
  garages         register as of 1 November 2026 and dated events from the weekly bulletins
"""
from __future__ import annotations

import re
from datetime import date

from .metadata import all_dates, iso, parse_date
from .records import Chunk
from .xlsx import XlsxResult

_MONEY = re.compile(r"₹\s*([\d,]+)")


def money(text: str) -> list[int]:
    return [int(m.replace(",", "")) for m in _MONEY.findall(text)]


def _src(c: Chunk) -> dict:
    return {"file": c.file_name, "locator": c.locator}


def _by(chunks: list[Chunk], file_part: str, locator: str) -> Chunk | None:
    for c in chunks:
        if file_part in c.file_name and c.locator == locator:
            return c
    return None


# ---- wording schedules -------------------------------------------------------------------------------------
def parse_depreciation(text: str) -> dict:
    """Schedule A (wording or addendum). Returns group rates and metal bands as [max_completed_months or None, rate]."""
    out = {"plastic": None, "tyre_battery": None, "fibreglass": None, "glass": None, "metal": []}
    for raw in text.splitlines():
        line = raw.strip()
        m = re.search(r"(\d+)%|\bNil\b", line)
        if not m:
            continue
        rate = 0.0 if m.group(0) == "Nil" else int(m.group(1)) / 100
        low = line.lower()
        if low.startswith("rubber"):
            out["plastic"] = rate
        elif low.startswith("tyres"):
            out["tyre_battery"] = rate
        elif low.startswith("fibreglass"):
            out["fibreglass"] = rate
        elif low.startswith("parts made of glass"):
            out["glass"] = rate
        elif "month" in low or "year" in low:
            ub = re.findall(r"(?:not exceeding|\bto)\s+(\d+)\s+(month|year)s?", low)
            if ub:
                n, unit = ub[-1]
                months = int(n) * (12 if unit == "year" else 1)
            elif "not exceeding" in low or "up to" in low:
                n, unit = re.search(r"(\d+)\s+(month|year)", low).groups()
                months = int(n) * (12 if unit == "year" else 1)
            else:
                months = None  # "above 10 years" / "Exceeding 10 years"
            out["metal"].append([months, rate])
    return out


def wording_tables(chunks: list[Chunk], version_files: dict[str, str]) -> dict:
    res = {}
    for ver, fname in version_files.items():
        sa = _by(chunks, fname, "Schedule A")
        sb = _by(chunks, fname, "Schedule B")
        f1 = _by(chunks, fname, "clause F1")
        c4a = _by(chunks, fname, "clause C4A")
        c7 = _by(chunks, fname, "clause C7")
        if not (sa and sb and f1):
            continue
        lim = re.search(r"within (\d+) (hours|days)", f1.text)
        small = re.search(r"Up to and including [\d,]+ cc\s+₹([\d,]+)", sb.text)
        big = re.search(r"Above [\d,]+ cc\s+₹([\d,]+)", sb.text)
        cap = None
        if c4a:
            capm = re.search(r"up to ₹([\d,]+) per claim", c4a.text)
            cap = int(capm.group(1).replace(",", "")) if capm else None
        ctl = re.search(r"exceeds (\d+)% of the IDV", c7.text) if c7 else None
        res[ver] = {
            "file": sa.file_name,
            "intimation": {"value": int(lim.group(1)), "unit": lim.group(2), "source": _src(f1)} if lim else None,
            "schedule_a": {**parse_depreciation(sa.text), "source": _src(sa)},
            "schedule_b": {"up_to_1500cc": int(small.group(1).replace(",", "")),
                           "above_1500cc": int(big.group(1).replace(",", "")), "source": _src(sb)},
            "consumables": {"clause_present": c4a is not None, "cap": cap,
                            "source": _src(c4a) if c4a else None},
            "ctl_threshold_pct": int(ctl.group(1)) if ctl else None,
        }
    return res


# ---- labour card -------------------------------------------------------------------------------------------
def rowmap(row) -> dict:
    return {re.match(r"[A-Z]+", c.coord).group(0): c.value for c in row}


def labour_tables(xr: XlsxResult, file_name: str) -> dict:
    mult = {}
    for sh in xr.sheets:
        if sh.name == "Multipliers":
            for row in sh.rows[1:]:
                m = rowmap(row)
                mult[str(m["A"])] = float(m["B"])
    rates = {}
    for sh in xr.sheets:
        if sh.name == "Rates_2026":
            for row in sh.rows[1:]:
                m = rowmap(row)
                op, base = str(m.get("A")), m.get("C")
                if not isinstance(base, (int, float)):
                    continue  # a note row, not a rate
                rates[op] = {"unit": m.get("B"), "base": base,
                             "tier": {t.split()[-1]: int(round(float(base) * m + 1e-9)) for t, m in mult.items()}}
    return {"file": file_name, "year": 2026, "multipliers": {k.split()[-1]: v for k, v in mult.items()},
            "rates": rates, "ignored_sheets": [s.name for s in xr.sheets if s.name not in ("Rates_2026", "Multipliers")]}


# ---- manual: metro cities, towing, endorsements ----------------------------------------------------------------
def metro_cities(chunks: list[Chunk]) -> dict:
    c = _by(chunks, "Motor_Claims_Manual", "section 1.14")
    if not c:
        return {}
    body = c.text.split("following cities", 1)[-1]
    names = re.split(r",| and ", body.split(":", 1)[1].split(".")[0].replace("\n", " "))
    return {"cities": [n.strip() for n in names if n.strip()], "source": _src(c)}


def towing(chunks: list[Chunk]) -> dict:
    base = _by(chunks, "Motor_Claims_Manual", "section 7.3")
    out = {"base": None, "endorsements": []}
    if base:
        m1 = re.search(r"₹([\d,]+) per claim when the loss happens within a Metro City", base.text)
        m2 = re.search(r"₹([\d,]+) per claim when it happens anywhere else", base.text)
        out["base"] = {"metro": int(m1.group(1).replace(",", "")), "other": int(m2.group(1).replace(",", "")),
                       "source": _src(base)}
    for c in chunks:
        if "Motor_Claims_Manual" in c.file_name and c.locator.startswith("Annexure C, endorsement") \
                and "section 7.3" in c.refs:
            amt = money(c.text)
            scope = "other" if re.search(r"outside a Metro City", c.text) else "metro" if "within a Metro City" in c.text else None
            out["endorsements"].append({"id": c.locator.split()[-1], "scope": scope, "limit": amt[0] if amt else None,
                                        "effective_from": c.effective_from, "status": c.status, "source": _src(c)})
    return out


# ---- approval authority and photo limits ----------------------------------------------------------------------
def approval_and_photo(chunks: list[Chunk]) -> tuple[dict, dict]:
    sop = next((c for c in chunks if "Claims_Desk_SOP.docx" in c.file_name and c.locator == "section 5"), None)
    sop4 = next((c for c in chunks if "Claims_Desk_SOP.docx" in c.file_name and c.locator == "section 4"), None)
    approval = {"base": None, "overrides": []}
    photo = {"base": None, "overrides": []}
    if sop:
        ex = re.search(r"Claims Executive approves a payable amount up to ₹([\d,]+)", sop.text)
        mg = re.search(r"Claims Manager approves up to ₹([\d,]+)", sop.text)
        approval["base"] = {"executive": int(ex.group(1).replace(",", "")), "manager": int(mg.group(1).replace(",", "")),
                            "head_of_claims": "above the manager limit and every constructive total loss",
                            "source": _src(sop)}
    if sop4:
        m = re.search(r"exceeds ₹([\d,]+)", sop4.text)
        photo["base"] = {"up_to": int(m.group(1).replace(",", "")), "source": _src(sop4)}
    for c in chunks:
        if c.doc_type not in ("circular", "memo"):
            continue
        t = norm_ws(c.text)
        ex = re.search(r"Claims Executive (?:approves|may approve) a payable amount up to ₹([\d,]+)", t)
        if ex:
            mg = re.search(r"up to ₹([\d,]+) is approved by a Claims Manager", t)
            approval["overrides"].append({
                "executive": int(ex.group(1).replace(",", "")),
                "manager": int(mg.group(1).replace(",", "")) if mg else None,
                "region": c.region or ("West-3" if "West-3" in c.context else None),
                "circular": c.version, "doc_status": c.status, "effective_from": c.effective_from,
                "effective_to": c.effective_to, "source": _src(c), "scope_text": c.text[:400]})
        ph = re.search(r"assessed on photographs when the garage estimate is up to ₹([\d,]+)", t)
        if ph:
            photo["overrides"].append({"up_to": int(ph.group(1).replace(",", "")), "applies_to": "collision",
                                       "circular": c.version, "doc_status": c.status,
                                       "effective_from": c.effective_from, "effective_to": c.effective_to,
                                       "source": _src(c)})
        ph2 = re.search(r"assessed payable amount is up to ₹([\d,]+), the claim may be settled on photographs", t)
        if ph2:
            photo["overrides"].append({"up_to": int(ph2.group(1).replace(",", "")), "applies_to": "flood, Region West-3",
                                       "basis": "assessed payable amount", "circular": c.version,
                                       "doc_status": c.status, "effective_from": c.effective_from,
                                       "effective_to": c.effective_to, "source": _src(c)})
    return approval, photo


# ---- garage register and events ------------------------------------------------------------------------------
_EVENT = re.compile(r"From (\d{1,2} \w+ \d{4}), garage (G-\d+) (.*?) (is suspended from|is back in|has joined)", re.I)
_CORRECTION = re.compile(r"garage (G-\d+) .*? returned to the cashless network from (\d{1,2} \w+ \d{4}), not (\d{1,2} \w+ \d{4})")


def garage_tables(register: XlsxResult, register_file: str, bulletin_chunks: list[Chunk]) -> dict:
    garages = {}
    for sh in register.sheets:
        for row in sh.rows[2:]:
            m = rowmap(row)
            if str(m.get("A", "")).startswith("G-"):
                garages[m["A"]] = {"name": m.get("B"), "city": m.get("C"),
                                   "cashless_at_register": str(m.get("D")).lower() == "yes",
                                   "network_since": str(m.get("E")), "row": row[0].coord}
    events = []
    for c in sorted(bulletin_chunks, key=lambda c: (c.effective_from or "", c.chunk_id)):
        for m in _EVENT.finditer(norm_ws(c.text)):
            d = parse_date(m.group(1))
            kind = m.group(4).lower()
            status = "cashless" if kind in ("is back in", "has joined") else "suspended"
            events.append({"garage_id": m.group(2), "date": iso(d), "status": status,
                           "bulletin": c.file_name, "locator": c.locator, "corrected": False})
        corr = _CORRECTION.search(norm_ws(c.text))
        if corr:
            new, old = iso(parse_date(corr.group(2))), iso(parse_date(corr.group(3)))
            for ev in events:
                if ev["garage_id"] == corr.group(1) and ev["status"] == "cashless" and ev["date"] == old:
                    ev["date"], ev["corrected"] = new, True
                    ev["correction"] = {"bulletin": c.file_name, "locator": c.locator}
    events.sort(key=lambda e: (e["garage_id"], e["date"]))
    return {"register_file": register_file, "register_as_of": "2026-11-01", "garages": garages, "events": events}


def norm_ws(t: str) -> str:
    return re.sub(r"\s+", " ", t)


def garage_status_on(tables: dict, garage_id: str, on: date) -> dict:
    """Cashless status of a garage on a date: the latest dated event on or before it, else the register."""
    g = tables["garages"].get(garage_id)
    evs = [e for e in tables["events"] if e["garage_id"] == garage_id and e["date"] <= on.isoformat()]
    if evs:
        e = evs[-1]
        return {"garage_id": garage_id, "name": g["name"] if g else None, "cashless": e["status"] == "cashless",
                "since": e["date"], "basis": "bulletin", "source": e}
    if g is None:
        return {"garage_id": garage_id, "name": None, "cashless": None, "basis": "unknown"}
    return {"garage_id": garage_id, "name": g["name"], "cashless": g["cashless_at_register"],
            "basis": "register as of 2026-11-01", "source": {"file": tables["register_file"], "row": g["row"]}}
