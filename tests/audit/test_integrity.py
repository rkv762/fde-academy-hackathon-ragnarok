"""T113: tamper evidence. Altering, deleting or reordering an event is reported at the first break; days are linked by anchors; a clean run
verifies; many concurrent requests give a gap-free sequence and a chain that verifies; start-up never pretends a lost head is intact."""
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from lanesure.audit import chain, events as audit
from lanesure.settings import IST


def make_chain(tmp_path, n=12, day="2026-12-18", name="audit"):
    d = tmp_path / name
    t = datetime.fromisoformat(f"{day}T10:00:00+05:30")
    c = chain.AuditChain(d, clock=lambda: t)
    for i in range(n):
        c.append("tool.call", {"request_id": f"r{i}", "detail": {"template_id": "t", "rows_returned": i}})
    return d, c


def lines(d, day="2026-12-18"):
    return (d / f"events-{day}.jsonl").read_text().splitlines()


def scratch_copy(d, tmp_path):
    out = tmp_path / "scratch"
    shutil.copytree(d, out)
    return out


def test_a_clean_chain_verifies(tmp_path):
    d, _ = make_chain(tmp_path)
    v = chain.verify(d)
    assert v["ok"] is True and v["events"] == 13 and v["first_break"] is None      # 12 events plus the opening anchor


def test_altering_an_event_is_reported_at_that_event(tmp_path):
    d, _ = make_chain(tmp_path)
    s = scratch_copy(d, tmp_path)
    ls = lines(s)
    ev = json.loads(ls[5])
    ev["detail"]["rows_returned"] = 999
    ls[5] = json.dumps(ev, separators=(",", ":"))
    (s / "events-2026-12-18.jsonl").write_text("\n".join(ls) + "\n")
    v = chain.verify(s)
    assert v["ok"] is False and v["first_break"]["seq"] == ev["seq"] and v["first_break"]["reason"] == "event_hash_mismatch"
    assert chain.verify(d)["ok"] is True                                         # the original is untouched


def test_deleting_an_event_is_reported_at_the_first_break(tmp_path):
    d, _ = make_chain(tmp_path)
    s = scratch_copy(d, tmp_path)
    ls = lines(s)
    gone = json.loads(ls[4])
    del ls[4]
    (s / "events-2026-12-18.jsonl").write_text("\n".join(ls) + "\n")
    v = chain.verify(s)
    assert v["ok"] is False and v["first_break"]["seq"] == gone["seq"] + 1
    assert v["first_break"]["reason"] in ("prev_hash_mismatch", f"seq_gap_expected_{gone['seq']}")


def test_reordering_two_events_is_reported(tmp_path):
    d, _ = make_chain(tmp_path)
    s = scratch_copy(d, tmp_path)
    ls = lines(s)
    ls[3], ls[4] = ls[4], ls[3]
    (s / "events-2026-12-18.jsonl").write_text("\n".join(ls) + "\n")
    v = chain.verify(s)
    assert v["ok"] is False and v["first_break"]["seq"] in (json.loads(ls[3])["seq"], json.loads(ls[4])["seq"])


def test_deleting_the_last_event_is_caught_by_the_next_days_anchor(tmp_path):
    d, c = make_chain(tmp_path)
    t2 = datetime.fromisoformat("2026-12-19T09:00:00+05:30")
    c._clock = lambda: t2
    c.append("tool.call", {"request_id": "next", "detail": {}})
    assert chain.verify(d)["ok"] is True
    s = scratch_copy(d, tmp_path)
    ls = lines(s)
    (s / "events-2026-12-18.jsonl").write_text("\n".join(ls[:-1]) + "\n")        # drop the last event of day one
    v = chain.verify(s)
    assert v["ok"] is False and v["first_break"]["file"] == "events-2026-12-19.jsonl" and v["first_break"]["seq"] == 1
    assert v["first_break"]["reason"] in ("anchor_does_not_match_previous_day", "previous_day_event_count_differs")


def test_anchor_links_the_days_and_records_the_head_and_count(tmp_path):
    d, c = make_chain(tmp_path)
    head = json.loads(lines(d)[-1])["event_hash"]
    c._clock = lambda: datetime.fromisoformat("2026-12-19T00:00:05+05:30")
    c.append("tool.call", {"request_id": "x", "detail": {}})
    first = json.loads(lines(d, "2026-12-19")[0])
    assert first["type"] == "chain.anchor" and first["seq"] == 1 and first["prev_hash"] == head
    assert first["detail"]["prev_head"] == head and first["detail"]["events"] == 13 and first["detail"]["prev_day"] == "2026-12-18"
    assert chain.verify(d)["ok"] is True


