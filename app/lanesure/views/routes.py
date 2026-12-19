"""The /view/* routes (specs/002-role-workspaces, contracts/views-api.md). Read-only. Every route needs a signed USER-type token (administrator
and application tokens get the same 401 as no token), applies the caller's Authorisation, answers a missing or not-permitted resource with the
one neutral 404, is uncacheable, carries X-Request-Id, and is an audit event."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..answers import clean_untrusted
from ..audit import events as audit
from ..auth.tokens import AuthError
from ..security.access import IdentityMismatch, InvalidRole, authorisation_from_credential
from ..tools.garages import status_on
from ..writer import src
from . import claims, summary

NO_STORE = {"Cache-Control": "no-store"}
STAFF = ("claims_executive", "claims_manager")
ALL_USERS = ("customer", "claims_executive", "claims_manager")


def register(app: FastAPI, *, settings, check: Callable, limiter, source_hash: Callable, unauthorized: Callable) -> None:
    def not_available(rid: str) -> JSONResponse:
        return JSONResponse({"detail": "Not available"}, status_code=404, headers={**NO_STORE, "X-Request-Id": rid})

    def route(path: str, roles: tuple[str, ...], build: Callable) -> None:
        async def handler(request: Request) -> JSONResponse:
            rid = uuid.uuid4().hex
            token = audit.begin(settings.audit_dir, rid, salt=settings.log_salt, hash_resources=settings.audit_hash_resources)
            try:
                cred = check(request, path, ("user",), "ask")
                if cred is None:
                    return unauthorized()
                if not limiter.allow(f"{cred.typ}:{cred.sub}", source_hash(request)):
                    return JSONResponse({"detail": "Too many requests"}, status_code=429, headers={"Retry-After": "30", **NO_STORE})
                try:
                    auth = authorisation_from_credential(cred, None)
                except AuthError:
                    return unauthorized()
                except (InvalidRole, IdentityMismatch):
                    return JSONResponse({"detail": "Forbidden"}, status_code=403, headers=NO_STORE)
                audit.update(caller_hash=audit.caller_hash(settings.log_salt, auth.user_id), role=auth.role)
                engine = app.state.pipeline.engine
                if auth.role not in roles or engine is None:
                    audit.note("auth.decision", resource_type="view", outcome="denied", allowed=False, reason_code="VIEW_NOT_ALLOWED_FOR_ROLE")
                    return not_available(rid)
                try:
                    data = build(request, engine, auth, cred)
                except claims.BadParam as e:
                    return JSONResponse({"detail": f"Invalid parameter: {e}"}, status_code=422, headers={**NO_STORE, "X-Request-Id": rid})
                if data is None:
                    return not_available(rid)
                return JSONResponse(data, headers={**NO_STORE, "X-Request-Id": rid})
            finally:
                audit.end(token)
        handler.__name__ = "view_" + path.strip("/").replace("/", "_").replace("{", "").replace("}", "")
        app.add_api_route(path, handler, methods=["GET"], include_in_schema=False)

    as_of = lambda: settings.as_of_date

    def me(request, engine, auth, cred):
        exp = datetime.fromtimestamp(cred.exp, tz=timezone.utc).isoformat() if cred.exp else None
        return {"id": auth.user_id, "role": auth.role, "type": cred.typ, "expires_at": exp}

    def claim_list(request, engine, auth, cred):
        return claims.list_claims(engine, auth, claims.parse_list_params(request.query_params, auth.role), as_of())

    def claim_detail(request, engine, auth, cred):
        return claims.detail(engine, auth, request.path_params["claim_no"].strip().upper(), as_of(), clean_untrusted)

    def portfolio(request, engine, auth, cred):
        return summary.portfolio(engine, auth, as_of())

    def waiting(request, engine, auth, cred):
        params = claims.parse_list_params(request.query_params, auth.role)
        params.update(status="referred", sort="oldest" if request.query_params.get("sort", "oldest") == "oldest" else params["sort"])
        return claims.list_claims(engine, auth, params, as_of())

    def garage(request, engine, auth, cred):
        gid = request.path_params["garage_id"].strip().upper()
        on = request.query_params.get("on")
        try:
            day = date.fromisoformat(on) if on else as_of()
        except ValueError:
            raise claims.BadParam("on")
        st = status_on(engine.t, gid, day)
        if st.get("cashless") is None:
            audit.note("view.read", resource_type="garage", resource_ref=gid, outcome="denied")
            return None
        e = st.get("source") or {}
        audit.note("view.read", resource_type="garage", resource_ref=gid, outcome="ok")
        return {"garage_id": gid, "name": st.get("name"), "cashless": st["cashless"], "basis": st.get("basis"), "on": day.isoformat(),
                "source": src(e["bulletin"], e["locator"]) if e.get("bulletin") else None}

    route("/view/me", ALL_USERS, me)
    route("/view/claims", ALL_USERS, claim_list)
    route("/view/claims/{claim_no}", ALL_USERS, claim_detail)
    route("/view/summary", ("claims_manager",), portfolio)
    route("/view/waiting", ("claims_manager",), waiting)
    route("/view/garages/{garage_id}", STAFF, garage)
