"""Credential model and token verification (api-security.md).

T079 completes verification (pinned algorithms, keys by id, issuer, audience, expiry, type, scope, lifetime cap).
Until then the module fails closed: no token is ever accepted.
"""
from __future__ import annotations

from dataclasses import dataclass, field


class AuthError(Exception):
    """Any credential failure. The API turns every cause into one identical 401."""


@dataclass(frozen=True)
class Credential:
    """The verified claims of a signed token (data-model.md section 3.5)."""

    sub: str
    typ: str  # user | application | administrator
    role: str | None = None  # user tokens only
    jti: str = ""
    scope: str = "ask"  # ask | audit:read
    act_for: dict = field(default_factory=dict)  # application tokens only: allowed roles and user ids
    iss: str = ""
    aud: str = ""
    kid: str = ""


def verify_token(authorization: str | None, **_kwargs) -> Credential:  # replaced by T079
    raise AuthError("token verification is not configured")
