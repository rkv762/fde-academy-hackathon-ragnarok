"""Local credential store for optional ID + password sign-in (`POST /auth/login`).

Passwords are stored ONLY outside the repository as salted scrypt hashes (never plaintext, never in git).
The running service enables password login only when `AUTH_LOGIN_ENABLED=true` along with `CREDENTIALS_FILE`,
`AUTH_SIGNING_KEY_FILE` and `AUTH_SIGNING_KID`. When disabled (the default), no login route is exposed.

CLI (run from `app/`):
  python -m lanesure.auth.credentials set-user --file ~/lanesure-secrets/users.json --id CU-10020 --type user --role customer
  python -m lanesure.auth.credentials set-user --file ~/lanesure-secrets/users.json --id admin --type administrator
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
from pathlib import Path

from ..settings import REPO_ROOT
from .tokens import ROLES, TYPES

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
MAX_PASSWORD_CHARS = 256
MAX_USER_ID_CHARS = 64


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    if not password or len(password) > MAX_PASSWORD_CHARS:
        raise ValueError("password must be 1 to 256 characters")
    salt = secrets.token_bytes(16) if salt is None else salt
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64e(salt)}${_b64e(derived)}"


def verify_password(password: str, encoded: str) -> bool:
    if not isinstance(password, str) or not password or len(password) > MAX_PASSWORD_CHARS:
        return False
    try:
        scheme, n_s, r_s, p_s, salt_s, digest_s = encoded.split("$")
        if scheme != "scrypt":
            return False
        n, r, p = int(n_s), int(r_s), int(p_s)
        salt = _b64d(salt_s)
        expected = _b64d(digest_s)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# Used on unknown user IDs so response timing stays uniform (reduces user enumeration).
_DUMMY_HASH = hash_password(secrets.token_urlsafe(18))


def _outside_repo(path: Path) -> None:
    p = path.expanduser().resolve()
    if REPO_ROOT.resolve() in (p, *p.parents):
        raise ValueError("refused: the credentials file must live outside the repository")


class CredentialStore:
    """File-backed user credential store reloaded automatically when the file changes."""

    def __init__(self, path: str | Path | None):
        self.path = Path(path).expanduser() if path else None
        self._mtime: float | None = None
        self._users: dict[str, dict] = {}

    def _reload(self) -> None:
        if self.path is None or not self.path.exists():
            self._users = {}
            self._mtime = None
            return
        try:
            mtime = self.path.stat().st_mtime
            if self._mtime == mtime:
                return
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            users = raw.get("users") if isinstance(raw, dict) else None
            self._users = users if isinstance(users, dict) else {}
            self._mtime = mtime
        except (OSError, ValueError):
            self._users = {}

    def is_disabled(self, user_id: str) -> bool:
        """True when the account is on file and marked inactive: its existing tokens stop working at once (UAT-30). An id that is not
        in this file (a token issued offline, not through sign-in) is not this store's to disable."""
        self._reload()
        rec = self._users.get(user_id.strip()) if isinstance(user_id, str) else None
        return isinstance(rec, dict) and rec.get("active", True) is False

    def authenticate(self, user_id: str, password: str) -> dict | None:
        if not isinstance(user_id, str) or not isinstance(password, str):
            verify_password("invalid", _DUMMY_HASH)
            return None
        uid = user_id.strip()
        if not uid or len(uid) > MAX_USER_ID_CHARS or not password or len(password) > MAX_PASSWORD_CHARS:
            verify_password("invalid", _DUMMY_HASH)
            return None
        self._reload()
        rec = self._users.get(uid)
        if not isinstance(rec, dict) or rec.get("active", True) is False:
            verify_password(password, _DUMMY_HASH)
            return None
        pw_hash = rec.get("password_hash")
        if not isinstance(pw_hash, str) or not verify_password(password, pw_hash):
            return None
        typ = rec.get("typ", "user")
        if typ not in TYPES or typ == "application":
            return None
        role = rec.get("role")
        if typ == "user" and role not in ROLES:
            return None
        return {"sub": uid, "typ": typ, "role": role if typ == "user" else None}


def set_user(path: Path, *, user_id: str, password: str, typ: str = "user", role: str | None = None, active: bool = True) -> None:
    _outside_repo(path)
    uid = user_id.strip()
    if not uid or len(uid) > MAX_USER_ID_CHARS:
        raise ValueError("invalid user id")
    if typ not in ("user", "administrator"):
        raise ValueError("typ must be 'user' or 'administrator'")
    if typ == "user" and role not in ROLES:
        raise ValueError(f"user role must be one of: {', '.join(ROLES)}")
    target = path.expanduser()
    data: dict = {"users": {}}
    if target.exists():
        loaded = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(loaded, dict) and isinstance(loaded.get("users"), dict):
            data["users"] = dict(loaded["users"])
    entry: dict = {"password_hash": hash_password(password), "typ": typ, "active": bool(active)}
    if typ == "user":
        entry["role"] = role
    data["users"][uid] = entry
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, target)
    os.chmod(target, 0o600)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Manage local LaneSure login credentials (outside the repo).")
    sub = p.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("set-user", help="Create or update a user password hash")
    u.add_argument("--file", required=True, type=Path)
    u.add_argument("--id", required=True, dest="user_id")
    u.add_argument("--type", choices=("user", "administrator"), default="user")
    u.add_argument("--role", choices=ROLES)
    u.add_argument("--password-stdin", action="store_true")
    u.add_argument("--inactive", action="store_true")
    args = p.parse_args(argv)
    if args.password_stdin:
        pw = sys.stdin.read().rstrip("\r\n")
    else:
        pw = getpass.getpass(f"Password for {args.user_id}: ")
    set_user(args.file, user_id=args.user_id, password=pw, typ=args.type, role=args.role, active=not args.inactive)
    print(f"updated {args.user_id} in {args.file}")


if __name__ == "__main__":
    main()
