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
        self._notified: dict[str, set[str]] = {}  # day -> budget thresholds already announced (80%, cap)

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
        """Best effort: the audit trail is the source of truth for spend, so a ledger file that cannot be written never stops a request."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._state), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass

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

    def crossings(self) -> list[str]:
        """Thresholds newly crossed today, each reported once per day: "warning_80" and "cap_reached" (audit `budget.event`)."""
        with self._lock:
            self._roll()
            seen = self._notified.setdefault(self._state["day"], set())
            s, new = self._state["spend_usd"], []
            for name, limit in (("warning_80", 0.8 * self.cap_usd), ("cap_reached", self.cap_usd)):
                if s >= limit and name not in seen:
                    seen.add(name)
                    new.append(name)
            return new

    def mark_cap_seen(self) -> bool:
        """True the first time the cap blocks a call today (so the event is written once, not once per blocked call)."""
        with self._lock:
            self._roll()
            seen = self._notified.setdefault(self._state["day"], set())
            if "cap_reached" in seen:
                return False
            seen.add("cap_reached")
            return True

    def snapshot(self) -> dict:
        with self._lock:
            self._roll()
            return {**self._state, "cap_usd": self.cap_usd}

    def replace(self, day: str, spend_usd: float, calls: int) -> None:
        """Used by the start-up rebuild from audit events (T120)."""
        with self._lock:
            self._state = {"day": day, "spend_usd": float(spend_usd), "calls": int(calls)}
            self._save()

    def rebuild_from_audit(self, audit_dir: str | Path) -> dict:
        """Rebuild today's spend and call count from the day's `model.call` audit events (T120), so a restart cannot reset the
        cap. The larger of the rebuilt figure and the ledger file is kept (the safer one). When the audit files exist but
        cannot be read, fail safe: the day is treated as at the cap, so no model is called until the day rolls over."""
        from ..audit import chain

        day = self._today()
        try:
            if Path(audit_dir).exists() and not os.access(audit_dir, os.R_OK | os.X_OK):
                raise OSError("audit directory is not readable")  # a glob over it would quietly find nothing
            spend, calls = 0.0, 0
            for ev in chain.read_events(audit_dir, day):
                d = ev.get("detail") or {}
                if ev.get("type") == "model.call" and d.get("billed"):
                    spend += float(d.get("cost_usd") or 0.0)
                    calls += 1
        except (OSError, ValueError, TypeError):
            with self._lock:
                self._state = {"day": day, "spend_usd": self.cap_usd, "calls": self._state.get("calls", 0)}
                self._save()
            return {**self._state, "cap_usd": self.cap_usd, "failed_safe": True}
        with self._lock:
            self._roll()
            if self._state["day"] == day:
                spend, calls = max(spend, self._state["spend_usd"]), max(calls, self._state["calls"])
            self._state = {"day": day, "spend_usd": round(spend, 8), "calls": calls}
            self._save()
            return {**self._state, "cap_usd": self.cap_usd, "failed_safe": False}
