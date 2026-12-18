"""Request summary line (data-model.md section 4.3): one JSON line per request, no question or answer text,
no personal data, the caller only as a salted hash. Written from the `response.sent` audit event once the audit
trail exists (tasks T116 to T118); until then the pipeline calls `emit_summary` directly."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

_log = logging.getLogger("lanesure.request")
if not _log.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(message)s"))
    _log.addHandler(_h)
    _log.setLevel(logging.INFO)
    _log.propagate = False


def caller_hash(salt: str, user_id: str) -> str:
    """HMAC-SHA256(LOG_SALT, user.id): stable per user, not reversible from the log, never the id itself."""
    return hmac.new(salt.encode("utf-8"), user_id.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


@dataclass
class RequestSummary:
    ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="milliseconds"))
    request_id: str = ""
    caller_hash: str = ""
    role: str = ""
    route: str = ""
    source_ids: list[str] = field(default_factory=list)
    refused: bool = False
    refusal_reason_code: str | None = None
    injection_flags: list[str] = field(default_factory=list)
    limit_reached: bool = False
    cache_hit: bool = False
    models_used: list[str] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0


def emit_summary(summary: RequestSummary) -> str:
    line = json.dumps(asdict(summary), separators=(",", ":"))
    _log.info(line)
    return line
