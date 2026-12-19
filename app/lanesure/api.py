"""HTTP layer: POST /ask, the administrator routes /audit/* and /logs, GET /health and a data-free contract page.

Order on /ask (api-security.md section 3): size and content-type limits, then the credential (before the body is
read), then the body, then identity from the credential only (a body `user` that differs is a 403), then the
pipeline. Every credential failure is one identical 401, whatever the cause; the reason code goes to the audit
trail only. Tokens and query strings are never logged.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .audit import alerts, chain as audit_chain, events as audit, register, usage as audit_usage
from .auth.credentials import CredentialStore
from .auth.issue import issue_token
from .auth.limits import FailureThrottle
from .auth.tokens import AuthError, Credential, TokenVerifier
from . import logging as reqlog
from .pipeline import Pipeline
from . import replies
from .schemas import AskRequest, envelope
from .security.access import IdentityMismatch, InvalidRole, authorisation_from_credential
from .security.limits import RateLimiter
from .settings import Settings, load_settings
from . import stt

Verifier = Callable[..., Credential]

_UNAUTHORIZED_BODY = {"detail": "Unauthorized"}
NO_STORE = {"Cache-Control": "no-store"}
MAX_BODY_BYTES = 16 * 1024
MAX_JSON_DEPTH = 8
SECURITY_HEADERS = {
    "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
DOCS_CSP = "default-src 'self' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; frame-ancestors 'none'"
DOCS_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}


def _check_docs_basic_auth(header: str | None, expected_user: str, expected_password: str) -> bool:
    if not header or len(header) > 1024:
        return False
    scheme, sep, encoded = header.partition(" ")
    if sep != " " or scheme.lower() != "basic" or not encoded.strip():
        return False
    try:
        decoded = base64.b64decode(encoded.strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return False
    user, colon, password = decoded.partition(":")
    if colon != ":":
        return False
    user_ok = hmac.compare_digest(user.encode("utf-8"), expected_user.encode("utf-8"))
    pw_ok = hmac.compare_digest(password.encode("utf-8"), expected_password.encode("utf-8"))
    return user_ok and pw_ok


def unauthorized() -> JSONResponse:
    return JSONResponse(_UNAUTHORIZED_BODY, status_code=401, headers={"WWW-Authenticate": "Bearer", **NO_STORE})


def _depth(obj, d: int = 0) -> int:
    if isinstance(obj, dict):
        return max([_depth(v, d + 1) for v in obj.values()] + [d + 1])
    if isinstance(obj, list):
        return max([_depth(v, d + 1) for v in obj] + [d + 1])
    return d


def create_app(verifier: Verifier | None = None, settings: Settings | None = None, pipeline: Pipeline | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="LaneSure claims assistant")
    app.state.settings = settings
    app.state.verify = verifier or TokenVerifier.from_settings(settings)
    app.state.pipeline = pipeline or Pipeline(settings)
    alerts.configure(settings)
    register.emit_config(settings)  # system.config: models, prompt versions, as-of date, data version, commit id (never secrets)
    limiter = RateLimiter(settings.rate_limit_per_credential, settings.rate_limit_per_source)
    throttle = FailureThrottle(settings.auth_failure_limit_per_source, settings.auth_failure_limit_per_credential)

    login_configured = bool(
        settings.auth_login_enabled
        and settings.credentials_file
        and settings.auth_signing_key_file
        and settings.auth_signing_kid
        and settings.auth_issuer
        and settings.auth_audience
    )

    cred_store = CredentialStore(settings.credentials_file) if login_configured else None

    def source_hash(request: Request) -> str:
        host = request.client.host if request.client else "unknown"
        return hmac.new((settings.log_salt or "x").encode(), host.encode(), hashlib.sha256).hexdigest()[:16]

    def check(request: Request, route: str, types: tuple[str, ...], scope: str, on_fail: Callable[[], None] | None = None) -> Credential | None:
        """Verify the credential; record the outcome (never the token); count failures. None means a 401 is due."""
        header = request.headers.get("authorization")
        if header is None and settings.allow_token_in_query and types == ("user", "application"):
            q = request.query_params.get("access_token")  # application tokens only; the query is never logged
            header = f"Bearer {q}" if q else None
        src = source_hash(request)
        try:
            cred = app.state.verify(header, types=types, scope=scope)
            if header is not None and request.headers.get("authorization") is None and cred.typ != "application":
                raise AuthError("query_token_not_application")
            if cred_store is not None and cred.typ in ("user", "administrator") and cred_store.is_disabled(cred.sub):
                raise AuthError("account_disabled")  # a disabled account's existing tokens stop working immediately (UAT-30)
        except AuthError as e:
            if on_fail is not None:
                on_fail()
            for kind in throttle.failed(src, None):
                audit.emit(settings.audit_dir, "security.alert", kind=f"auth_failures_{kind}", window_s=throttle.window, route=route)
            audit.emit(settings.audit_dir, "credential.check", outcome="denied", reason=e.reason, route=route, source_hash=src)
            return None
        audit.emit(settings.audit_dir, "credential.check", outcome="ok", token_type=cred.typ, route=route, source_hash=src,
                   application=cred.sub if cred.typ == "application" else None,
                   jti_hash=hashlib.sha256(cred.jti.encode()).hexdigest()[:16])
        return cred

    def early(request: Request, code: str, status: int, detail: str) -> JSONResponse:
        """A transport-level rejection. For /ask it still gets a request id, a trail and the X-Request-Id header."""
        headers = dict(SECURITY_HEADERS)
        if request.url.path == "/ask":
            rid = uuid.uuid4().hex
            token = audit.begin(settings.audit_dir, rid, salt=settings.log_salt)
            try:
                audit.emit(None, "request.rejected", outcome="rejected", reason_code=code, http_status=status)
                audit.emit(None, "response.sent", outcome="rejected", reason_code=code, route="rejected", refused=False, http_status=status)
            finally:
                audit.end(token)
            headers["X-Request-Id"] = rid
        return JSONResponse({"detail": detail}, status_code=status, headers=headers)

    @app.middleware("http")
    async def transport(request: Request, call_next):
        # /health is exempt: the load balancer's health check is plain HTTP inside the network and returns no data
        if settings.enforce_https and request.url.path != "/health" and request.headers.get("x-forwarded-proto", request.url.scheme) != "https":
            return early(request, "HTTPS_REQUIRED", 400, "HTTPS required")
        if (
            settings.docs_auth_user
            and settings.docs_auth_password
            and request.url.path.rstrip("/") in DOCS_PATHS
            and not _check_docs_basic_auth(request.headers.get("authorization"), settings.docs_auth_user, settings.docs_auth_password)
        ):
            return JSONResponse(
                _UNAUTHORIZED_BODY,
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="LaneSure API docs"', **SECURITY_HEADERS},
            )
        if request.method == "POST":
            length = request.headers.get("content-length")
            max_bytes = stt.MAX_AUDIO_BYTES if request.url.path == "/transcribe" else MAX_BODY_BYTES
            if length and length.isdigit() and int(length) > max_bytes:
                return early(request, "REQUEST_TOO_LARGE", 413, "Request too large")
            if request.url.path in ("/ask", "/auth/login") and "application/json" not in request.headers.get("content-type", ""):
                return early(request, "UNSUPPORTED_MEDIA_TYPE", 415, "Unsupported media type")
            if request.url.path == "/transcribe" and not request.headers.get("content-type", "").lower().startswith("audio/"):
                return early(request, "UNSUPPORTED_MEDIA_TYPE", 415, "Unsupported media type")
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            if request.url.path in ("/docs", "/redoc") and k == "Content-Security-Policy":
                response.headers[k] = DOCS_CSP
            else:
                response.headers.setdefault(k, v)
        if settings.enforce_https:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_errors(request: Request, exc: StarletteHTTPException):
        return JSONResponse({"detail": {404: "Not found", 405: "Method not allowed"}.get(exc.status_code, "Error")},
                            status_code=exc.status_code, headers=SECURITY_HEADERS)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/auth/config", include_in_schema=False)
    async def auth_config() -> JSONResponse:
        return JSONResponse({"login_enabled": login_configured}, headers=NO_STORE)

    if login_configured:
        signing_pem = Path(settings.auth_signing_key_file).expanduser().read_text(encoding="utf-8")
        login_failures: dict[tuple[str, str], deque] = defaultdict(deque)
        login_lock = threading.Lock()
        login_window_s = 60

        def _prune_and_blocked(src: str, uid_hash: str) -> bool:
            now = time.monotonic()
            with login_lock:
                for kind, key, limit in (
                    ("source", src, settings.auth_login_failure_limit_per_source),
                    ("user", uid_hash, settings.auth_login_failure_limit_per_user),
                ):
                    if not limit or not key:
                        continue
                    q = login_failures[(kind, key)]
                    while q and now - q[0] > login_window_s:
                        q.popleft()
                    if len(q) >= limit:
                        return True
            return False

        def _record_login_failure(src: str, uid_hash: str) -> None:
            now = time.monotonic()
            with login_lock:
                login_failures[("source", src)].append(now)
                if uid_hash:
                    login_failures[("user", uid_hash)].append(now)

        def _clear_user_failures(uid_hash: str) -> None:
            if not uid_hash:
                return
            with login_lock:
                login_failures.pop(("user", uid_hash), None)

        async def login(request: Request) -> JSONResponse:
            rid = uuid.uuid4().hex
            src = source_hash(request)
            token = audit.begin(settings.audit_dir, rid, salt=settings.log_salt)
            try:
                raw = await request.body()
                if len(raw) > 2048:
                    return JSONResponse({"detail": "Request too large"}, status_code=413, headers=NO_STORE)
                try:
                    payload = json.loads(raw)
                except ValueError:
                    return JSONResponse({"detail": "Enter both your ID and password."}, status_code=422, headers=NO_STORE)
                if not isinstance(payload, dict):
                    return JSONResponse({"detail": "Enter both your ID and password."}, status_code=422, headers=NO_STORE)
                user_id = payload.get("user_id") if isinstance(payload.get("user_id"), str) else ""
                password = payload.get("password") if isinstance(payload.get("password"), str) else ""
                uid_norm = user_id.strip()
                if not uid_norm or not password:
                    return JSONResponse({"detail": "Enter both your ID and password."}, status_code=422, headers=NO_STORE)
                uid_hash = audit.caller_hash(settings.log_salt, uid_norm)
                if _prune_and_blocked(src, uid_hash):
                    audit.emit(settings.audit_dir, "security.alert", kind="login_rate_limited", route="/auth/login",
                               source_hash=src, caller_hash=uid_hash)
                    return JSONResponse(
                        {"detail": "Too many failed sign-in attempts. Please wait a minute and try again."},
                        status_code=429, headers={"Retry-After": str(login_window_s), **NO_STORE},
                    )
                account = cred_store.authenticate(uid_norm, password)
                if account is None:
                    _record_login_failure(src, uid_hash)
                    audit.emit(settings.audit_dir, "credential.check", outcome="denied", reason="invalid_credentials",
                               route="/auth/login", source_hash=src, caller_hash=uid_hash)
                    return JSONResponse({"detail": "Invalid ID or password."}, status_code=401, headers=NO_STORE)
                _clear_user_failures(uid_hash)
                cap = settings.token_max_lifetime.get(account["typ"])
                ttl = min(settings.auth_login_ttl_s, cap) if cap is not None else settings.auth_login_ttl_s
                signed = issue_token(
                    signing_pem, settings.auth_signing_kid,
                    typ=account["typ"], sub=account["sub"], role=account["role"],
                    issuer=settings.auth_issuer, audience=settings.auth_audience, ttl=ttl,
                )
                audit.emit(settings.audit_dir, "credential.check", outcome="ok", token_type=account["typ"],
                           route="/auth/login", source_hash=src, caller_hash=uid_hash, role=account["role"] or account["typ"])
                resp = JSONResponse(
                    {
                        "token": signed,
                        "token_type": "Bearer",
                        "expires_in": ttl,
                        "user": {"id": account["sub"], "type": account["typ"], "role": account["role"]},
                    },
                    headers=NO_STORE,
                )
                resp.headers["X-Request-Id"] = rid
                return resp
            finally:
                audit.end(token)

        app.add_api_route("/auth/login", login, methods=["POST"], include_in_schema=False)

    # ---- the role-workspace app: a shell page and an allow-list of static assets (specs/002-role-workspaces) -------------------------
    web_dir = Path(__file__).resolve().parents[1] / "web"
    app_csp = {"Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
                                          "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"}
    static_ok = re.compile(r"^(css|js|locales|assets)/[A-Za-z0-9_./-]+\.(css|js|json|svg|png|ico)$")
    media = {".css": "text/css", ".js": "text/javascript", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png",
             ".ico": "image/x-icon"}

    @app.get("/app", response_class=HTMLResponse, include_in_schema=False)
    async def workspace_page() -> HTMLResponse:
        return HTMLResponse((web_dir / "app.html").read_text(encoding="utf-8"), headers={**NO_STORE, **app_csp})

    @app.get("/static/{path:path}", include_in_schema=False)
    async def static_file(path: str) -> Response:
        """Only files under css/, js/, locales/ and assets/ with a known extension; no directory listing, no traversal."""
        if not static_ok.match(path) or ".." in path:  # the allow-list is checked BEFORE the filesystem is touched (null bytes, traversal)
            return JSONResponse({"detail": "Not found"}, status_code=404, headers=SECURITY_HEADERS)
        target = (web_dir / path).resolve()
        if not target.is_file() or web_dir.resolve() not in target.parents:
            return JSONResponse({"detail": "Not found"}, status_code=404, headers=SECURITY_HEADERS)
        return Response(target.read_bytes(), media_type=media[target.suffix], headers={**NO_STORE, **app_csp})

    from .views.routes import register as register_views
    register_views(app, settings=settings, check=check, limiter=limiter, source_hash=source_hash, unauthorized=unauthorized)

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def demo_page() -> HTMLResponse:
        """The text demo page (T128): static files, no data until a signed token is selected in the page (spec US5)."""
        return HTMLResponse((Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8"),
                            headers={**NO_STORE, **page_csp})

    @app.get("/index.js", include_in_schema=False)
    async def demo_script() -> Response:
        return Response((Path(__file__).resolve().parents[1] / "web" / "index.js").read_text(encoding="utf-8"),
                        media_type="text/javascript", headers={**NO_STORE, **page_csp})

    def rejected(code: str, status: int, started: float, response: JSONResponse) -> JSONResponse:
        """A request that never reached the pipeline: request.rejected then response.sent, under the same request id."""
        audit.emit(None, "request.rejected", outcome="rejected", reason_code=code, http_status=status)
        audit.emit(None, "response.sent", outcome="rejected", reason_code=code, route="rejected", refused=False, http_status=status,
                   latency_ms=int((time.monotonic() - started) * 1000))
        return response

    @app.post("/ask")
    async def ask(request: Request) -> JSONResponse:
        request_id = uuid.uuid4().hex
        token = audit.begin(settings.audit_dir, request_id, salt=settings.log_salt, hash_resources=settings.audit_hash_resources)
        try:
            resp = await _ask(request, request_id)
        finally:
            audit.end(token)
        resp.headers["X-Request-Id"] = request_id
        return resp

    async def _ask(request: Request, request_id: str) -> JSONResponse:
        started = time.monotonic()
        # 1. credential, before the body is read
        credential = check(request, "/ask", ("user", "application"), "ask",
                           on_fail=lambda: audit.emit(None, "request.rejected", outcome="rejected", reason_code="UNAUTHORIZED", http_status=401))
        if credential is None:
            audit.emit(None, "response.sent", outcome="rejected", reason_code="UNAUTHORIZED", route="rejected", refused=False,
                       http_status=401, latency_ms=int((time.monotonic() - started) * 1000))
            return unauthorized()
        # 2. rate limit, counted separately for each credential and each source (a safe reply, not a refusal)
        if not limiter.allow(f"{credential.typ}:{credential.sub}", source_hash(request)):
            audit.emit(settings.audit_dir, "security.alert", kind="rate_limited", route="/ask", token_type=credential.typ,
                       application=credential.sub if credential.typ == "application" else None)
            return rejected("RATE_LIMITED", 429, started, JSONResponse(envelope(replies.RATE_LIMITED).model_dump(), status_code=429,
                                                                       headers={"Retry-After": "30", **NO_STORE}))
        # 3. body
        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            return rejected("REQUEST_TOO_LARGE", 413, started, JSONResponse({"detail": "Request too large"}, status_code=413, headers=NO_STORE))
        try:
            payload = json.loads(raw)
            if _depth(payload) > MAX_JSON_DEPTH:
                raise ValueError("too deep")
            body = AskRequest.model_validate(payload)
        except (ValueError, ValidationError, RecursionError):
            return rejected("INVALID_REQUEST", 422, started, JSONResponse({"detail": "Invalid request"}, status_code=422, headers=NO_STORE))
        # 4. identity from the credential only
        try:
            auth = authorisation_from_credential(credential, body.user)
        except AuthError:
            return rejected("UNAUTHORIZED", 401, started, unauthorized())
        except (InvalidRole, IdentityMismatch) as e:
            audit.emit(settings.audit_dir, "credential.check", outcome="forbidden", reason=type(e).__name__, route="/ask",
                       token_type=credential.typ, application=credential.sub if credential.typ == "application" else None)
            return rejected("FORBIDDEN", 403, started, JSONResponse({"detail": "Forbidden"}, status_code=403, headers=NO_STORE))
        # 5. pipeline (request.received ... response.sent are written there)
        extra = {"context_claim_no": body.context.claim_no} if body.context and body.context.claim_no else {}  # only when the UI sent a hint
        env = await app.state.pipeline.handle(auth, body.question, body.conversation_id, request_id, **extra)
        return JSONResponse(env.model_dump(), headers={**NO_STORE, "X-Answer-Status": getattr(env, "status", "answered")})

    @app.post("/transcribe", include_in_schema=False)
    async def transcribe(request: Request) -> JSONResponse:
        request_id = uuid.uuid4().hex
        token = audit.begin(settings.audit_dir, request_id, salt=settings.log_salt, hash_resources=settings.audit_hash_resources)
        try:
            resp = await _transcribe(request)
        finally:
            audit.end(token)
        resp.headers["X-Request-Id"] = request_id
        return resp

    async def _transcribe(request: Request) -> JSONResponse:
        started = time.monotonic()
        credential = check(request, "/transcribe", ("user", "application"), "ask",
                           on_fail=lambda: audit.emit(None, "request.rejected", outcome="rejected", reason_code="UNAUTHORIZED", http_status=401))
        if credential is None:
            audit.emit(None, "response.sent", outcome="rejected", reason_code="UNAUTHORIZED", route="/transcribe", refused=False,
                       http_status=401, latency_ms=int((time.monotonic() - started) * 1000))
            return unauthorized()
        if not limiter.allow(f"{credential.typ}:{credential.sub}", source_hash(request)):
            audit.emit(settings.audit_dir, "security.alert", kind="rate_limited", route="/transcribe", token_type=credential.typ,
                       application=credential.sub if credential.typ == "application" else None)
            return rejected("RATE_LIMITED", 429, started, JSONResponse({"detail": "Rate limited"}, status_code=429,
                                                                       headers={"Retry-After": "30", **NO_STORE}))
        chunks = bytearray()
        async for chunk in request.stream():
            chunks.extend(chunk)
            if len(chunks) > stt.MAX_AUDIO_BYTES:
                return rejected("REQUEST_TOO_LARGE", 413, started, JSONResponse({"detail": "Audio too large"}, status_code=413, headers=NO_STORE))
        if not chunks:
            return rejected("INVALID_REQUEST", 422, started, JSONResponse({"detail": "Empty audio"}, status_code=422, headers=NO_STORE))
        try:
            res = await run_in_threadpool(stt.transcribe_audio, bytes(chunks), settings.whisper_model)
        except stt.AudioDecodeError:
            return rejected("INVALID_AUDIO", 422, started, JSONResponse({"detail": "Invalid audio"}, status_code=422, headers=NO_STORE))
        except stt.SttUnavailableError:
            return rejected("STT_UNAVAILABLE", 503, started, JSONResponse({"detail": "Speech transcription is not available"}, status_code=503, headers=NO_STORE))
        audit.emit(None, "response.sent", outcome="ok", route="/transcribe", language=res.language, refused=False, http_status=200,
                   latency_ms=int((time.monotonic() - started) * 1000))
        return JSONResponse({"text": res.text, "language": res.language, "language_probability": res.language_probability}, headers=NO_STORE)

    @app.get("/source")
    async def source(request: Request) -> JSONResponse:
        """The passage behind a citation, for the signed-in caller only (same credential and access rules as /ask; no static links to
        files). A read-only GET: `?source=<file, locator>` is a citation label, never data. Anything the caller may not read, or that is
        not a document passage, gets the same 404 (review finding 5). Application tokens, which must name an acting user in a body, are
        refused here; the page signs in as a person."""
        request_id = uuid.uuid4().hex
        token = audit.begin(settings.audit_dir, request_id, salt=settings.log_salt, hash_resources=settings.audit_hash_resources)
        try:
            credential = check(request, "/source", ("user", "application"), "ask")
            if credential is None:
                return unauthorized()
            if not limiter.allow(f"{credential.typ}:{credential.sub}", source_hash(request)):
                return JSONResponse(envelope(replies.RATE_LIMITED).model_dump(), status_code=429, headers={"Retry-After": "30", **NO_STORE})
            label = request.query_params.get("source")
            if not isinstance(label, str) or not label or len(label) > 300:
                return JSONResponse({"detail": "Invalid request"}, status_code=422, headers=NO_STORE)
            try:
                auth = authorisation_from_credential(credential, None)
            except AuthError:
                return unauthorized()
            except (InvalidRole, IdentityMismatch):
                return JSONResponse({"detail": "Forbidden"}, status_code=403, headers=NO_STORE)
            engine = app.state.pipeline.engine
            found = engine.view_source(auth, label) if engine is not None else None
            if found is not None:
                from .validate import scrub_envelope  # the same last-line scrubber as every answer: masked fields never leave in clear
                scrubbed, findings = scrub_envelope(envelope(found["text"]), auth)
                if findings and findings != ["excerpt_dropped"]:
                    found = None
                else:
                    found = {**found, "text": scrubbed.answer}
            audit.note("auth.decision", resource_type="document", outcome="allowed" if found else "denied", allowed=bool(found),
                       reason_code=None if found else "SOURCE_NOT_AVAILABLE")
            if found is None:
                return JSONResponse({"detail": "Source not available"}, status_code=404, headers={**NO_STORE, "X-Request-Id": request_id})
            return JSONResponse(found, headers={**NO_STORE, "X-Request-Id": request_id})
        finally:
            audit.end(token)

    # ---- administrator routes: audit trail, usage, register, logs (T124). Administrator-type token only. -----------
    def admin_route(path: str, name: str, build: Callable[[Request], dict | list]) -> None:
        async def handler(request: Request) -> JSONResponse:
            request_id = uuid.uuid4().hex
            token = audit.begin(settings.audit_dir, request_id, role="administrator", salt=settings.log_salt)
            try:
                cred = check(request, path, ("administrator",), "audit:read")
                endpoint = path
                if cred is None:
                    audit.emit(None, "admin.access", outcome="denied", success=False, endpoint=endpoint, client_hash=source_hash(request))
                    return unauthorized()
                audit.emit(None, "admin.access", outcome="ok", success=True, endpoint=endpoint, actor=cred.sub,
                           client_hash=source_hash(request))
                return JSONResponse(build(request), headers={**NO_STORE, "X-Request-Id": request_id})
            finally:
                audit.end(token)
        handler.__name__ = name
        app.add_api_route(path, handler, methods=["GET"], include_in_schema=False)

    def _limit(request: Request, default: int = 200) -> int:
        try:
            return max(1, min(int(request.query_params.get("limit", default)), 1000))
        except ValueError:
            return default

    def _events(request: Request) -> dict:
        q = request.query_params
        out = []
        for e in audit_chain.read_events(settings.audit_dir, q.get("day")):
            if (q.get("type") and e["type"] != q["type"]) or (q.get("caller_hash") and e.get("caller_hash") != q["caller_hash"]) \
                    or (q.get("request_id") and e.get("request_id") != q["request_id"]):
                continue
            out.append(e)
        return {"events": out[-_limit(request):]}

    def _verify(request: Request) -> dict:
        return alerts.configure(settings).check_chain()

    def _caller(request: Request) -> dict:
        uid = request.query_params.get("user_id", "")
        h = audit.caller_hash(settings.log_salt, uid) if uid else ""
        ids = []
        for e in audit_chain.read_events(settings.audit_dir):
            if h and e.get("caller_hash") == h and e["type"] in ("request.received", "claim.decision") and e["request_id"] not in ids:
                ids.append(e["request_id"])
        return {"caller_hash": h, "requests": ids[-_limit(request):]}

    def _overview(request: Request) -> dict:
        """One read for the administrator home screen. Everything comes from the audit trail and the service's own state: no claim data,
        question text, answer text or personal data (FR-017)."""
        from datetime import datetime
        engine_ready = getattr(app.state.pipeline, "engine", None) is not None
        day = audit_usage.ledger_day()
        us = audit_usage.summarise(settings.audit_dir, day, settings.daily_cap_usd)
        keep = ("requests", "rejected", "answered", "refused", "rules_only_share", "cache_hit_share", "model_calls", "tokens_in", "tokens_out",
                "cost_usd", "cost_reported_usd", "cost_estimated_usd", "cost_per_answer_usd", "fallback_count", "limit_reached_count",
                "cap", "by_route", "by_role", "by_model")
        reg = register.build(settings)
        return {"generated_at": datetime.now(audit_usage.IST).isoformat(timespec="seconds"), "day": day, "as_of_date": settings.as_of_date.isoformat(),
                "health": {"status": "ok" if engine_ready and audit.available(settings.audit_dir) else "degraded", "engine_ready": engine_ready,
                           "audit_writable": audit.available(settings.audit_dir)},
                "usage": {k: us[k] for k in keep},
                "alerts": {"count": len(us["alerts"]), "recent": us["alerts"][-10:][::-1]},
                "chain": alerts.configure(settings).check_chain(),
                "register": {"models": len(reg["models"]), "prompts": len(reg["prompts"]), "fingerprint": reg["config_fingerprint"],
                             "data_version": reg["data_version"], "commit_id": reg["commit_id"]}}

    admin_route("/admin/overview", "admin_overview", _overview)
    admin_route("/logs", "logs", lambda r: {"lines": reqlog.recent_lines(_limit(r))})
    admin_route("/audit/events", "audit_events", _events)
    admin_route("/audit/verify", "audit_verify", _verify)
    admin_route("/audit/usage", "audit_usage", lambda r: audit_usage.summarise(settings.audit_dir, r.query_params.get("day"), settings.daily_cap_usd))
    admin_route("/audit/register", "audit_register", lambda r: register.build(settings))
    admin_route("/audit/caller", "audit_caller", _caller)

    async def request_trail(request_id: str, request: Request) -> JSONResponse:
        rid = uuid.uuid4().hex
        token = audit.begin(settings.audit_dir, rid, role="administrator", salt=settings.log_salt)
        try:
            cred = check(request, "/audit/requests", ("administrator",), "audit:read")
            if cred is None:
                audit.emit(None, "admin.access", outcome="denied", success=False, endpoint="/audit/requests", client_hash=source_hash(request))
                return unauthorized()
            audit.emit(None, "admin.access", outcome="ok", success=True, endpoint="/audit/requests", actor=cred.sub, client_hash=source_hash(request))
            return JSONResponse({"request_id": request_id, "events": audit.trail(settings.audit_dir, request_id)},
                                headers={**NO_STORE, "X-Request-Id": rid})
        finally:
            audit.end(token)

    app.add_api_route("/audit/requests/{request_id}", request_trail, methods=["GET"], include_in_schema=False)

    # ---- the administrator page (T125): static files, no data until an administrator token is entered -------------
    web = Path(__file__).resolve().parents[1] / "web"
    page_csp = {"Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'"}

    @app.get("/admin/audit", response_class=HTMLResponse, include_in_schema=False)
    async def admin_page() -> HTMLResponse:
        return HTMLResponse((web / "audit.html").read_text(encoding="utf-8"), headers={**NO_STORE, **page_csp})

    @app.get("/admin/audit.js", include_in_schema=False)
    async def admin_script() -> Response:
        return Response((web / "audit.js").read_text(encoding="utf-8"), media_type="text/javascript", headers={**NO_STORE, **page_csp})

    return app
