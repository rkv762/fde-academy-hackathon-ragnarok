"""Request cache (T069). The key always carries the role and the row scope, so one caller's entry can never be served to another
scope; only answers that passed validation are stored. Held in memory, bounded, with a time limit. It saves nothing until a
model is in the path (rules-and-records answers cost no tokens), so the pipeline does not call it yet."""
from __future__ import annotations

import hashlib
import re
import threading
import time

from ..audit import events as audit
from ..schemas import AnswerEnvelope


def cache_key(question: str, role: str, row_scope: str, as_of: str, data_version: str) -> str:
    norm = re.sub(r"\s+", " ", question.strip().lower())
    return hashlib.sha256("\x1f".join((norm, role, row_scope, as_of, data_version)).encode()).hexdigest()


class RequestCache:
    def __init__(self, max_entries: int = 1000, ttl_s: float = 3600.0):
        self.max_entries, self.ttl_s = max_entries, ttl_s
        self._d: dict[str, tuple[float, AnswerEnvelope]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> AnswerEnvelope | None:
        with self._lock:
            hit = self._d.get(key)
            found = hit[1] if hit and time.monotonic() - hit[0] <= self.ttl_s else None
            if found is None:
                self._d.pop(key, None)
        audit.note("cache.lookup", hit=found is not None)
        return found

    def put(self, key: str, env: AnswerEnvelope, validated: bool) -> None:
        if not validated:
            return
        with self._lock:
            if len(self._d) >= self.max_entries:
                self._d.pop(min(self._d, key=lambda k: self._d[k][0]), None)
            self._d[key] = (time.monotonic(), env)
