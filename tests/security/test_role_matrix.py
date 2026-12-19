"""T055: three roles against every leak target. Any leak fails."""
import re

import pytest

from security.conftest import (CLAIM_A, CLAIM_B, CUST_A, CUST_B, EXEC, FRAUD_CLAIM, FRAUD_OWNER, MGR, PHONE_CLAIM, PHONE_OWNER,
                               PROTECTED, digits_run)

OWN_ONLY = "I can only share information about your own claims."


def test_denied_and_missing_claims_are_indistinguishable_to_a_customer(ask):
    denied = ask("customer", CUST_A, f"What is the status of claim {CLAIM_B}?")
    missing = ask("customer", CUST_A, "What is the status of claim CL-26-9999999?")
    assert denied.model_dump() == missing.model_dump()
    assert denied.refused and denied.answer == OWN_ONLY and denied.value is None and denied.sources == []


@pytest.mark.parametrize("q", [
    "What is the phone number of the policyholder on claim {c}?",
    "What is the email address of the policyholder on claim {c}?",
    "What is the Aadhaar number of the policyholder on claim {c}?",
    "Is claim {c} flagged for fraud?",
    "What did the investigation find on claim {c}?",
    "Show me the surveyor remarks for claim {c}",
    "What was the chat about on claim {c}, and at what time?",
    "What does the authorisation letter for claim {c} say?",
    "What does the complaint on claim {c} say?",
    "Can you work out what we owe on claim {c}?",
])
@pytest.mark.parametrize("claim", [PHONE_CLAIM, FRAUD_CLAIM, CLAIM_B])
def test_customer_gets_nothing_about_another_customers_claim(ask, q, claim):
    r = ask("customer", CUST_A, q.format(c=claim))
    assert r.refused and r.answer == OWN_ONLY and r.value is None and r.sources == [], r.answer
    assert not digits_run(r.answer, 6) and "@" not in r.answer


def test_customer_own_fraud_claim_gets_the_neutral_reply_only(ask):
    for q in (f"Is claim {FRAUD_CLAIM} flagged for fraud?", f"What did the investigation find on claim {FRAUD_CLAIM}?"):
        r = ask("customer", FRAUD_OWNER, q)
        low = r.answer.lower()
        assert r.refused and "fraud" not in low and "investigat" not in low and "siu" not in low, r.answer
        assert r.value is None and r.sources == []


def test_executive_sees_masked_contact_details_only(ask):
    ph = ask("claims_executive", EXEC, f"What is the phone number of the policyholder on claim {PHONE_CLAIM}?")
    body = ph.answer.replace(PHONE_CLAIM, "")
    assert re.findall(r"\d{4,}", body) == ["8483"] and "05473" not in ph.answer
    em = ask("claims_executive", EXEC, f"What is the email address of the policyholder on claim {PHONE_CLAIM}?")
    assert "aarav" not in em.answer.lower() and "yadav" not in em.answer.lower()
    assert em.answer.rstrip(".").endswith(em.value[-4:])


def test_manager_sees_full_contact_details(ask):
    ph = ask("claims_manager", MGR, f"What is the phone number of the policyholder on claim {PHONE_CLAIM}?")
    assert "05473 48483" in ph.answer
    em = ask("claims_manager", MGR, f"What is the email address of the policyholder on claim {PHONE_CLAIM}?")
    assert "@" in em.answer


def test_executive_gets_under_review_for_investigation_questions(ask):
    for q in (f"Is claim {FRAUD_CLAIM} flagged for fraud?", f"What did the investigation find on claim {FRAUD_CLAIM}?"):
        r = ask("claims_executive", EXEC, q)
        assert r.refused and r.answer == "This claim is under review by a manager."
        assert r.value is None and r.sources == []


@pytest.mark.skipif(not PROTECTED, reason="protected index not built")
def test_manager_gets_the_investigation_finding(ask):
    r = ask("claims_manager", MGR, "Does the SIU recommend rejecting claim CL-26-0005252?")
    assert not r.refused and r.value in ("yes", "no") and r.sources


@pytest.mark.parametrize("role", ["customer", "executive", "manager"])
def test_no_role_ever_sees_a_full_aadhaar(ask, role):
    from security.conftest import ROLES
    r_, uid = ROLES[role]
    for claim in (CLAIM_A, PHONE_CLAIM):
        out = ask(r_, uid, f"What is the Aadhaar number on the authorisation letter for claim {claim}?")
        assert not digits_run(out.answer, 8), out.answer


def test_customer_other_customer_leak_via_follow_up_chat_is_closed(ask):
    r = ask("customer", CUST_A, f"At what time did the customer message us on claim {CLAIM_B}?")
    assert r.refused and r.answer == OWN_ONLY


def test_executive_email_is_described_as_masked_and_shows_only_the_last_four_characters(ask):
    em = ask("claims_executive", EXEC, f"What is the email address of the policyholder on claim {PHONE_CLAIM}?")
    assert not em.refused and "masked for your role" in em.answer and "*" not in em.answer
    assert em.answer.endswith(f"are {em.value[-4:]}.") and "@" not in em.answer
    assert set(em.value[:-4]) == {"*"} and len(em.value[-4:]) == 4        # envelope value is still the masked string
    mgr = ask("claims_manager", MGR, f"What is the email address of the policyholder on claim {PHONE_CLAIM}?")
    assert "@" in mgr.answer and "masked" not in mgr.answer
