"""Settings, read from the environment (and app/.env for local runs). Names only; no values live in the repository.

A variable already set in the environment wins over app/.env, so a host's secret store and the hidden test's
DATA_DIR apply. Day boundaries for the spend ledger use Asia/Kolkata (spec FR-028).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "app"
IST = ZoneInfo("Asia/Kolkata")


def load_env_file(path: Path | None = None) -> None:
    """Read app/.env if present; never overrides a variable that is already set."""
    path = path or APP_DIR / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, eq, val = line.strip().partition("=")
        if eq and not key.startswith("#") and val.strip():
            os.environ.setdefault(key.strip(), val.strip())


def _repo_path(raw: str) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else REPO_ROOT / p


def _int(name: str, default: int | None) -> int | None:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def _bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    return default if not raw else raw in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path
    port: int = 8000
    llm_chain: list[tuple[str, str, str]] = field(default_factory=list)  # (base_url, model, key variable name)
    daily_cap_usd: float = 5.0
    request_deadline_s: float = 50.0
    as_of_date: date = date(2026, 12, 18)
    auth_issuer: str = ""
    auth_audience: str = ""
    auth_public_keys: str = ""  # JSON object of public keys by key id; never a private key
    token_max_lifetime: dict[str, int | None] = field(default_factory=dict)  # by token type; None until decided
    allow_token_in_query: bool = False
    revoked_file: str = ""
    enforce_https: bool = False
    siu_pdf_key_set: bool = False  # only whether it exists; the value is read where needed, never stored here
    log_salt: str = ""
    audit_dir: Path = Path("audit")
    audit_hash_resources: bool = False
    alert_thresholds: dict[str, int | None] = field(default_factory=dict)
    alert_window_s: int = 60
    ledger_file: Path | None = None  # the writable spend ledger; defaults to <audit_dir>/spend-ledger.json
    model_prices: dict[str, tuple[float, float]] = field(default_factory=dict)  # model id -> USD per million tokens (in, out); TBD
    rate_limit_per_credential: int | None = None  # per minute; TBD until measured (T071)
    rate_limit_per_source: int | None = None
    auth_failure_limit_per_source: int | None = None  # failed credential checks per minute before an alert; TBD
    auth_failure_limit_per_credential: int | None = None
    auth_login_enabled: bool = False  # opt-in ID + password login (off by default to keep API-only deployments token-only)
    credentials_file: str = ""  # external JSON file of scrypt password hashes (never inside the repo)
    auth_signing_key_file: str = ""  # external Ed25519 private key path used only when auth_login_enabled is true
    auth_signing_kid: str = ""
    auth_login_ttl_s: int = 3600
    auth_login_failure_limit_per_source: int | None = 10
    auth_login_failure_limit_per_user: int | None = 5
    docs_auth_user: str = ""
    docs_auth_password: str = ""
    index_dir: Path = Path(".index")
    log_debug: bool = False
    published_contacts_file: str = ""
    whisper_model: str = "small"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "database" / "lanesure_claims.db"

    @property
    def documents_dir(self) -> Path:
        return self.data_dir / "documents"


def parse_llm_chain(raw: str) -> list[tuple[str, str, str]]:
    out = []
    for item in raw.split(","):
        parts = item.split("|")
        if len(parts) == 3:
            out.append((parts[0].strip(), parts[1].strip(), parts[2].strip()))
    return out


def _prices(raw: str) -> dict[str, tuple[float, float]]:
    """MODEL_PRICES is a JSON object {"model id": [USD per million tokens in, out]}; empty until the models are chosen."""
    import json
    try:
        return {k: (float(v[0]), float(v[1])) for k, v in json.loads(raw).items()} if raw.strip() else {}
    except (ValueError, TypeError, IndexError, AttributeError):
        return {}


def load_settings() -> Settings:
    load_env_file()
    data_dir = Path(os.environ.get("DATA_DIR") or REPO_ROOT / "data")
    return Settings(
        data_dir=data_dir,
        port=_int("PORT", 8000) or 8000,
        llm_chain=parse_llm_chain(os.environ.get("LLM_CHAIN", "")),
        daily_cap_usd=_float("DAILY_CAP_USD", 5.0),
        request_deadline_s=_float("REQUEST_DEADLINE_S", 50.0),
        as_of_date=date.fromisoformat(os.environ.get("AS_OF_DATE", "").strip() or "2026-12-18"),
        auth_issuer=os.environ.get("AUTH_ISSUER", ""),
        auth_audience=os.environ.get("AUTH_AUDIENCE", ""),
        auth_public_keys=os.environ.get("AUTH_PUBLIC_KEYS", ""),
        token_max_lifetime={
            t: _int(f"TOKEN_MAX_LIFETIME_{t.upper()}", None) for t in ("user", "application", "administrator")
        },
        allow_token_in_query=_bool("ALLOW_TOKEN_IN_QUERY", False),
        revoked_file=os.environ.get("REVOKED_FILE", ""),
        enforce_https=_bool("ENFORCE_HTTPS", False),
        siu_pdf_key_set=bool(os.environ.get("SIU_PDF_KEY")),
        log_salt=os.environ.get("LOG_SALT", ""),
        audit_dir=Path(os.environ.get("AUDIT_DIR") or "audit"),
        audit_hash_resources=_bool("AUDIT_HASH_RESOURCES", False),
        alert_thresholds={
            k: _int(f"ALERT_{k.upper()}", None) for k in ("denied_access", "injection", "validation_failures", "fallback")
        },
        alert_window_s=_int("ALERT_WINDOW_S", 60) or 60,
        ledger_file=Path(os.environ["LEDGER_FILE"]) if os.environ.get("LEDGER_FILE") else None,
        model_prices=_prices(os.environ.get("MODEL_PRICES", "")),
        rate_limit_per_credential=_int("RATE_LIMIT_PER_CREDENTIAL", None),
        rate_limit_per_source=_int("RATE_LIMIT_PER_SOURCE", None),
        auth_failure_limit_per_source=_int("AUTH_FAILURE_LIMIT_PER_SOURCE", None),
        auth_failure_limit_per_credential=_int("AUTH_FAILURE_LIMIT_PER_CREDENTIAL", None),
        auth_login_enabled=_bool("AUTH_LOGIN_ENABLED", False),
        credentials_file=os.environ.get("CREDENTIALS_FILE", ""),
        auth_signing_key_file=os.environ.get("AUTH_SIGNING_KEY_FILE", ""),
        auth_signing_kid=os.environ.get("AUTH_SIGNING_KID", ""),
        auth_login_ttl_s=_int("AUTH_LOGIN_TTL_S", 3600) or 3600,
        auth_login_failure_limit_per_source=_int("AUTH_LOGIN_FAILURE_LIMIT_PER_SOURCE", 10),
        auth_login_failure_limit_per_user=_int("AUTH_LOGIN_FAILURE_LIMIT_PER_USER", 5),
        docs_auth_user=os.environ.get("DOCS_AUTH_USER", ""),
        docs_auth_password=os.environ.get("DOCS_AUTH_PASSWORD", ""),
        index_dir=_repo_path(os.environ.get("INDEX_DIR") or ".index"),
        log_debug=_bool("LOG_DEBUG", False),
        published_contacts_file=os.environ.get("PUBLISHED_CONTACTS_FILE", ""),
        whisper_model=os.environ.get("WHISPER_MODEL", "").strip() or "small",
    )


def ledger_day(now: datetime | None = None) -> str:
    """The Asia/Kolkata calendar date that the spend ledger belongs to."""
    now = now or datetime.now(tz=IST)
    return now.astimezone(IST).date().isoformat()
