"""Revocation list (T080): token ids, application names and key ids, read from REVOKED_FILE and re-read whenever the
file changes, so a revocation takes effect on the next call without a restart. A missing file means nothing is revoked.
File format: {"jti": [...], "applications": [...], "kids": [...]}"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path


class Revocations:
    def __init__(self, path: str | Path | None):
        self.path = Path(path) if path else None
        self._mtime: float | None = None
        self._data = {"jti": set(), "applications": set(), "kids": set()}
        self._lock = threading.Lock()

    def _refresh(self) -> None:
        if not self.path:
            return
        try:
            m = os.stat(self.path).st_mtime_ns
        except OSError:
            self._mtime, self._data = None, {"jti": set(), "applications": set(), "kids": set()}
            return
        if m == self._mtime:
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._data = {k: set(map(str, raw.get(k, []))) for k in ("jti", "applications", "kids")}
            self._mtime = m
        except (OSError, ValueError):  # a half-written file must not unrevoke anything: keep the last good list
            pass

    def is_revoked(self, jti: str, application: str | None, kid: str) -> bool:
        with self._lock:
            self._refresh()
            return jti in self._data["jti"] or kid in self._data["kids"] or bool(application and application in self._data["applications"])
