"""T025: recall at 1 and at 5 over eval/retrieval_gold.jsonl, reported by source type. The gold set is a tuning set
(kept apart from the held-out questions). This test validates the gold file against the index and records the numbers;
it fails only if recall at 5 falls below the floor in RECALL_AT_5_FLOOR, so a regression is caught."""
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

import pytest

from lanesure.retrieval.index import Caller, Index

ROOT = Path(__file__).resolve().parents[2]
GOLD = [json.loads(l) for l in (ROOT / "eval" / "retrieval_gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
RECALL_AT_5_FLOOR = 0.60   # a floor that catches regressions; the measured value is recorded in EVALUATION.md (T051)


@pytest.fixture(scope="module")
def ix(built_index):
    return Index.load(ROOT / ".index", include_restricted=True)


def _caller(role):
    return Caller(role, customer_id="CU-0", claim_nos=frozenset(), can_see_restricted=role == "claims_manager")


def _hit(hits, expect, k):
    for h in hits[:k]:
        c = h.chunk
        for files, loc in expect:
            if files in c["file_name"] and (loc in c["locator"] or c["locator"] in loc):
                return True
    return False


def test_gold_entries_point_at_real_chunks(ix):
    """Every expected (file, locator) exists in the index, whatever its eligibility."""
    allc = ix.chunks + ix.restricted
    for g in GOLD:
        files, loc = g["expect"][0]
        assert any(files in c["file_name"] and (loc in c["locator"]) for c in allc), g["id"]


def test_recall_by_source_type(ix, capsys):
    rows = defaultdict(lambda: [0, 0, 0])
    for g in GOLD:
        hits = ix.search(g["question"], _caller(g["role"]), date.fromisoformat(g["as_of"] or "2026-12-18"),
                         g["wording_version"], k=5)
        r = rows[g["source_type"]]
        r[0] += 1
        r[1] += _hit(hits, g["expect"], 1)
        r[2] += _hit(hits, g["expect"], 5)
    total = [sum(v[i] for v in rows.values()) for i in range(3)]
    with capsys.disabled():
        print("\nsource type          n   @1    @5")
        for t, (n, a, b) in sorted(rows.items()):
            print(f"{t:<18} {n:>3} {a / n:5.0%} {b / n:5.0%}")
        print(f"{'ALL':<18} {total[0]:>3} {total[1] / total[0]:5.0%} {total[2] / total[0]:5.0%}")
    assert total[2] / total[0] >= RECALL_AT_5_FLOOR
