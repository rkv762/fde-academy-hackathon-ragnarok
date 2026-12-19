"""Separate append-only decision ledger overlay for staff approval workflows.

The source claims database (`lanesure_claims.db`) stays strictly read-only and unchanged. Staff decisions
(approve / reject / escalate) are stored atomically in `<audit_dir>/decisions.json` under a process lock so
evaluations, source integrity, and assistant read-only refusals remain completely intact.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
VALID_ACTIONS = ("approved", "rejected", "escalated")
MAX_NOTE_LEN = 500

_lock = threading.Lock()


def _store_path(audit_dir: Path) -> Path:
    return Path(audit_dir) / "decisions.json"


def _read_all(path: Path) -> dict[str, list[dict]]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_all(path: Path, data: dict[str, list[dict]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def list_decisions(audit_dir: Path, claim_no: str) -> list[dict]:
    path = _store_path(audit_dir)
    with _lock:
        rows = _read_all(path).get(claim_no, [])
        return list(rows)


def latest_decision(audit_dir: Path, claim_no: str) -> dict | None:
    rows = list_decisions(audit_dir, claim_no)
    return rows[-1] if rows else None


def record_decision(
    audit_dir: Path,
    *,
    claim_no: str,
    action: str,
    decided_by: str,
    role: str,
    amount: int | None,
    required_approver: str | None,
    note: str = "",
) -> tuple[dict, list[dict]]:
    if action not in VALID_ACTIONS:
        raise ValueError("invalid action")
    clean_note = (note or "").strip()[:MAX_NOTE_LEN]
    entry = {
        "decision_id": f"dec-{uuid.uuid4().hex[:12]}",
        "action": action,
        "decided_by": decided_by,
        "role": role,
        "amount": amount,
        "required_approver": required_approver,
        "note": clean_note,
        "decided_at": datetime.now(tz=IST).isoformat(timespec="seconds"),
    }
    path = _store_path(audit_dir)
    with _lock:
        data = _read_all(path)
        history = list(data.get(claim_no, []))
        history.append(entry)
        data[claim_no] = history
        _write_all(path, data)
    return entry, history
