"""HTTP layer: POST /ask and GET /health (more routes are added by the story phases).

Order on /ask (api-security.md): credential check first, before the body is read; then the body; then identity
from the credential only (a body `user` that differs is a 403); then the pipeline. Every credential failure is
one identical 401, whatever the cause.
"""
from __future__ import annotations

import json
import uuid
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from .auth.tokens import AuthError, verify_token
from .pipeline import Pipeline
from .schemas import AskRequest
from .security.access import IdentityMismatch, InvalidRole, authorisation_from_credential
from .settings import Settings, load_settings

Verifier = Callable[..., object]

_UNAUTHORIZED_BODY = {"detail": "Unauthorized"}
NO_STORE = {"Cache-Control": "no-store"}


def unauthorized() -> JSONResponse:
    return JSONResponse(_UNAUTHORIZED_BODY, status_code=401, headers={"WWW-Authenticate": "Bearer", **NO_STORE})


def create_app(verifier: Verifier | None = None, settings: Settings | None = None, pipeline: Pipeline | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="LaneSure claims assistant", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.verify = verifier or verify_token
    app.state.pipeline = pipeline or Pipeline(settings)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "index_built": (settings.index_dir / "manifest.json").exists()}

    @app.post("/ask")
    async def ask(request: Request) -> JSONResponse:
        # 1. credential, before the body is read
        try:
            credential = app.state.verify(request.headers.get("authorization"))
        except AuthError:
            return unauthorized()
        # 2. body
        raw = await request.body()
        try:
            payload = json.loads(raw)
            body = AskRequest.model_validate(payload)
        except (ValueError, ValidationError):
            return JSONResponse({"detail": "Invalid request"}, status_code=422, headers=NO_STORE)
        # 3. identity from the credential only
        try:
            auth = authorisation_from_credential(credential, body.user)
        except AuthError:
            return unauthorized()
        except (InvalidRole, IdentityMismatch):
            return JSONResponse({"detail": "Forbidden"}, status_code=403, headers=NO_STORE)
        # 4. pipeline
        request_id = uuid.uuid4().hex
        env = await app.state.pipeline.handle(auth, body.question, body.conversation_id, request_id)
        return JSONResponse(env.model_dump(), headers={"X-Request-Id": request_id, **NO_STORE})

    return app
