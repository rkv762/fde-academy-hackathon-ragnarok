"""Consumption and cost summary (T121; data-model.md 4.6). Derived from the audit events of one Asia/Kolkata day, never kept
separately, so it cannot drift from them. The day's cost equals the spend ledger (the sum of billed `model.call` costs)."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from ..settings import IST, ledger_day
from . import chain


def _cost(d: dict) -> float:
    return float(d.get("cost_usd") or 0.0)


def summarise(audit_dir: Path | str, day: str | None = None, cap_usd: float = 5.0) -> dict:
    day = day or ledger_day()
    evs = list(chain.read_events(audit_dir, day))
    received = [e for e in evs if e["type"] == "request.received"]
    rejected = [e for e in evs if e["type"] == "request.rejected"]
    sent = [e for e in evs if e["type"] == "response.sent"]
    calls = [e for e in evs if e["type"] == "model.call"]
    billed = [e for e in calls if (e.get("detail") or {}).get("billed")]

    reported = sum(_cost(e["detail"]) for e in billed if e["detail"].get("cost_basis") == "reported")
    estimated = sum(_cost(e["detail"]) for e in billed if e["detail"].get("cost_basis") == "estimated")
    total = round(reported + estimated, 8)
    answered = [e for e in sent if not (e.get("detail") or {}).get("refused") and (e.get("detail") or {}).get("route") not in ("rejected",)]
    refused = [e for e in sent if (e.get("detail") or {}).get("refused")]
    rules_only = [e for e in answered if not (e["detail"].get("models_used") or [])]
    cache_hits = [e for e in sent if (e.get("detail") or {}).get("cache_hit")]
    n_sent = len(sent)

    by_model: dict[str, dict] = defaultdict(lambda: {"calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "latency_ms_total": 0,
                                                    "errors": 0, "timeouts": 0})
    for e in calls:
        d, m = e["detail"], by_model[(e["detail"].get("model_id") or "none")]
        m["calls"] += 1
        m["tokens_in"] += int(d.get("tokens_in") or 0)
        m["tokens_out"] += int(d.get("tokens_out") or 0)
        m["cost_usd"] = round(m["cost_usd"] + (_cost(d) if d.get("billed") else 0.0), 8)
        m["latency_ms_total"] += int(d.get("latency_ms") or 0)
        m["errors"] += d.get("status") == "error"
        m["timeouts"] += d.get("status") == "timeout"
    for m in by_model.values():
        m["mean_latency_ms"] = round(m.pop("latency_ms_total") / m["calls"]) if m["calls"] else None

    by_route: dict[str, dict] = defaultdict(lambda: {"requests": 0, "model_calls": 0, "cost_usd": 0.0})
    by_role: dict[str, dict] = defaultdict(lambda: {"requests": 0, "refused": 0, "cost_usd": 0.0})
    for e in sent:
        d = e["detail"]
        r = by_route[d.get("route") or "unknown"]
        r["requests"] += 1
        r["model_calls"] += len(d.get("models_used") or [])
        r["cost_usd"] = round(r["cost_usd"] + float(d.get("cost_usd") or 0.0), 8)
        q = by_role[e.get("role") or "unknown"]
        q["requests"] += 1
        q["refused"] += bool(d.get("refused"))
        q["cost_usd"] = round(q["cost_usd"] + float(d.get("cost_usd") or 0.0), 8)

    cap_ev = next((e for e in evs if e["type"] == "budget.event" and e.get("outcome") == "cap_reached"), None)
    return {
        "day": day,
        "requests": len(received), "rejected": len(rejected), "answered": len(answered), "refused": len(refused),
        "rules_only_share": round(len(rules_only) / len(answered), 4) if answered else None,
        "cache_hit_share": round(len(cache_hits) / n_sent, 4) if n_sent else None,
        "model_calls": len(calls), "billed_calls": len(billed),
        "tokens_in": sum(int(e["detail"].get("tokens_in") or 0) for e in calls),
        "tokens_out": sum(int(e["detail"].get("tokens_out") or 0) for e in calls),
        "cost_usd": total, "cost_reported_usd": round(reported, 8), "cost_estimated_usd": round(estimated, 8),
        "estimated_calls": sum(1 for e in billed if e["detail"].get("cost_basis") == "estimated"),
        "cost_per_answer_usd": round(total / len(answered), 8) if answered else None,
        "fallback_count": sum(1 for e in calls if e["detail"].get("status") == "fallback_used"),
        "limit_reached_count": sum(1 for e in sent if e["detail"].get("limit_reached")),
        "by_model": dict(by_model), "by_route": dict(by_route), "by_role": dict(by_role),
        "cap": {"cap_usd": cap_usd, "spend_usd": total, "remaining_usd": round(max(cap_usd - total, 0.0), 8),
                "crossed_at": cap_ev["ts"] if cap_ev else None},
        "alerts": [{"ts": e["ts"], "alert_type": (e["detail"] or {}).get("alert_type"), "count": (e["detail"] or {}).get("count")}
                   for e in evs if e["type"] == "security.alert"],
    }
