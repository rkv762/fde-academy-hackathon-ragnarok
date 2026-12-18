"""Loader for the structured tables parsed from the data room (depreciation bands, deductibles, labour with tier multipliers,
towing and photo limits, approval limits, endorsement amounts). Every entry carries its source file and locator."""
from __future__ import annotations

import json
from pathlib import Path


def load(index_dir: str | Path) -> dict:
    return json.loads((Path(index_dir) / "tables.json").read_text(encoding="utf-8"))


def wording_tables(tables: dict, version: str) -> dict:
    return tables["wordings"][version]
