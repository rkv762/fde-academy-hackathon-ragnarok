"""Failed-attempt throttling per source and per credential (T084). Only failures count, so a valid token is never
throttled by it; crossing a threshold raises one `security.alert` per window and the response stays the same 401.
Thresholds come from settings and are TBD; with none set nothing is counted against."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class FailureThrottle:
    def __init__(self, per_source: int | None, per_credential: int | None, window_s: int = 60):
        self.limits = {"source": per_source, "credential": per_credential}
        self.window = window_s
        self._hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self._alerted: dict[tuple[str, str], float] = {}
        self._lock = threading.Lock()

    def failed(self, source: str, credential: str | None) -> list[str]:
        """Record a failure; return the kinds ('source', 'credential') that just crossed their threshold."""
        now = time.monotonic()
        crossed = []
        with self._lock:
            for kind, key in (("source", source), ("credential", credential)):
                limit = self.limits[kind]
                if not key or limit is None:
                    continue
                q = self._hits[(kind, key)]
                q.append(now)
                while q and now - q[0] > self.window:
                    q.popleft()
                if len(q) >= limit and now - self._alerted.get((kind, key), -1e9) > self.window:
                    self._alerted[(kind, key)] = now
                    crossed.append(kind)
        return crossed
