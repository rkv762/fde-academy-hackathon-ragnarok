"""Alert thresholds (T123; governance-and-audit.md section 7). Alerts are `security.alert` events. Every threshold is a setting
and is TBD (None = that alert is off) until the team sets it from observed behaviour; none is invented here. A threshold
fires when a count within a sliding window EXCEEDS it, once per window per caller or per kind."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Callable

from . import chain, events

KINDS = ("denied_access", "injection", "validation_failures", "fallback")


class AlertMonitor:
    def __init__(self, audit_dir: Path | str, thresholds: dict[str, int | None] | None = None, window_s: int = 60,
                 clock: Callable[[], float] = time.monotonic):
        self.dir, self.window_s, self._clock = Path(audit_dir), window_s, clock
        self.thresholds = {k: (thresholds or {}).get(k) for k in KINDS}
        self._hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self._alerted: dict[tuple[str, str], float] = {}

    def _count(self, kind: str, who: str) -> int:
        now, q = self._clock(), self._hits[(kind, who)]
        q.append(now)
        while q and now - q[0] > self.window_s:
            q.popleft()
        return len(q)

    def _maybe_alert(self, kind: str, who: str, ev: dict) -> None:
        limit = self.thresholds.get(kind)
        if limit is None:
            return
        n = self._count(kind, who)
        key, now = (kind, who), self._clock()
        if n > limit and now - self._alerted.get(key, -1e9) > self.window_s:
            self._alerted[key] = now
            events.emit(self.dir, "security.alert", request_id=ev.get("request_id") or "", alert_type=kind, window=self.window_s, count=n)

    def observe(self, ev: dict) -> None:
        t, d = ev.get("type"), ev.get("detail") or {}
        if t == "auth.decision" and ev.get("outcome") == "denied":
            self._maybe_alert("denied_access", ev.get("caller_hash") or "-", ev)
        elif t == "guard.flag":
            self._maybe_alert("injection", "all", ev)
        elif t == "validation.result" and d.get("checks_passed") is False:
            self._maybe_alert("validation_failures", "all", ev)
        elif t == "model.call" and d.get("status") == "fallback_used":
            self._maybe_alert("fallback", "all", ev)
        elif t == "budget.event" and ev.get("outcome") in ("warning_80", "cap_reached"):
            events.emit(self.dir, "security.alert", request_id=ev.get("request_id") or "", alert_type=f"spend_{ev['outcome']}",
                        window=self.window_s)

    def check_chain(self) -> dict:
        """Verify the chain and raise an alert when it is broken (run by /audit/verify and on a schedule)."""
        res = chain.verify(self.dir)
        if not res["ok"]:
            events.emit(self.dir, "security.alert", alert_type="chain_break", window=self.window_s,
                        reason_code=(res["first_break"] or {}).get("reason"))
        return res


def configure(settings) -> AlertMonitor:
    mon = AlertMonitor(settings.audit_dir, settings.alert_thresholds, settings.alert_window_s)
    events.set_observer(settings.audit_dir, mon)
    return mon