def test_a_missing_middle_day_or_first_day_is_a_break(tmp_path):
    d, c = make_chain(tmp_path)
    for day in ("2026-12-19", "2026-12-20"):
        c._clock = lambda day=day: datetime.fromisoformat(f"{day}T09:00:00+05:30")
        c.append("tool.call", {"request_id": day, "detail": {}})
    assert chain.verify(d)["ok"] is True
    s = scratch_copy(d, tmp_path)
    (s / "events-2026-12-19.jsonl").unlink()
    assert chain.verify(s)["first_break"]["file"] == "events-2026-12-20.jsonl"
    s2 = tmp_path / "scratch2"
    shutil.copytree(d, s2)
    (s2 / "events-2026-12-18.jsonl").unlink()
    assert chain.verify(s2)["first_break"]["reason"] == "previous_day_file_missing"


def test_fifty_concurrent_requests_give_a_gap_free_sequence_that_verifies(tmp_path):
    d = tmp_path / "concurrent"

    def one(i):
        tok = audit.begin(d, f"req-{i}", "h", "customer", "s")
        try:
            for step in ("request.received", "route.chosen", "tool.call", "validation.result", "response.sent"):
                audit.note(step)
        finally:
            audit.end(tok)

    with ThreadPoolExecutor(50) as ex:
        list(ex.map(one, range(50)))
    evs = list(chain.read_events(d))
    assert len(evs) == 50 * 5 + 1
    assert [e["seq"] for e in evs] == list(range(1, len(evs) + 1))
    assert chain.verify(d)["ok"] is True
    for i in range(50):                                                          # each request's own events stay in order
        mine = [e["type"] for e in evs if e["request_id"] == f"req-{i}"]
        assert mine == ["request.received", "route.chosen", "tool.call", "validation.result", "response.sent"]


def test_restart_continues_the_same_chain(tmp_path):
    d, c = make_chain(tmp_path, 5)
    c2 = chain.AuditChain(d, clock=lambda: datetime.fromisoformat("2026-12-18T11:00:00+05:30"))
    c2.append("tool.call", {"request_id": "after", "detail": {}})
    assert chain.verify(d)["ok"] is True and json.loads(lines(d)[-1])["seq"] == 7


def test_a_lost_head_starts_a_marked_new_chain_and_verify_reports_the_gap(tmp_path):
    d, c = make_chain(tmp_path, 5)
    f = d / "events-2026-12-18.jsonl"
    f.write_text(f.read_text()[:-40])                                            # the last line is cut off: the head is unreadable
    c2 = chain.AuditChain(d, clock=lambda: datetime.fromisoformat("2026-12-18T11:00:00+05:30"))
    c2.append("tool.call", {"request_id": "after", "detail": {}})
    evs = []
    for x in lines(d):
        try:
            evs.append(json.loads(x))
        except ValueError:
            pass                                                                 # the cut-off line itself
    anchors = [e for e in evs if e["type"] == "chain.anchor" and e["detail"].get("chain_restarted")]
    alerts_ = [e for e in evs if e["type"] == "security.alert"]
    assert anchors and anchors[0]["detail"]["reason"] == "head_unreadable" and alerts_ and alerts_[0]["detail"]["alert_type"] == "chain_restarted"
    v = chain.verify(d)
    assert v["ok"] is False                                                      # the gap is reported, not hidden


def test_the_head_is_recovered_from_the_host_log_copy_when_the_file_is_lost(tmp_path):
    d, c = make_chain(tmp_path, 5)
    host_copy = lines(d)                                                         # what the host's log service kept
    (d / "events-2026-12-18.jsonl").unlink()
    c2 = chain.AuditChain(d, recover=lambda: host_copy, clock=lambda: datetime.fromisoformat("2026-12-18T11:00:00+05:30"))
    c2.append("tool.call", {"request_id": "after", "detail": {}})
    last = json.loads(lines(d)[-1])
    assert last["prev_hash"] == json.loads(host_copy[-1])["event_hash"] and last["seq"] == 7 and not c2.restart_reason


def test_a_write_failure_falls_back_to_the_standard_output_copy_and_signals_unavailable(tmp_path, caplog):
    blocker = tmp_path / "audit"
    blocker.write_text("a file where the directory should be")
    c = chain.AuditChain(blocker)
    with caplog.at_level("INFO", logger="lanesure.audit"):
        c.append("tool.call", {"request_id": "r", "detail": {}})
    assert c.available is False and "tool.call" in caplog.text
    blocker.unlink()
    c.append("tool.call", {"request_id": "r2", "detail": {}})
    assert c.available is True
