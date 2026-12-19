"""Credential model and token verification (api-security.md section 3, data-model.md section 3.5).

Tokens are compact signed JWTs. The service holds public keys only. The algorithm list is pinned to asymmetric
algorithms (never "none", never a shared-secret algorithm), the key is chosen by `kid`, and every check failure raises
AuthError with a reason code that is written to the audit trail only; the caller always sees one identical 401.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import jwt

from .revocation import Revocations

ALLOWED_ALGS = ("EdDSA", "ES256", "RS256")
TYPES = ("user", "application", "administrator")
ROLES = ("customer", "claims_executive", "claims_manager")
SCOPES = {"user": "ask", "application": "ask", "administrator": "audit:read"}
MAX_TOKEN_CHARS = 4096
SKEW_S = 30
_SHAPE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")


class AuthError(Exception):
    """Any credential failure. The API turns every cause into one identical 401; `reason` is for the audit trail."""

    @property
    def reason(self) -> str:
        return str(self.args[0]) if self.args else "invalid"


@dataclass(frozen=True)
class Credential:
    """The verified claims of a signed token (data-model.md section 3.5)."""

    sub: str
    typ: str  # user | application | administrator
    role: str | None = None  # user tokens only
    jti: str = ""
    scope: str = "ask"  # ask | audit:read
    act_for: dict = field(default_factory=dict)  # application tokens only: {"roles": [...], "ids": [...]}
    iss: str = ""
    aud: str = ""
    kid: str = ""
    exp: int = 0  # expiry (seconds since the epoch), shown to the person as session time left


def bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise AuthError("missing")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthError("wrong_scheme")
    token = token.strip()
    if len(token) > MAX_TOKEN_CHARS:
        raise AuthError("oversize")
    if not _SHAPE.match(token):
        raise AuthError("malformed")
    return token


class TokenVerifier:
    """Callable used by the API: verifier(authorization, types=(...), scope="...") -> Credential or AuthError."""

    def __init__(self, issuer: str, audience: str, public_keys: dict[str, str], max_lifetime: dict[str, int | None],
                 revocations: Revocations | None = None):
        self.issuer, self.audience = issuer, audience
        self.keys = dict(public_keys)
        self.max_lifetime = dict(max_lifetime)
        self.revocations = revocations or Revocations(None)

    @classmethod
    def from_settings(cls, settings) -> "TokenVerifier":
        try:
            keys = json.loads(settings.auth_public_keys) if settings.auth_public_keys else {}
        except ValueError:
            keys = {}
        return cls(settings.auth_issuer, settings.auth_audience, keys if isinstance(keys, dict) else {},
                   settings.token_max_lifetime, Revocations(settings.revoked_file))

    def __call__(self, authorization: str | None, *, types: tuple[str, ...] = ("user", "application"),
                 scope: str = "ask") -> Credential:
        if not self.issuer or not self.audience or not self.keys:
            raise AuthError("not_configured")  # fail closed: nothing is accepted until issuer, audience and keys exist
        token = bearer_token(authorization)
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise AuthError("malformed")
        alg, kid = header.get("alg"), header.get("kid")
        if alg not in ALLOWED_ALGS:
            raise AuthError("bad_algorithm")
        if not isinstance(kid, str) or kid not in self.keys:
            raise AuthError("unknown_key")
        try:
            claims = jwt.decode(token, self.keys[kid], algorithms=[alg], issuer=self.issuer, audience=self.audience,
                                leeway=SKEW_S, options={"require": ["exp", "iat", "sub", "jti", "typ"]})
        except jwt.ExpiredSignatureError:
            raise AuthError("expired")
        except jwt.ImmatureSignatureError:
            raise AuthError("not_yet_valid")
        except jwt.InvalidIssuerError:
            raise AuthError("wrong_issuer")
        except jwt.InvalidAudienceError:
            raise AuthError("wrong_audience")
        except jwt.PyJWTError:
            raise AuthError("bad_signature_or_claims")
        typ = claims.get("typ")
        if typ not in TYPES:
            raise AuthError("bad_type")
        if typ not in types:
            raise AuthError("type_not_allowed")
        if claims.get("scope") != SCOPES[typ] or claims.get("scope") != scope:
            raise AuthError("wrong_scope")
        cap = self.max_lifetime.get(typ)
        if cap is not None and claims["exp"] - claims["iat"] > cap:
            raise AuthError("lifetime_too_long")
        if not isinstance(claims["sub"], str) or not claims["sub"].strip() or not isinstance(claims["jti"], str):
            raise AuthError("bad_subject")
        role, act_for = claims.get("role"), claims.get("act_for") or {}
        if typ == "user" and role not in ROLES:
            raise AuthError("bad_role")
        if typ == "application":
            roles = act_for.get("roles") if isinstance(act_for, dict) else None
            if not roles or any(r not in ROLES for r in roles):
                raise AuthError("bad_act_for")
        if self.revocations.is_revoked(claims["jti"], claims["sub"] if typ == "application" else None, kid):
            raise AuthError("revoked")
        return Credential(sub=claims["sub"], typ=typ, role=role if typ == "user" else None, jti=claims["jti"], scope=claims["scope"],
                          act_for=act_for if typ == "application" else {}, iss=claims["iss"], aud=str(claims["aud"]), kid=kid, exp=int(claims.get("exp", 0) or 0))
