"""Append-only, hash-chained audit files (T117; governance-and-audit.md section 4).

One file per Asia/Kolkata day, `events-YYYY-MM-DD.jsonl`, plus a copy on standard output for the host's log service.
Each event carries `seq` (1, 2, 3 ... within the day), `prev_hash` and `event_hash = SHA-256(canonical body + prev_hash)`.
Altering, deleting or reordering a past event breaks the chain from that point. The first event of every day is a
`chain.anchor` holding the previous day's head. This is tamper-EVIDENT, not tamper-proof: someone with full control of the
instance could rewrite both the file and the chain; the second copy in the host log service is the mitigation.

Appends are serialised by one lock, held only for the append (never across a model call or a database read), so concurrent
requests produce one unbroken sequence.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sys
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Iterator

from ..settings import IST

GENESIS = "0" * 64
FIELDS = ("seq", "event_id", "request_id", "ts", "type", "caller_hash", "role", "resource_type", "resource_ref", "outcome",
          "reason_code", "detail")

_copy = logging.getLogger("lanesure.audit")
if not _copy.handlers:  # the standard-output copy: the host log service keeps a second copy of every event
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(message)s"))
    _copy.addHandler(_h)
    _copy.setLevel(logging.INFO)
    _copy.propagate = False


def canonical(body: dict) -> str:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def hash_event(body: dict, prev_hash: str) -> str:
    return hashlib.sha256((canonical(body) + prev_hash).encode("utf-8")).hexdigest()


def _body(ev: dict) -> dict:
    return {k: ev.get(k) for k in FIELDS}


def line_valid(ev: dict) -> bool:
    try:
        return hash_event(_body(ev), ev["prev_hash"]) == ev["event_hash"]
    except (KeyError, TypeError):
        return False


def day_files(directory: Path) -> list[Path]:
    return sorted(Path(directory).glob("events-????-??-??.jsonl"))


def read_file(path: Path) -> Iterator[dict]:
    with open(path, encoding="utf-8") as f:
        for raw in f:
            raw = raw.strip()
            if raw:
                try:
                    yield json.loads(raw)
                except ValueError:
                    yield {"_unparseable": raw[:60]}


class AuditChain:
    """One writer per directory in this process."""

    def __init__(self, directory: Path | str, recover: Callable[[], Iterable[str]] | None = None,
                 clock: Callable[[], datetime] | None = None):
        self.dir = Path(directory)
        self._clock = clock or (lambda: datetime.now(IST))
        self._recover = recover
        self._lock = threading.Lock()
        self.available = True
        self._day: str | None = None
        self._seq = 0
        self._head = GENESIS
        self._count_today = 0
        self._started = False
        self.restart_reason: str | None = None
        self._needs_newline = False

    # ---- start-up -------------------------------------------------------------------------------------
    def _load(self) -> None:
        """Find the head of the chain. Never pretends it is whole when it cannot be found."""
        self._started = True
        try:
            files = day_files(self.dir)
        except OSError:
            files = []
        if not files:
            recovered = self._recover_head()  # the day file may have been lost; the host log copy may still hold the head
            if recovered:
                self._day, self._seq, self._head, self._count_today = recovered
            return  # otherwise a brand-new chain: the first append writes the opening anchor
        raw = list(read_file(files[-1]))
        evs = [e for e in raw if "_unparseable" not in e]
        last = raw[-1] if raw and "_unparseable" not in raw[-1] else None  # a cut-off final line means the head is lost
        if last is not None and line_valid(last):
            self._day, self._seq, self._head, self._count_today = files[-1].stem[7:], int(last["seq"]), last["event_hash"], len(evs)
            return
        recovered = self._recover_head()
        if recovered:
            self._day, self._seq, self._head, self._count_today = recovered
            return
        self.restart_reason = "head_unreadable"
        self._needs_newline = True  # the last line was cut off: start the next event on a fresh line

    def _recover_head(self) -> tuple[str, int, str, int] | None:
        """Take the last intact event from the host log copy, when that copy can be read."""
        if self._recover is None:
            return None
        best = None
        try:
            for raw in self._recover():
                try:
                    ev = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(ev, dict) and line_valid(ev) and (best is None or (ev["ts"], ev["seq"]) >= (best["ts"], best["seq"])):
                    best = ev
        except Exception:
            return None
        return None if best is None else (best["ts"][:10], int(best["seq"]), best["event_hash"], int(best["seq"]))

    # ---- append ---------------------------------------------------------------------------------------
    def append(self, event_type: str, fields: dict) -> dict:
        with self._lock:
            if not self._started:
                self._load()
            now = self._clock()
            today = now.date().isoformat()
            if self._day != today or self.restart_reason:
                self._open_day(now, today)
            return self._write(event_type, fields, now)

    def _open_day(self, now: datetime, today: str) -> None:
        restarted = self.restart_reason
        detail = {"events": self._count_today, "prev_day": self._day, "prev_head": self._head if self._day else None}
        if restarted:
            detail = {"chain_restarted": True, "reason": restarted, "prev_head": None}
        elif self._day is None:
            detail = {"chain_start": True, "prev_head": None}
        if self._day != today:
            self._seq, self._count_today = 0, 0
        prev = GENESIS if restarted else self._head
        self._day = today
        self.restart_reason = None
        self._write("chain.anchor", {"detail": detail}, now, prev_override=prev)
        if restarted:
            self._write("security.alert", {"detail": {"alert_type": "chain_restarted", "reason": restarted}}, now)

    def _write(self, event_type: str, fields: dict, now: datetime, prev_override: str | None = None) -> dict:
        self._seq += 1
        body = {k: fields.get(k) for k in FIELDS}
        body.update(seq=self._seq, event_id=uuid.uuid4().hex[:16], ts=now.isoformat(timespec="milliseconds"), type=event_type,
                    detail=fields.get("detail") or {})
        prev = prev_override if prev_override is not None else self._head
        ev = {**body, "prev_hash": prev, "event_hash": hash_event(body, prev)}
        line = json.dumps(ev, separators=(",", ":"), ensure_ascii=True)
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.dir / f"events-{self._day}.jsonl", "a", encoding="utf-8") as f:
                f.write(("\n" if self._needs_newline else "") + line + "\n")
                self._needs_newline = False
                f.flush()
            self.available = True
        except OSError:
            self.available = False  # fall back to the standard-output copy; data-bearing answers fail closed (pipeline)
        _copy.info(line)
        self._head, self._count_today = ev["event_hash"], self._count_today + 1
        return ev


# ---- reading and verification ---------------------------------------------------------------------------
def read_events(directory: Path | str, day: str | None = None) -> Iterator[dict]:
    for p in day_files(Path(directory)):
        if day is None or p.stem[7:] == day:
            yield from (e for e in read_file(p) if "_unparseable" not in e)


def verify(directory: Path | str) -> dict:
    """Re-compute every chain and report the first break: {ok, files, events, first_break}."""
    first_break, total, files = None, 0, day_files(Path(directory))
    prev_head, prev_day, prev_count = None, None, 0

    def brk(path, seq, reason):
        nonlocal first_break
        if first_break is None:
            first_break = {"file": path.name, "seq": seq, "reason": reason}

    for p in files:
        expect_seq, prev_hash, count = 1, None, 0
        for i, ev in enumerate(read_file(p)):
            if "_unparseable" in ev:
                brk(p, expect_seq, "unreadable_line")
                break
            total += 1
            count += 1
            if i == 0:
                if ev.get("type") != "chain.anchor":
                    brk(p, ev.get("seq"), "day_does_not_open_with_anchor")
                else:
                    d = ev.get("detail") or {}
                    if d.get("chain_restarted"):
                        brk(p, ev.get("seq"), f"chain_restarted:{d.get('reason')}")
                    elif prev_head is not None and (ev.get("prev_hash") != prev_head or d.get("prev_head") != prev_head):
                        brk(p, ev.get("seq"), "anchor_does_not_match_previous_day")
                    elif prev_head is not None and d.get("events") != prev_count:
                        brk(p, ev.get("seq"), "previous_day_event_count_differs")
                    elif prev_head is None and d.get("prev_head"):
                        brk(p, ev.get("seq"), "previous_day_file_missing")
            elif ev.get("prev_hash") != prev_hash:
                brk(p, ev.get("seq"), "prev_hash_mismatch")
            if ev.get("seq") != expect_seq:
                brk(p, ev.get("seq"), f"seq_gap_expected_{expect_seq}")
            if not line_valid(ev):
                brk(p, ev.get("seq"), "event_hash_mismatch")
            prev_hash, expect_seq = ev.get("event_hash"), expect_seq + 1
        prev_head, prev_day, prev_count = prev_hash, p.stem[7:], count
    return {"ok": first_break is None, "files": len(files), "events": total, "first_break": first_break}
