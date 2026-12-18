"""Spend ledger (data-model.md section 4.1; spec FR-028): US$5 per Asia/Kolkata day.

Before each model call, `allow()` says whether a call may go ahead; at the cap the model is not called and the
"limit reached" path runs. The ledger is a small writable file, outside the claims database. T120 rebuilds it from
the day's `model.call` audit events at start-up so a restart cannot reset the cap.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

from ..settings import ledger_day


class SpendLedger:
    def __init__(self, path: str | Path, cap_usd: float = 5.0, now: Callable[[], datetime] | None = None):
        self.path = Path(path)
        self.cap_usd = float(cap_usd)
        self._now = now
        self._lock = threading.Lock()
        self._state = self._load()

    def _today(self) -> str:
        return ledger_day(self._now() if self._now else None)

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return {"day": str(data["day"]), "spend_usd": float(data["spend_usd"]), "calls": int(data["calls"])}
        except (OSError, ValueError, KeyError, TypeError):
            return {"day": self._today(), "spend_usd": 0.0, "calls": 0}

    def _roll(self) -> None:
        today = self._today()
        if self._state["day"] != today:
            self._state = {"day": today, "spend_usd": 0.0, "calls": 0}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state), encoding="utf-8")
        os.replace(tmp, self.path)

    def allow(self, estimate_usd: float = 0.0) -> bool:
        """True if a model call may go ahead: spend is below the cap and spend plus the estimate stays within it."""
        with self._lock:
            self._roll()
            s = self._state["spend_usd"]
            return s < self.cap_usd and s + max(estimate_usd, 0.0) <= self.cap_usd

    def record(self, cost_usd: float | None) -> None:
        """Add one call and the cost the provider reported (unknown cost counts the call only)."""
        with self._lock:
            self._roll()
            self._state["calls"] += 1
            self._state["spend_usd"] = round(self._state["spend_usd"] + (cost_usd or 0.0), 8)
            self._save()

    def snapshot(self) -> dict:
        with self._lock:
            self._roll()
            return {**self._state, "cap_usd": self.cap_usd}

    def replace(self, day: str, spend_usd: float, calls: int) -> None:
        """Used by the start-up rebuild from audit events (T120)."""
        with self._lock:
            self._state = {"day": day, "spend_usd": float(spend_usd), "calls": int(calls)}
            self._save()
