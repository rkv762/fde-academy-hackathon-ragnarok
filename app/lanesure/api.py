"""HTTP layer: POST /ask, the administrator routes /audit/* and /logs, GET /health and a data-free contract page.

Order on /ask (api-security.md section 3): size and content-type limits, then the credential (before the body is
read), then the body, then identity from the credential only (a body `user` that differs is a 403), then the
pipeline. Every credential failure is one identical 401, whatever the cause; the reason code goes to the audit
trail only. Tokens and query strings are never logged.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .audit import events as audit
from .auth.limits import FailureThrottle
from .auth.tokens import AuthError, Credential, TokenVerifier
from .pipeline import Pipeline
from . import replies
from .schemas import AskRequest, envelope
from .security.access import IdentityMismatch, InvalidRole, authorisation_from_credential
from .security.limits import RateLimiter
from .settings import Settings, load_settings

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
    limiter = RateLimiter(settings.rate_limit_per_credential, settings.rate_limit_per_source)
    throttle = FailureThrottle(settings.auth_failure_limit_per_source, settings.auth_failure_limit_per_credential)

    def source_hash(request: Request) -> str:
        host = request.client.host if request.client else "unknown"
        return hmac.new((settings.log_salt or "x").encode(), host.encode(), hashlib.sha256).hexdigest()[:16]

    def check(request: Request, route: str, types: tuple[str, ...], scope: str) -> Credential | None:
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
        except AuthError as e:
            for kind in throttle.failed(src, None):
                audit.emit(settings.audit_dir, "security.alert", kind=f"auth_failures_{kind}", window_s=throttle.window, route=route)
            audit.emit(settings.audit_dir, "credential.check", outcome="denied", reason=e.reason, route=route, source_hash=src)
            return None
        audit.emit(settings.audit_dir, "credential.check", outcome="ok", token_type=cred.typ, route=route, source_hash=src,
                   application=cred.sub if cred.typ == "application" else None,
                   jti_hash=hashlib.sha256(cred.jti.encode()).hexdigest()[:16])
        return cred

    @app.middleware("http")
    async def transport(request: Request, call_next):
        if settings.enforce_https and request.headers.get("x-forwarded-proto", request.url.scheme) != "https":
            return JSONResponse({"detail": "HTTPS required"}, status_code=400, headers={**SECURITY_HEADERS})
        if request.method == "POST":
            length = request.headers.get("content-length")
            if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
                return JSONResponse({"detail": "Request too large"}, status_code=413, headers=SECURITY_HEADERS)
            if request.url.path == "/ask" and "application/json" not in request.headers.get("content-type", ""):
                return JSONResponse({"detail": "Unsupported media type"}, status_code=415, headers=SECURITY_HEADERS)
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

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def contract_page() -> str:
        return ("<!doctype html><title>LaneSure claims assistant</title><h1>LaneSure claims assistant API</h1>"
                "<p>POST /ask needs a signed token. The contract is at <a href='/docs'>/docs</a>.</p>")

    @app.post("/ask")
    async def ask(request: Request) -> JSONResponse:
        # 1. credential, before the body is read
        credential = check(request, "/ask", ("user", "application"), "ask")
        if credential is None:
            return unauthorized()
        # 2. rate limit, counted separately for each credential and each source (a safe reply, not a refusal)
        if not limiter.allow(f"{credential.typ}:{credential.sub}", source_hash(request)):
            audit.emit(settings.audit_dir, "security.alert", kind="rate_limited", route="/ask", token_type=credential.typ,
                       application=credential.sub if credential.typ == "application" else None)
            return JSONResponse(envelope(replies.RATE_LIMITED).model_dump(), status_code=429,
                                headers={"Retry-After": "30", **NO_STORE})
        # 3. body
        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            return JSONResponse({"detail": "Request too large"}, status_code=413, headers=NO_STORE)
        try:
            payload = json.loads(raw)
            if _depth(payload) > MAX_JSON_DEPTH:
                raise ValueError("too deep")
            body = AskRequest.model_validate(payload)
        except (ValueError, ValidationError, RecursionError):
            return JSONResponse({"detail": "Invalid request"}, status_code=422, headers=NO_STORE)
        # 4. identity from the credential only
        try:
            auth = authorisation_from_credential(credential, body.user)
        except AuthError:
            return unauthorized()
        except (InvalidRole, IdentityMismatch) as e:
            audit.emit(settings.audit_dir, "credential.check", outcome="forbidden", reason=type(e).__name__, route="/ask",
                       token_type=credential.typ, application=credential.sub if credential.typ == "application" else None)
            return JSONResponse({"detail": "Forbidden"}, status_code=403, headers=NO_STORE)
        # 5. pipeline
        request_id = uuid.uuid4().hex
        env = await app.state.pipeline.handle(auth, body.question, body.conversation_id, request_id)
        return JSONResponse(env.model_dump(), headers={"X-Request-Id": request_id, **NO_STORE})

    def admin_route(path: str, name: str) -> None:
        async def handler(request: Request) -> JSONResponse:
            cred = check(request, path, ("administrator",), "audit:read")
            if cred is None:
                return unauthorized()
            audit.emit(settings.audit_dir, "admin.access", route=path, administrator=cred.sub)
            return JSONResponse({"events": []}, headers=NO_STORE)  # filled in with the audit views (Phase 8)
        handler.__name__ = name
        app.add_api_route(path, handler, methods=["GET"], include_in_schema=False)

    admin_route("/logs", "logs")
    admin_route("/audit/events", "audit_events")
    admin_route("/audit/verify", "audit_verify")
    admin_route("/audit/usage", "audit_usage")

    return app
