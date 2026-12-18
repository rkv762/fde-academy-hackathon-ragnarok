"""Audit events (stopgap for T086; the hash chain, schema checks and full event set arrive with T116 and T117).

An event carries only allow-listed fields: a token, a query string, a question, an answer or a personal value can
never be written, whatever a caller passes. One JSON line per event in AUDIT_DIR."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

ALLOWED = {"outcome", "reason", "token_type", "application", "jti_hash", "source_hash", "acted_for", "route", "role",
           "kind", "count", "window_s", "administrator", "setting"}
_lock = threading.Lock()
_seq = 0


def emit(audit_dir: Path | str, event_type: str, **detail) -> dict:
    global _seq
    clean = {k: v for k, v in detail.items() if k in ALLOWED and v is not None}
    with _lock:
        _seq += 1
        ev = {"seq": _seq, "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "type": event_type, "detail": clean}
        d = Path(audit_dir)
        d.mkdir(parents=True, exist_ok=True)
        with open(d / f"events-{ev['ts'][:10]}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, separators=(",", ":")) + "\n")
    return ev
