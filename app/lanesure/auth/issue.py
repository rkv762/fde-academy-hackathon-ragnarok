"""Administrator tool for tokens (T081). Run on the administrator's machine, never on the service.

  python -m lanesure.auth.issue gen-key --out ~/secrets/lanesure_ed25519.pem --kid k1
  python -m lanesure.auth.issue token --key ~/secrets/lanesure_ed25519.pem --kid k1 --type user --sub CU-10146 --role customer --ttl SECONDS
  python -m lanesure.auth.issue token ... --type application --sub scorer --act-roles customer,claims_executive --act-ids CU-10146,ST-003
  python -m lanesure.auth.issue revoke --file revoked.json --jti ID | --app NAME | --kid KID

The private key is read from a path outside the repository and is never written into it. A token is printed once and is
never stored. Lifetime (--ttl) has no default: it is a team decision, and is capped by TOKEN_MAX_LIFETIME_* when set.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ..settings import REPO_ROOT
from .tokens import ROLES, SCOPES


def _outside_repo(path: Path) -> None:
    p = path.expanduser().resolve()
    if REPO_ROOT.resolve() in (p, *p.parents):
        sys.exit("refused: the private key must live outside the repository")


def generate_keypair() -> tuple[str, str]:
    key = Ed25519PrivateKey.generate()
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return priv, pub


def issue_token(private_pem: str, kid: str, *, typ: str, sub: str, issuer: str, audience: str, ttl: int, role: str | None = None,
                act_roles: list[str] | None = None, act_ids: list[str] | None = None, now: int | None = None,
                nbf_offset: int = 0, jti: str | None = None) -> str:
    now = int(time.time()) if now is None else now
    claims = {"iss": issuer, "aud": audience, "sub": sub, "typ": typ, "scope": SCOPES[typ], "jti": jti or uuid.uuid4().hex,
              "iat": now, "nbf": now + nbf_offset, "exp": now + ttl}
    if typ == "user":
        if role not in ROLES:
            raise ValueError("a user token needs a role from the closed list")
        claims["role"] = role
    if typ == "application":
        if not act_roles or any(r not in ROLES for r in act_roles):
            raise ValueError("an application token needs act_for roles from the closed list")
        claims["act_for"] = {"roles": act_roles, **({"ids": act_ids} if act_ids else {})}
    return jwt.encode(claims, private_pem, algorithm="EdDSA", headers={"kid": kid})


def add_revocation(path: Path, *, jti: str | None = None, app: str | None = None, kid: str | None = None) -> None:
    data = {"jti": [], "applications": [], "kids": []}
    if path.exists():
        data.update(json.loads(path.read_text(encoding="utf-8")))
    for key, val in (("jti", jti), ("applications", app), ("kids", kid)):
        if val and val not in data[key]:
            data[key].append(val)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="lanesure.auth.issue")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen-key"); g.add_argument("--out", required=True); g.add_argument("--kid", required=True)
    t = sub.add_parser("token")
    t.add_argument("--key", required=True); t.add_argument("--kid", required=True)
    t.add_argument("--type", required=True, choices=["user", "application", "administrator"])
    t.add_argument("--sub", required=True); t.add_argument("--role"); t.add_argument("--ttl", type=int, required=True)
    t.add_argument("--act-roles"); t.add_argument("--act-ids")
    r = sub.add_parser("revoke"); r.add_argument("--file", required=True)
    r.add_argument("--jti"); r.add_argument("--app"); r.add_argument("--kid")
    a = ap.parse_args(argv)
    from ..settings import load_settings
    s = load_settings()
    if a.cmd == "gen-key":
        out = Path(a.out); _outside_repo(out)
        priv, pub = generate_keypair()
        out.expanduser().write_text(priv); os.chmod(out.expanduser(), 0o600)
        print(json.dumps({a.kid: pub}))  # the value for AUTH_PUBLIC_KEYS
    elif a.cmd == "token":
        _outside_repo(Path(a.key))
        cap = s.token_max_lifetime.get(a.type)
        if cap is not None and a.ttl > cap:
            sys.exit(f"refused: lifetime above the configured maximum for {a.type} tokens")
        print(issue_token(Path(a.key).expanduser().read_text(), a.kid, typ=a.type, sub=a.sub, issuer=s.auth_issuer,
                          audience=s.auth_audience, ttl=a.ttl, role=a.role,
                          act_roles=a.act_roles.split(",") if a.act_roles else None,
                          act_ids=a.act_ids.split(",") if a.act_ids else None))
    else:
        add_revocation(Path(a.file), jti=a.jti, app=a.app, kid=a.kid)


if __name__ == "__main__":
    main()
