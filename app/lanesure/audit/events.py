"""Audit events (T116; governance-and-audit.md section 2, data-model.md 4.4).

`emit` writes one event to the hash-chained daily file (chain.py). An event carries only allow-listed fields: a token, a
question, an answer, a retrieved passage, a contact number or any other personal value can never be written, whatever a
caller passes. Free text is limited to fixed reason codes and template ids; strings are length-capped and anything that
looks like a key or token is dropped. `request_id`, the pseudonymous caller and the role come from the request context set
at the start of each request (a context variable, so they follow the request into worker threads).
"""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from . import chain as _chain

EVENT_TYPES = frozenset({
    "request.received", "request.rejected", "guard.flag", "auth.decision", "action.refused", "route.chosen", "tool.call",
    "retrieval.run", "calc.run", "cache.lookup", "model.call", "budget.event", "validation.result", "response.sent",
    "admin.access", "system.config", "ingest.run", "security.alert", "chain.anchor", "credential.check", "view.read", "account.action",
    "claim.decision",
})

TOP_LEVEL = ("resource_type", "resource_ref", "outcome", "reason_code")

# Keys that may appear in `detail`. Anything else is dropped.
ALLOWED = frozenset({
    # credential, transport and alerts (stopgap set kept)
    "token_type", "application", "jti_hash", "source_hash", "acted_for", "route", "kind", "count", "window_s", "administrator",
    "setting", "http_status", "alert_type", "window", "reason",
    # request
    "conversation_hash", "question_hash", "question_length", "language", "channel", "flag_type", "where", "intent", "router",
    "allowed", "template_id", "row_scope_applied", "rows_returned", "stage", "filters_applied", "source_ids", "eligible_count",
    "calc_id", "wording_version", "value", "hit", "checks_passed", "failed_check", "regenerated", "refused", "models_used",
    "cost_usd", "latency_ms", "tokens_in", "tokens_out", "cache_hit", "limit_reached",
    # model calls (data-model 4.5)
    "call_id", "purpose", "model_id", "provider", "prompt_id", "prompt_version", "prompt_hash", "cost_basis", "status", "attempt",
    "fallback_from", "billed", "price_known",
    # budget, admin, system, ingest, anchors
    "spend_usd", "cap_usd", "day", "endpoint", "actor", "client_hash", "success", "config_fingerprint", "models", "prompts",
    "as_of_date", "data_version", "commit_id", "files_read", "files_skipped", "files_unreadable", "file_hashes", "prev_head",
    "events", "prev_day", "chain_start", "chain_restarted", "debug_text_logging", "page", "page_size", "action", "target", "decision_id",
})

_SECRET_LIKE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}|\bsk-[A-Za-z0-9_-]{12,}|\bBearer\s+\S+|-----BEGIN", re.I)
_MAX_STR, _MAX_LIST = 160, 60


def _clean_value(key: str, v):
    if isinstance(v, bool) or v is None:
        return v
    if key == "value":  # a calculated amount is business data; free text never goes here
        return v if isinstance(v, (int, float)) else None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        return None if _SECRET_LIKE.search(v) else v[:_MAX_STR]
    if isinstance(v, (list, tuple, set)):
        out = [_clean_value(key, x) for x in list(v)[:_MAX_LIST] if isinstance(x, (str, int, float, bool))]
        return [x for x in out if x is not None]
    return None


@dataclass
class Ctx:
    audit_dir: Path
    request_id: str = ""
    caller_hash: str = ""
    role: str = ""
    salt: str = ""
    hash_resources: bool = False


_ctx: contextvars.ContextVar[Ctx | None] = contextvars.ContextVar("audit_ctx", default=None)
_chains: dict[str, _chain.AuditChain] = {}
_chains_lock = threading.Lock()
_observers: dict[str, object] = {}  # per audit directory: the alert monitor (alerts.py)


def get_chain(audit_dir: Path | str, **kw) -> _chain.AuditChain:
    key = str(Path(audit_dir).resolve())
    with _chains_lock:
        c = _chains.get(key)
        if c is None:
            c = _chains[key] = _chain.AuditChain(audit_dir, **kw)
        return c


def reset() -> None:
    """Forget cached writers (tests that simulate a restart)."""
    with _chains_lock:
        _chains.clear()
        _observers.clear()


def set_observer(audit_dir: Path | str, observer) -> None:
    _observers[str(Path(audit_dir).resolve())] = observer


def begin(audit_dir: Path | str, request_id: str = "", caller_hash: str = "", role: str = "", salt: str = "",
          hash_resources: bool = False):
    return _ctx.set(Ctx(Path(audit_dir), request_id, caller_hash, role, salt, hash_resources))


def end(token) -> None:
    _ctx.reset(token)


def current() -> Ctx | None:
    return _ctx.get()


def update(**kw) -> None:
    c = _ctx.get()
    if c is not None:
        for k, v in kw.items():
            setattr(c, k, v)


def caller_hash(salt: str, user_id: str) -> str:
    """HMAC-SHA256(LOG_SALT, user id): stable per user, not reversible from the trail (also used by the request summary)."""
    return hmac.new(salt.encode("utf-8"), user_id.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def text_hash(salt: str, text: str) -> str:
    """A keyed hash that lets an auditor holding a suspect question confirm it was asked, without storing it."""
    return hmac.new(salt.encode("utf-8"), re.sub(r"\s+", " ", text.strip().lower()).encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def emit(audit_dir: Path | str | None, event_type: str, request_id: str | None = None, **fields) -> dict | None:
    """Write one event. `audit_dir` None uses the current request's directory (and does nothing outside a request)."""
    c = _ctx.get()
    if audit_dir is None:
        if c is None:
            return None
        audit_dir = c.audit_dir
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown audit event type: {event_type}")
    fields = dict(fields)
    if "reason" in fields and "reason_code" not in fields:
        fields["reason_code"] = fields.pop("reason")
    top = {k: _clean_value(k, fields.pop(k, None)) for k in TOP_LEVEL}
    if c and c.hash_resources and top["resource_ref"]:
        top["resource_ref"] = hmac.new(c.salt.encode(), str(top["resource_ref"]).encode(), hashlib.sha256).hexdigest()[:24]
    detail = {k: _clean_value(k, v) for k, v in fields.items() if k in ALLOWED}
    detail = {k: v for k, v in detail.items() if v is not None}
    body = {**top, "request_id": request_id if request_id is not None else (c.request_id if c else ""),
            "caller_hash": c.caller_hash if c else "", "role": c.role if c else "", "detail": detail}
    ev = get_chain(audit_dir).append(event_type, body)
    obs = _observers.get(str(Path(audit_dir).resolve()))
    if obs is not None and event_type != "security.alert":
        obs.observe(ev)  # alert thresholds (alerts.py); runs outside the append lock
    return ev


def note(event_type: str, **fields) -> dict | None:
    """Emit inside the current request; a no-op when there is no request context (library use, unit tests)."""
    return emit(None, event_type, **fields)


def available(audit_dir: Path | str) -> bool:
    return get_chain(audit_dir).available


def trail(audit_dir: Path | str, request_id: str) -> list[dict]:
    return [e for e in _chain.read_events(audit_dir) if e.get("request_id") == request_id]
