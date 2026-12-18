"""Model and prompt register and the `system.config` event (T122; governance-and-audit.md section 8, data-model.md 4.7).

At every start the active models, prompt versions (with content hashes), the as-of date, a data version and the commit id are
recorded with a configuration fingerprint, so "what was running when this answer was given" is answerable. Never a secret:
key variable names, keys, the salt and the signing keys are not part of it.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from ..llm.prompts import PROMPTS
from ..settings import REPO_ROOT
from . import events

_ROLES = ("cheap", "strong", "backup")


def commit_id() -> str:
    if os.environ.get("COMMIT_ID", "").strip():
        return os.environ["COMMIT_ID"].strip()[:40]
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=3)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def data_version(index_dir: Path) -> str:
    h = hashlib.sha256()
    found = False
    for name in ("tables.json", "chunks.json"):
        p = Path(index_dir) / name
        if p.exists():
            h.update(p.read_bytes())
            found = True
    return h.hexdigest()[:12] if found else "none"


def build(settings) -> dict:
    models = [{"id": m, "provider": urlparse(base).hostname or "unknown", "role_in_chain": _ROLES[min(i, 2)] if len(settings.llm_chain) > 1 else "cheap"}
              for i, (base, m, _key_name) in enumerate(settings.llm_chain)]
    prompts = [{"id": p.id, "version": p.version, "hash": p.hash, "purpose": p.purpose} for p in PROMPTS.values()]
    dv = data_version(settings.index_dir)
    core = {"models": [m["id"] for m in models], "prompts": [f"{p['id']}@{p['version']}#{p['hash']}" for p in prompts],
            "as_of_date": settings.as_of_date.isoformat(), "data_version": dv, "cap_usd": settings.daily_cap_usd,
            "thresholds": {k: v for k, v in settings.alert_thresholds.items() if v is not None}}
    fp = hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16]
    return {"models": models, "prompts": prompts, "as_of_date": core["as_of_date"], "data_version": dv, "commit_id": commit_id(),
            "config_fingerprint": fp, "daily_cap_usd": settings.daily_cap_usd}


def emit_config(settings, reason: str = "start") -> dict:
    reg = build(settings)
    events.emit(settings.audit_dir, "system.config", request_id="", reason_code=reason, config_fingerprint=reg["config_fingerprint"],
                models=[m["id"] for m in reg["models"]], prompts=[f"{p['id']}@{p['version']}#{p['hash']}" for p in reg["prompts"]],
                as_of_date=reg["as_of_date"], data_version=reg["data_version"], commit_id=reg["commit_id"],
                debug_text_logging=bool(settings.log_debug))
    return reg
