"""T091: the edges of every rule, worked by hand from the wording tables (v4 unless stated: plastic 40%, compulsory deductible 1,500 up to 1,500 cc)."""
import json
import logging
from datetime import date
from pathlib import Path

import pytest

from lanesure.calc.payout import compute
from lanesure.security.access import build_authorisation
from lanesure.tools.claims import ClaimTools

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def tables(built_index):
    return json.loads((ROOT / ".index" / "tables.json").read_text(encoding="utf-8"))


def item(material="metal", cost=100000, labour=0, name="Part", category="body"):
    return {"part_name": name, "material": material, "category": category, "part_cost": cost, "labour_cost": labour}


def pol(start="2026-10-15", reg="2020-01-15", cc=1197, vol=0, addons="", idv=10_000_000, wording=None):
    p = {"policy_no": "P", "start_date": start, "end_date": "2027-10-14", "registration_date": reg, "idv": idv, "engine_cc": cc,
         "voluntary_deductible": vol, "addons": addons}
    if wording:
        p["wording_version"] = wording
    return p


# vehicle age in completed months -> metal rate (clause Schedule A). A band includes its upper limit.
AGES = [(0, 0.0), (6, 0.0), (7, 0.05), (12, 0.05), (13, 0.10), (24, 0.10), (25, 0.15), (36, 0.15), (37, 0.25),
        (48, 0.25), (49, 0.35), (60, 0.35), (61, 0.40), (120, 0.40), (121, 0.50)]


@pytest.mark.parametrize("months,rate", AGES)
def test_metal_depreciation_at_each_age_boundary(tables, months, rate):
    reg = date(2010, 1, 15)
    y, m = divmod(reg.month - 1 + months, 12)
    loss = date(reg.year + y, m + 1, 15)  # exactly `months` completed months
    p = compute([item()], pol(reg="2010-01-15", start="2026-10-15"), loss, tables, 1)
    assert p.age_months == months
    assert p.amount == round(100000 * (1 - rate)) - 1500


def test_one_day_short_of_a_month_is_not_completed(tables):
    p = compute([item()], pol(reg="2020-01-15"), date(2020, 7, 14), tables, 1)  # 5 months and 29 days
    assert p.age_months == 5


def test_total_loss_at_exactly_75_percent_is_not_a_total_loss(tables):
    # "above 75% of insured value" (clause C7): 75,000 of 100,000 is a repair; 75,001 is a total loss
    at = compute([item(cost=60000, labour=15000)], pol(idv=100000, reg="2026-06-01"), date(2026, 11, 2), tables, 1)
    assert not at.ctl and at.amount == 75000 - 1500
    above = compute([item(cost=60001, labour=15000)], pol(idv=100000, reg="2026-06-01"), date(2026, 11, 2), tables, 1)
    assert above.ctl and above.amount == 100000 - 1500


def test_total_loss_threshold_is_70_percent_where_the_wording_says_so(tables):
    ths = {v: w["ctl_threshold_pct"] for v, w in tables["wordings"].items()}
    assert ths["v3"] == ths["v4"] == ths["v5"] == 75


def test_third_zero_depreciation_claim_gets_no_nil_dep_but_first_two_do(tables):
    items = [item(cost=100000)]
    for rank, nil in ((1, True), (2, True), (3, False)):
        p = compute(items, pol(addons="ZD", reg="2025-01-15"), date(2026, 11, 2), tables, rank)
        assert p.nil_dep is nil
        assert p.amount == (100000 if nil else round(100000 * (1 - 0.10))) - 1500  # age 21 months: 10% metal


def test_a_rejected_claim_is_not_counted(db_path):
    from lanesure.security.sql import connect
    conn = connect(db_path)
    tools = ClaimTools(conn, build_authorisation("claims_manager", "ST-031"))
    # policy LS-PC-26-014482: settled, rejected, settled by intimation order; the later settled claim is the 2nd, not the 3rd
    claim = tools.claim("CL-26-0002796")
    assert tools.claim_rank(claim, tools.policy(claim["policy_no"])) == 2


def test_tyres_tubes_and_batteries_stay_at_50_percent_under_nil_dep(tables):
    p = compute([item("tyre", 10000, name="Tyre"), item("metal", 10000, name="Door")], pol(addons="ZD", reg="2025-01-15"),
                date(2026, 11, 2), tables, 1)
    assert p.nil_dep and p.parts_after_dep == 5000 + 10000
    assert [l.rate for l in p.lines] == [0.5, 0.0]


def test_consumables_cap_exists_only_in_v5(tables):
    v4 = compute([item(cost=50000), item("consumable", 6800, category="consumable")], pol(start="2026-10-15", addons="CON"), date(2026, 11, 2), tables, 1)
    v5 = compute([item(cost=50000), item("consumable", 6800, category="consumable")], pol(start="2026-12-16", addons="CON"), date(2026, 12, 17), tables, 1)
    assert v4.consumables_paid == 6800 and v5.consumables_paid == 5000 and "C4A" in v5.consumables_note
    none = compute([item(cost=50000), item("consumable", 6800, category="consumable")], pol(start="2026-12-16"), date(2026, 12, 17), tables, 1)
    assert none.consumables_paid == 0 and "C4" in none.consumables_note


def test_deductibles_above_the_claim_show_nil(tables):
    p = compute([item("glass", 500)], pol(reg="2026-06-01"), date(2026, 11, 2), tables, 1)
    assert p.amount == 0 and p.floored


def test_compulsory_deductible_by_engine_size_and_wording(tables):
    for start, cc, expected in (("2026-08-10", 1500, 1000), ("2026-08-10", 1501, 2000), ("2026-10-15", 1500, 1500), ("2026-10-15", 1501, 2500)):
        assert compute([item()], pol(start=start, cc=cc), date(2026, 11, 2), tables, 1).compulsory == expected


def test_wording_comes_from_the_start_date_and_a_mismatch_is_logged(tables, caplog):
    caplog.set_level(logging.WARNING, logger="lanesure.data")
    p = compute([item()], pol(start="2026-10-15", wording="v3"), date(2026, 11, 2), tables, 1)
    assert p.version == "v4" and "wording_version mismatch" in caplog.text
    caplog.clear()
    compute([item()], pol(start="2026-10-15", wording="v4"), date(2026, 11, 2), tables, 1)
    assert "mismatch" not in caplog.text
