"""Role policy and the Authorisation object (data-model.md section 3.1; spec FR-011 to FR-016).

Built once per request from the verified credential, before any tool runs. Frozen: nothing can widen it later.
`can_write` is always false; no role may approve or change anything.
"""
from __future__ import annotations

from dataclasses import dataclass

ALLOW, MASKED, DENY = "allow", "masked", "deny"
ROLES = ("customer", "claims_executive", "claims_manager")


class InvalidRole(Exception):
    """Unknown role or unusable id (reason code ROLE_INVALID)."""


@dataclass(frozen=True)
class Authorisation:
    role: str
    user_id: str
    customer_id: str  # customers: their own id; staff: empty
    row_scope: str  # "own" or "all"
    masked_columns: frozenset[str]
    can_see_restricted: bool
    can_write: bool = False


def build_authorisation(role: str | None, user_id: str | None) -> Authorisation:
    if not isinstance(role, str) or role not in ROLES:
        raise InvalidRole("role")
    if not isinstance(user_id, str) or not user_id.strip():
        raise InvalidRole("user id")
    uid = user_id.strip()
    if role == "customer":
        return Authorisation(role, uid, uid, "own", frozenset({"aadhaar"}), False)
    if role == "claims_executive":
        return Authorisation(role, uid, "", "all", frozenset({"phone", "email", "aadhaar"}), False)
    return Authorisation(role, uid, "", "all", frozenset({"aadhaar"}), True)


def check(auth: Authorisation, target: str, subject_customer_id: str | None = None) -> str:
    """Decide allow, masked or deny for a role and a target. The table the tests assert (T008).

    Targets: claim, any_claim, phone, email, aadhaar, fraud_flag, investigation, write.
    `subject_customer_id` is the owner of the record asked about.
    """
    if target == "write" or auth.can_write:
        return DENY
    own = bool(auth.customer_id) and subject_customer_id == auth.customer_id
    if auth.row_scope == "own":  # customer
        if target == "any_claim":
            return DENY
        if target in ("claim", "phone", "email"):
            return ALLOW if own else DENY
        if target == "aadhaar":
            return MASKED if own else DENY
        return DENY  # fraud_flag, investigation, anything unknown
    # staff
    if target in ("claim", "any_claim"):
        return ALLOW
    if target in ("phone", "email"):
        return MASKED if target in auth.masked_columns else ALLOW
    if target == "aadhaar":
        return MASKED
    if target in ("fraud_flag", "investigation"):
        return ALLOW if auth.can_see_restricted else DENY
    return DENY


class IdentityMismatch(Exception):
    """The body names a user or role that differs from the verified credential (HTTP 403)."""


def authorisation_from_credential(cred, body_user=None) -> Authorisation:
    """Build the Authorisation from the verified credential only (spec FR-001, FR-042).

    Identity and role come from the token. A `user` object in the body is only checked against it: any field that
    differs is a 403. Application tokens (an allow-list of users they may act for) are completed in task T083.
    """
    from ..auth.tokens import AuthError

    typ = getattr(cred, "typ", None)
    if typ == "user":
        auth = build_authorisation(cred.role, cred.sub)  # InvalidRole for an unknown role or empty id
        if body_user is not None:
            if body_user.id is not None and body_user.id != auth.user_id:
                raise IdentityMismatch("id")
            if body_user.role is not None and body_user.role != auth.role:
                raise IdentityMismatch("role")
        return auth
    if typ == "application":
        # an application may act only for the roles and ids on its allow-list; it must say whom it acts for
        if body_user is None or not body_user.id or not body_user.role:
            raise IdentityMismatch("acting user missing")
        roles, ids = cred.act_for.get("roles") or [], cred.act_for.get("ids")
        if body_user.role not in roles or (ids is not None and body_user.id not in ids):
            raise IdentityMismatch("outside allow-list")
        return build_authorisation(body_user.role, body_user.id)
    raise AuthError("this route takes a user or application credential")
