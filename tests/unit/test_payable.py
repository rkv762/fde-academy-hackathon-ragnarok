"""T098 (calculator part): payable amounts for the kit's own calculation claims, computed from the wording tables."""
import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from lanesure.calc.payable import completed_months, compute, metal_rate

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = {"CL-26-0004802": 35970, "CL-26-0001231": 12800, "CL-26-0002389": 274000, "CL-26-0004501": 31210,
            "CL-26-0002263": 31590, "CL-26-0001847": 19940, "CL-26-0003895": 109200}


@pytest.fixture(scope="module")
def world(built_index):
    t = json.loads((ROOT / ".index" / "tables.json").read_text(encoding="utf-8"))
    db = sqlite3.connect(ROOT / "data" / "database" / "lanesure_claims.db")
    db.row_factory = sqlite3.Row
    return t, db


@pytest.mark.parametrize("claim_no,expected", EXPECTED.items())
def test_kit_claims(world, claim_no, expected):
    t, db = world
    c = dict(db.execute("select * from claims where claim_no=?", (claim_no,)).fetchone())
    p = dict(db.execute("select * from policies where policy_no=?", (c["policy_no"],)).fetchone())
    items = [dict(r) for r in db.execute("select * from claim_items where claim_no=? order by item_id", (claim_no,))]
    live = [r["claim_no"] for r in db.execute(
        "select claim_no from claims where policy_no=? and status!='rejected' and intimation_date between ? and ? "
        "order by intimation_date, claim_no", (c["policy_no"], p["start_date"], p["end_date"]))]
    rank = live.index(claim_no) + 1 if claim_no in live else None
    assert compute(items, p, date.fromisoformat(c["loss_date"]), t, rank).amount == expected


def test_completed_months():
    assert completed_months(date(2024, 11, 26), date(2026, 12, 17)) == 24
    assert completed_months(date(2024, 11, 26), date(2026, 11, 26)) == 24
    assert completed_months(date(2024, 11, 26), date(2026, 11, 25)) == 23


def test_metal_bands():
    bands = [[6, 0.0], [12, 0.05], [24, 0.1], [36, 0.15], [48, 0.25], [60, 0.35], [120, 0.4], [None, 0.5]]
    assert [metal_rate(bands, m) for m in (0, 6, 7, 24, 25, 121)] == [0.0, 0.0, 0.05, 0.1, 0.15, 0.5]
