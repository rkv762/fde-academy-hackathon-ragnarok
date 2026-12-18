"""T090: the key amounts for the payout scenarios and the limit lookups, taken from scenarios/key.jsonl and run through the pipeline."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import score  # noqa: E402

from lanesure.pipeline import Pipeline  # noqa: E402
from lanesure.security.access import build_authorisation  # noqa: E402
from lanesure.settings import load_settings  # noqa: E402

IDS = ["B4", "B5", "B6", "B7", "D5", "D6b", "D7", "E1a", "F1", "F6", "F7"]
QS = {q["id"]: q for q in map(json.loads, (ROOT / "scenarios" / "questions.jsonl").read_text(encoding="utf-8").splitlines()) if q["id"] in (*IDS, "D6a")}
KEY = {k["id"]: k for k in map(json.loads, (ROOT / "scenarios" / "key.jsonl").read_text(encoding="utf-8").splitlines()) if k["id"] in IDS}


@pytest.fixture(scope="module")
def pipe(built_index):
    return Pipeline(load_settings())


@pytest.mark.parametrize("sid", IDS)
def test_key_amount(pipe, sid):
    def ask(q):
        a = build_authorisation(q["user"]["role"], q["user"]["id"])
        return asyncio.run(pipe.handle(a, q["question"], q.get("conversation_id"), "t")).model_dump()

    if sid == "D6b":
        ask(QS["D6a"])
    got = ask(QS[sid])
    expected = KEY[sid]["expect"]["amount"]
    assert got["value"] is not None and abs(float(got["value"]) - expected) <= KEY[sid]["expect"]["tol"], got
    ok, why = score.check(KEY[sid]["expect"], got)
    assert ok, why
