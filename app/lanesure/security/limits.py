"""Per-credential and per-source rate limits (T071), per minute. Limits come from settings and are TBD: with none set, nothing
is limited. Each credential has its own bucket, so the scorer's application credential cannot be crowded out by anyone else."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, per_credential: int | None, per_source: int | None, window_s: float = 60.0):
        self.limits = {"credential": per_credential, "source": per_source}
        self.window = window_s
        self._hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, credential: str, source: str) -> bool:
        """Count one request against both buckets; False when either is full (the request is then not counted again)."""
        now = time.monotonic()
        with self._lock:
            qs = []
            for kind, key in (("credential", credential), ("source", source)):
                limit = self.limits[kind]
                if limit is None:
                    continue
                q = self._hits[(kind, key)]
                while q and now - q[0] > self.window:
                    q.popleft()
                if len(q) >= limit:
                    return False
                qs.append(q)
            for q in qs:
                q.append(now)
            return True
