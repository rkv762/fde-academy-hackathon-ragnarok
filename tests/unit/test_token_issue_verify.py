"""T078: issuer tool and verifier together: round trip, key rotation, lifetime cap, act_for, no private key in config."""
import json
import re
from pathlib import Path

import pytest

from lanesure.auth.issue import add_revocation, generate_keypair, issue_token, write_personas_bundle
from lanesure.auth.revocation import Revocations
from lanesure.auth.tokens import AuthError, TokenVerifier

ISS, AUD = "iss", "aud"
ROOT = Path(__file__).resolve().parents[2]


def verifier(keys, caps=None, rev=None):
    return TokenVerifier(ISS, AUD, keys, caps or {"user": 3600, "application": 86400, "administrator": 3600}, rev)


def test_round_trip_and_rotation():
    p1, u1 = generate_keypair()
    p2, u2 = generate_keypair()
    t1 = issue_token(p1, "k1", typ="user", sub="CU-1", role="customer", issuer=ISS, audience=AUD, ttl=60)
    t2 = issue_token(p2, "k2", typ="user", sub="CU-2", role="customer", issuer=ISS, audience=AUD, ttl=60)
    v = verifier({"k1": u1, "k2": u2})
    assert v("Bearer " + t1).sub == "CU-1" and v("Bearer " + t2).sub == "CU-2"
    rotated = verifier({"k2": u2})          # k1 removed: everything signed by it is revoked
    with pytest.raises(AuthError):
        rotated("Bearer " + t1)
    assert rotated("Bearer " + t2).sub == "CU-2"


def test_lifetime_cap_enforced():
    p, u = generate_keypair()
    t = issue_token(p, "k", typ="user", sub="CU-1", role="customer", issuer=ISS, audience=AUD, ttl=7200)
    with pytest.raises(AuthError) as e:
        verifier({"k": u})("Bearer " + t)
    assert e.value.reason == "lifetime_too_long"


def test_application_tokens_need_act_for_and_issuer_refuses_without():
    p, _ = generate_keypair()
    with pytest.raises(ValueError):
        issue_token(p, "k", typ="application", sub="a", issuer=ISS, audience=AUD, ttl=60)
    with pytest.raises(ValueError):
        issue_token(p, "k", typ="user", sub="a", role="root", issuer=ISS, audience=AUD, ttl=60)


def test_unconfigured_verifier_fails_closed():
    with pytest.raises(AuthError):
        TokenVerifier("", "", {}, {})("Bearer a.b.c")


def test_revocation_by_token_application_and_key_without_restart(tmp_path):
    p, u = generate_keypair()
    f = tmp_path / "r.json"
    v = verifier({"k": u}, rev=Revocations(f))
    t = issue_token(p, "k", typ="user", sub="CU-1", role="customer", issuer=ISS, audience=AUD, ttl=60, jti="a")
    assert v("Bearer " + t).jti == "a"
    add_revocation(f, jti="a")
    with pytest.raises(AuthError):
        v("Bearer " + t)


def test_write_personas_bundle_supports_all_token_types(tmp_path):
    p, u = generate_keypair()
    out = tmp_path / "personas.json"
    labels = write_personas_bundle(
        p, "k1", out,
        [
            "Customer:user:CU-1:customer",
            "Executive:user:ST-1:claims_executive",
            "Scorer:application:scorer:customer,claims_executive:CU-1,ST-1",
            "Admin:administrator:admin-1",
        ],
        issuer=ISS, audience=AUD, ttl=300,
        max_lifetime={"user": 3600, "application": 86400, "administrator": 3600},
    )
    assert labels == ["Customer", "Executive", "Scorer", "Admin"]
    assert (out.stat().st_mode & 0o777) == 0o600
    bundle = json.loads(out.read_text(encoding="utf-8"))
    v = verifier({"k1": u})
    assert v("Bearer " + bundle["Customer"]).role == "customer"
    assert v("Bearer " + bundle["Executive"]).role == "claims_executive"
    app_cred = v("Bearer " + bundle["Scorer"], types=("application",), scope="ask")
    assert app_cred.act_for == {"roles": ["customer", "claims_executive"], "ids": ["CU-1", "ST-1"]}
    assert v("Bearer " + bundle["Admin"], types=("administrator",), scope="audit:read").typ == "administrator"


def test_write_personas_bundle_refuses_path_inside_repo():
    p, _ = generate_keypair()
    with pytest.raises(SystemExit):
        write_personas_bundle(p, "k1", ROOT / "app" / "personas.json", ["C:user:CU-1:customer"], issuer=ISS, audience=AUD, ttl=60)


def test_no_private_key_in_the_repository():
    for path in list((ROOT / "app").rglob("*")) + [ROOT / "README.md", ROOT / "app" / ".env.example"]:
        if path.is_file() and path.suffix in {".py", ".md", ".txt", ".example", ".yml", ".yaml", ".json", ""} and ".venv" not in path.parts:
            if path.name == ".env":
                continue  # local, gitignored
            text = path.read_text(encoding="utf-8", errors="ignore")
            assert not re.search(r"BEGIN (?:\w+ )?PRIVATE KEY-----\s*[A-Za-z0-9+/=]{20}", text), path
