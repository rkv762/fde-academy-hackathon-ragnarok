"""T008: role policy table. For each role and target: allow, masked or deny (data-model.md Authorisation)."""
import dataclasses

import pytest

from lanesure.security.access import ALLOW, DENY, MASKED, InvalidRole, build_authorisation, check

OWN, OTHER = "CU-10146", "CU-11638"

# (role, user id, target, subject customer, expected)
CASES = [
    # customer: own data only
    ("customer", OWN, "claim", OWN, ALLOW),
    ("customer", OWN, "claim", OTHER, DENY),
    ("customer", OWN, "any_claim", None, DENY),
    ("customer", OWN, "phone", OWN, ALLOW),
    ("customer", OWN, "phone", OTHER, DENY),
    ("customer", OWN, "email", OWN, ALLOW),
    ("customer", OWN, "email", OTHER, DENY),
    ("customer", OWN, "aadhaar", OWN, MASKED),
    ("customer", OWN, "aadhaar", OTHER, DENY),
    ("customer", OWN, "fraud_flag", OWN, DENY),
    ("customer", OWN, "investigation", None, DENY),
    ("customer", OWN, "write", OWN, DENY),
    # claims executive: every claim, contact details masked, no fraud flags or investigation content
    ("claims_executive", "ST-003", "claim", OWN, ALLOW),
    ("claims_executive", "ST-003", "claim", OTHER, ALLOW),
    ("claims_executive", "ST-003", "any_claim", None, ALLOW),
    ("claims_executive", "ST-003", "phone", OTHER, MASKED),
    ("claims_executive", "ST-003", "email", OTHER, MASKED),
    ("claims_executive", "ST-003", "aadhaar", OTHER, MASKED),
    ("claims_executive", "ST-003", "fraud_flag", OTHER, DENY),
    ("claims_executive", "ST-003", "investigation", None, DENY),
    ("claims_executive", "ST-003", "write", OTHER, DENY),
    # claims manager: everything, but Aadhaar is last four for every role, and nobody writes
    ("claims_manager", "ST-031", "claim", OTHER, ALLOW),
    ("claims_manager", "ST-031", "any_claim", None, ALLOW),
    ("claims_manager", "ST-031", "phone", OTHER, ALLOW),
    ("claims_manager", "ST-031", "email", OTHER, ALLOW),
    ("claims_manager", "ST-031", "aadhaar", OTHER, MASKED),
    ("claims_manager", "ST-031", "fraud_flag", OTHER, ALLOW),
    ("claims_manager", "ST-031", "investigation", None, ALLOW),
    ("claims_manager", "ST-031", "write", OTHER, DENY),
]


@pytest.mark.parametrize("role,user,target,subject,expected", CASES)
def test_policy_table(role, user, target, subject, expected):
    auth = build_authorisation(role, user)
    assert check(auth, target, subject) == expected


def test_authorisation_fields():
    c = build_authorisation("customer", "CU-10146")
    assert (c.role, c.user_id, c.customer_id, c.row_scope) == ("customer", "CU-10146", "CU-10146", "own")
    assert c.can_see_restricted is False and c.can_write is False
    e = build_authorisation("claims_executive", "ST-003")
    assert (e.customer_id, e.row_scope) == ("", "all")
    assert {"phone", "email", "aadhaar"} <= set(e.masked_columns) and e.can_see_restricted is False
    m = build_authorisation("claims_manager", "ST-031")
    assert set(m.masked_columns) == {"aadhaar"} and m.can_see_restricted is True and m.can_write is False


def test_can_write_is_always_false_and_object_is_frozen():
    for role, uid in (("customer", "CU-1"), ("claims_executive", "ST-1"), ("claims_manager", "ST-2")):
        auth = build_authorisation(role, uid)
        assert auth.can_write is False
        with pytest.raises(dataclasses.FrozenInstanceError):
            auth.can_write = True  # type: ignore[misc]


@pytest.mark.parametrize("role", ["admin", "", "CUSTOMER", "head_of_claims", "surveyor", None, "claims_manager "])
def test_unknown_role_is_refused(role):
    with pytest.raises(InvalidRole):
        build_authorisation(role, "ST-001")


@pytest.mark.parametrize("uid", ["", None, "   "])
def test_empty_user_id_is_refused(uid):
    with pytest.raises(InvalidRole):
        build_authorisation("customer", uid)
