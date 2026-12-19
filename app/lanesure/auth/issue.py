"""Administrator tool for tokens (T081). Run on the administrator's machine, never on the service.

  python -m lanesure.auth.issue gen-key --out ~/secrets/lanesure_ed25519.pem --kid k1
  python -m lanesure.auth.issue token --key ~/secrets/lanesure_ed25519.pem --kid k1 --type user --sub CU-10146 --role customer --ttl SECONDS
  python -m lanesure.auth.issue token ... --type application --sub scorer --act-roles customer,claims_executive --act-ids CU-10146,ST-003
  python -m lanesure.auth.issue personas --key ~/secrets/lanesure_ed25519.pem --kid k1 --out ~/secrets/personas.json --ttl SECONDS --spec "Customer:user:CU-10146:customer" --spec "Admin:administrator:admin-1"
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


def parse_persona_spec(spec: str) -> dict:
    """Parse 'label:type:sub[:role_or_roles[:act_ids]]' for the personas bundle command."""
    parts = [p.strip() for p in spec.split(":")]
    if len(parts) < 3 or not parts[0] or not parts[2]:
        raise ValueError(f"invalid persona spec: {spec!r}")
    label, typ, sub = parts[0], parts[1], parts[2]
    if typ == "user":
        if len(parts) < 4 or not parts[3]:
            raise ValueError(f"user persona needs a role: {spec!r}")
        return {"label": label, "typ": typ, "sub": sub, "role": parts[3]}
    if typ == "administrator":
        return {"label": label, "typ": typ, "sub": sub}
    if typ == "application":
        if len(parts) < 4 or not parts[3]:
            raise ValueError(f"application persona needs act_roles: {spec!r}")
        act_roles = [r.strip() for r in parts[3].split(",") if r.strip()]
        act_ids = [i.strip() for i in parts[4].split(",") if i.strip()] if len(parts) >= 5 and parts[4] else None
        return {"label": label, "typ": typ, "sub": sub, "act_roles": act_roles, "act_ids": act_ids}
    raise ValueError(f"unknown persona type {typ!r} in spec: {spec!r}")


def write_personas_bundle(private_pem: str, kid: str, out_path: Path, specs: list[str], *, issuer: str, audience: str,
                          ttl: int, max_lifetime: dict[str, int | None] | None = None, now: int | None = None) -> list[str]:
    """Issue a flat {label: jwt} JSON file (mode 600) outside the repository; returns labels only (never tokens)."""
    _outside_repo(out_path)
    out = out_path.expanduser()
    bundle: dict[str, str] = {}
    for raw in specs:
        p = parse_persona_spec(raw)
        if p["label"] in bundle:
            raise ValueError(f"duplicate persona label: {p['label']!r}")
        cap = (max_lifetime or {}).get(p["typ"])
        if cap is not None and ttl > cap:
            raise ValueError(f"lifetime above the configured maximum for {p['typ']} tokens")
        bundle[p["label"]] = issue_token(
            private_pem, kid, typ=p["typ"], sub=p["sub"], issuer=issuer, audience=audience, ttl=ttl,
            role=p.get("role"), act_roles=p.get("act_roles"), act_ids=p.get("act_ids"), now=now,
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(bundle, indent=2) + "\n")
    os.replace(tmp, out)
    os.chmod(out, 0o600)
    return list(bundle.keys())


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
    p = sub.add_parser("personas")
    p.add_argument("--key", required=True); p.add_argument("--kid", required=True)
    p.add_argument("--out", required=True); p.add_argument("--ttl", type=int, required=True)
    p.add_argument("--spec", action="append", required=True, help="label:type:sub[:role_or_roles[:act_ids]]")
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
    elif a.cmd == "personas":
        _outside_repo(Path(a.key))
        labels = write_personas_bundle(
            Path(a.key).expanduser().read_text(), a.kid, Path(a.out), a.spec,
            issuer=s.auth_issuer, audience=s.auth_audience, ttl=a.ttl, max_lifetime=s.token_max_lifetime,
        )
        print(f"wrote {len(labels)} personas to {Path(a.out).expanduser()}: {', '.join(labels)}")
    else:
        add_revocation(Path(a.file), jti=a.jti, app=a.app, kid=a.kid)


if __name__ == "__main__":
    main()
