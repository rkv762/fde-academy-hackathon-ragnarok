"""T070: no question or answer text can reach the deployed log or an audit event."""
import json
import logging

from security.conftest import MGR

MARKER_Q = "zebra-quartz-marker-question"


def test_request_summary_has_only_the_listed_fields_and_no_text(ask, caplog):
    caplog.set_level(logging.DEBUG)
    out = ask("claims_manager", MGR, f"What is the status of claim CL-26-0001001? {MARKER_Q}")
    lines = [json.loads(l.message) for l in caplog.records if l.name == "lanesure.request"]
    assert lines
    allowed = {"ts", "request_id", "caller_hash", "role", "route", "source_ids", "refused", "refusal_reason_code", "injection_flags",
               "limit_reached", "cache_hit", "models_used", "tokens_in", "tokens_out", "cost_usd", "latency_ms"}
    for rec in lines:
        assert set(rec) <= allowed
        assert "ST-031" not in json.dumps(rec)  # the id appears only as a salted hash
    assert MARKER_Q not in caplog.text and out.answer not in caplog.text


def test_audit_events_drop_any_unlisted_field(tmp_path):
    from lanesure.audit import events
    events.emit(tmp_path, "credential.check", outcome="ok", question="should never be written", answer="nor this", token="eyJabc")
    text = "".join(f.read_text() for f in tmp_path.glob("*.jsonl"))
    assert "never be written" not in text and "nor this" not in text and "eyJabc" not in text and '"outcome":"ok"' in text
