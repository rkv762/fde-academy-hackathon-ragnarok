"""Garage cashless status on a date (T044), from the register and the dated bulletins built in ingestion."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from ..ingest.tables import garage_status_on


def load_tables(index_dir: str | Path) -> dict:
    return json.loads((Path(index_dir) / "tables.json").read_text(encoding="utf-8"))


def status_on(tables: dict, garage_id: str, on: date) -> dict:
    """{garage_id, name, cashless (True/False/None), basis, since, source}; unknown garage gives cashless None."""
    return garage_status_on(tables["garages"], garage_id, on)
