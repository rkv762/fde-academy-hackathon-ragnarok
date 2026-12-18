"""T089: the kit PRIMER worked example: Rs 23,500 under wording v3 and Rs 23,600 under v4."""
import json
from datetime import date
from pathlib import Path

import pytest

from lanesure.calc.payout import compute

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def tables(built_index):
    return json.loads((ROOT / ".index" / "tables.json").read_text(encoding="utf-8"))


ITEMS = [
    {"part_name": "Door", "material": "metal", "category": "body", "part_cost": 18000, "labour_cost": 2500},
    {"part_name": "Bumper", "material": "plastic", "category": "body", "part_cost": 6000, "labour_cost": 1500},
    {"part_name": "Windshield", "material": "glass", "category": "glass", "part_cost": 5000, "labour_cost": 1500},
]


def policy(start):
    return {"policy_no": "P", "start_date": start, "end_date": "2027-08-09", "registration_date": "2023-03-15", "idv": 600000,
            "engine_cc": 1197, "voluntary_deductible": 2500, "addons": ""}


def test_primer_v3_gives_23500(tables):
    p = compute(ITEMS, policy("2026-08-10"), date(2026, 11, 2), tables, 1)
    assert p.version == "v3" and p.age_months == 43
    assert p.parts_after_dep == 21500 and p.labour == 5500 and p.compulsory == 1000
    assert p.amount == 23500


def test_primer_v4_gives_23600(tables):
    p = compute(ITEMS, policy("2026-10-15"), date(2026, 11, 2), tables, 1)
    assert p.version == "v4" and p.compulsory == 1500
    assert p.amount == 23600
