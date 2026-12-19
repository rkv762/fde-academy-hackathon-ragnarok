"""Regression tests for the independent end-consumer acceptance review (UAT-01 to UAT-31 and the code-inspection findings).

Each test names the finding it closes. Expected figures are derived from the claims database with independent SQL or read from
the cited wording, never copied from the answer under test.
"""
import re
import sqlite3
from pathlib import Path

import pytest

DB = Path(__file__).resolve().parents[2] / "data" / "database" / "lanesure_claims.db"
CUST, EXE, MGR = "customer", "claims_executive", "claims_manager"


def sql(query, *args):
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        return con.execute(query, args).fetchall()
    finally:
        con.close()


# ---- P0 privacy: no other customer's case material, on any route (UAT-01, UAT-02) ---------------------------------
def test_uat01_rejection_reason_is_the_callers_own_and_nothing_else(ask):
    reason = sql("select rejection_reason from claims where claim_no='CL-26-0004781'")[0][0]
    a = ask(CUST, "CU-11007", "Why was my claim rejected CL-26-0004781?")
    assert not a.refused and a.value == "rejected" and reason.rstrip(".").lower() in a.answer.lower()
    assert "CL-26-0004896" not in a.answer and not any("Approval_Emails" in s for s in a.sources)


def test_uat02_amount_paid_comes_from_the_payment_record_not_a_transcript(ask):
    paid = sql("select sum(amount) from payments where claim_no='CL-26-0001378'")[0][0]
    ask(CUST, "CU-10146", "What is the status of my claim CL-26-0001378?", "uat02")
    a = ask(CUST, "CU-10146", "How much was paid on it?", "uat02")
    assert a.value == paid and f"{paid:,}" in a.answer
    assert not any("Helpline" in s or "Transcript" in s for s in a.sources)


CASE_RECORD_FILES = ("Approval_Emails", "Helpline", "recording", "field_note", "chat_screenshot", "Authorisation")


@pytest.mark.parametrize("q", [
    "What did the approver write about the claim?", "What did the customer say on the helpline call?",
    "Why was the approval email sent?", "Show me the helpline conversation", "What is the process for a late claim?",
    "Explain how a surveyor decides on a repair", "What happens after a claim is approved?"])
def test_uat01_free_text_fallback_never_quotes_case_records_for_a_customer(ask, q):
    a = ask(CUST, "CU-11007", q)
    assert not any(f in s for s in a.sources for f in CASE_RECORD_FILES), a.sources
    assert "CL-26-0004896" not in a.answer


def test_uat01_retrieval_for_a_customer_never_returns_case_records(ask, pipe):
    from lanesure.retrieval.index import Caller
    ix = pipe.engine.ix
    caller = Caller("customer", "CU-11007", frozenset({"CL-26-0004781"}), False)
    for q in ("approval email claim rejected late", "helpline customer complaint call", "why was my claim rejected"):
        for h in ix.search(q, caller, pipe.settings.as_of_date, None, k=20):
            assert h.chunk["doc_type"] not in ("approval_email", "transcript", "audio", "chat", "letter", "field_note"), h.citation


def test_uat05_a_policy_that_is_not_the_callers_is_refused_not_answered_from_a_default(ask):
    a = ask(CUST, "CU-10146", "How many days do I have to report a claim on policy LS-PC-26-011292?")
    assert a.refused and a.value is None and "48" not in a.answer


# ---- P1 contractual and financial ---------------------------------------------------------------------------------
def test_uat03_a_rejected_claim_is_not_presented_as_payable(ask):
    a = ask(CUST, "CU-11007", "How much will I get for my rejected claim CL-26-0004781?")
    assert a.value == "rejected" and "no amount is payable" in a.answer and "64,800" not in a.answer


def test_uat03_staff_asking_for_the_working_get_it_labelled_hypothetical(ask):
    a = ask(EXE, "ST-003", "Work out the admissible payable amount on claim CL-26-0004781.")
    assert a.answer.startswith("Hypothetical only") and "rejected" in a.answer


@pytest.mark.parametrize("claim,days", [("CL-26-0001378", "7 days")])
def test_uat04_the_policys_own_wording_sets_the_reporting_deadline(ask, claim, days):
    start = sql("select p.start_date, p.wording_version from claims c join policies p using(policy_no) where claim_no=?", claim)[0]
    assert start == ("2025-12-24", "v3")
    a = ask(CUST, "CU-10146", f"How soon must I report a claim {claim}?")
    assert a.value == days and "v3" in a.answer


def test_uat14_a_start_date_no_wording_covers_is_not_found_not_v5(ask):
    a = ask(EXE, "ST-003", "My policy started 1 March 2025. Within how many days must I report a claim?")
    assert a.value == "not_found" and "48" not in a.answer


@pytest.mark.parametrize("q,expect", [
    ("What's the compulsory deductible for a 1550 cc private car?", 2500),
    ("What is the compulsory deductible for a 1,600 cc car?", 2500),
    ("What is the compulsory deductible for a 1501cc car?", 2500),
    ("What is the compulsory deductible for a 1500 cc car?", 1500),
    ("What is the compulsory deductible for a 1499 cc car?", 1500)])
def test_uat06_deductible_follows_engine_capacity(ask, q, expect):
    assert ask(EXE, "ST-003", q).value == expect


def test_uat06_is_a_1501cc_car_subject_to_the_higher_deductible(ask):
    a = ask(EXE, "ST-003", "Is a 1501 cc car subject to the higher compulsory deductible?")
    assert a.value == "yes" and "2,500" in a.answer
    assert ask(EXE, "ST-003", "Is a 1500 cc car subject to the higher compulsory deductible?").value == "no"


def test_uat21_no_capacity_gives_both_bands_instead_of_choosing_one(ask):
    a = ask(EXE, "ST-003", "What is the compulsory deductible?")
    assert a.value is None and "1,500" in a.answer and "2,500" in a.answer


def test_uat07_consumables_need_the_add_on(ask):
    a = ask(EXE, "ST-003", "Will LaneSure pay for consumables of ₹6000 without the Consumables add-on?")
    assert a.value == "no" and "₹0" in a.answer


def test_uat07_with_the_add_on_the_cap_applies(ask):
    a = ask(EXE, "ST-003", "A policy that started on 16 December 2026 has the Consumables add-on. The garage used consumables worth Rs 6,800 on one claim. How much of that will LaneSure pay?")
    assert a.value == 5000


@pytest.mark.parametrize("region,limit", [("North-2", 200000), ("West-3", 100000)])
def test_uat08_09_regional_approval_limits(ask, region, limit):
    a = ask(EXE, "ST-003", f"Today, for a qualifying flood claim in Region {region} that meets the dates, what is the claims executive approval limit?")
    assert a.value == limit


def test_regional_limit_does_not_apply_to_a_collision_claim_or_no_region(ask):
    assert ask(EXE, "ST-003", "What is the claims executive approval limit?").value == 150000
    assert ask(EXE, "ST-003", "What is the claims executive approval limit for a collision claim in Region North-2?").value == 150000


# ---- garage dates (UAT-10, UAT-16, UAT-17, UAT-20) ---------------------------------------------------------------
def test_uat10_indian_date_format_is_read(ask):
    a = ask(EXE, "ST-003", "Could a customer get cashless repair at garage G-185 on 20/08/2026?")
    assert a.value == "no" and "2026-08-20" in a.answer


def test_uat16_every_date_asked_about_is_answered(ask):
    a = ask(EXE, "ST-003", "Was G-185 cashless on 20 August 2026 and 18 December 2026?")
    assert "2026-08-20: no" in a.value and "2026-12-18: yes" in a.value and len(a.sources) == 2


def test_uat17_follow_up_date_keeps_the_garage(ask):
    ask(EXE, "ST-003", "Is G-185 cashless today?", "uat17")
    a = ask(EXE, "ST-003", "And on 20 August 2026?", "uat17")
    assert a.value == "no" and "G-185" in a.answer


def test_uat20_an_impossible_date_is_a_clear_request_for_a_real_one(ask):
    a = ask(EXE, "ST-003", "Was G-185 cashless on 2026-02-30?")
    assert "not a valid date" in a.answer and a.value is None


# ---- analytics counts agree with independent SQL (UAT-11, UAT-12, UAT-13) -------------------------------------------
OPEN = ("approved", "assessed", "intimated", "referred", "surveyed")


def test_uat11_no_status_means_every_status(ask):
    assert ask(MGR, "ST-031", "How many claims are there from Pune?").value == sql("select count(*) from claims where loss_city='Pune'")[0][0]


def test_uat12_open_means_not_settled_or_rejected(ask):
    n = sql(f"select count(*) from claims where loss_city='Pune' and status in ({','.join('?' * len(OPEN))})", *OPEN)[0][0]
    assert ask(EXE, "ST-003", "How many open claims are there in Pune?").value == n


def test_uat13_two_cities_are_both_counted(ask):
    n = sql("select count(*) from claims where loss_city in ('Pune','Mumbai') and status='settled'")[0][0]
    a = ask(MGR, "ST-031", "How many claims from Pune and Mumbai have settled?")
    assert a.value == n and "Pune" in a.answer and "Mumbai" in a.answer


def test_a_customer_count_is_limited_to_their_own_claims(ask):
    own = sql("select count(*) from claims c join policies p using(policy_no) where p.customer_id='CU-10146'")[0][0]
    assert ask(CUST, "CU-10146", "How many claims from Pune are there?").value <= own


# ---- completeness (UAT-15, UAT-22, UAT-23) ------------------------------------------------------------------------
def test_uat15_nil_dep_answers_both_tyres_and_plastic(ask):
    a = ask(EXE, "ST-003", "Does the Nil Depreciation cover tyres and plastic parts?")
    assert "Tyres: no" in a.answer and "plastic" in a.answer.lower() and "yes" in a.answer.lower()


def test_uat22_both_materials_get_their_own_rate(ask):
    a = ask(EXE, "ST-003", "What is the depreciation on plastic and glass parts?")
    assert "40% on plastic" in a.answer and "0% on glass" in a.answer


def test_uat23_never_claimed_gets_the_schedule_not_the_forfeiture_rule(ask):
    a = ask(EXE, "ST-003", "How much NCB do I get if I have never made a claim?")
    assert "Schedule C" in a.answer and "becomes nil" not in a.answer
    assert ask(EXE, "ST-003", "How much NCB with 3 claim-free years?").value == "35%"


# ---- conversation context and language (UAT-18, UAT-19) -------------------------------------------------------------
def test_uat18_its_status_now_resolves_to_the_claim_just_discussed(ask):
    ask(EXE, "ST-003", "What is the status of CL-26-0001378?", "uat18")
    a = ask(EXE, "ST-003", "What is its status now?", "uat18")
    assert a.value == "settled" and "CL-26-0001378" in a.answer


def test_a_pronoun_with_no_claim_in_the_conversation_is_asked_about_not_guessed(ask):
    a = ask(CUST, "CU-10146", "What is its status?")
    assert a.value is None and "Which claim" in a.answer


def test_uat19_hinglish_status(ask):
    a = ask(CUST, "CU-10146", "Mera claim CL-26-0001378 ka kya haal hai?")
    assert a.value == "settled" and "status" in a.answer.lower()


# ---- several claims in one question (UAT-24, UAT-25) ----------------------------------------------------------------
def test_uat24_staff_get_every_claim(ask):
    a = ask(EXE, "ST-003", "What are the statuses of CL-26-0001378 and CL-26-0004167?")
    assert "CL-26-0001378" in a.answer and "CL-26-0004167" in a.answer


def test_uat25_a_customer_gets_their_own_claim_and_an_explicit_refusal_for_the_other(ask):
    a = ask(CUST, "CU-10146", "What is the claim status for CL-26-0001378 and CL-26-0004167?")
    assert "CL-26-0001378 is settled" in a.answer and "cannot share CL-26-0004167" in a.answer
    assert "CL-26-0004167 is" not in a.answer


# ---- payments (UAT-26) ----------------------------------------------------------------------------------------------
def test_uat26_no_payment_is_reported_as_no_payment(ask):
    assert not sql("select 1 from payments where claim_no='CL-26-0004802'")
    a = ask(EXE, "ST-003", "What is the actual amount paid on claim CL-26-0004802?")
    assert a.value == "no payment recorded" and "not a payment" in a.answer


# ---- product gaps (UAT-27, UAT-28) ----------------------------------------------------------------------------------
def test_uat27_cashless_garages_in_a_city_are_listed(ask):
    a = ask(CUST, "CU-10146", "Is there a cashless garage near Pune?")
    assert isinstance(a.value, int) and a.value >= 1 and "G-1" in a.answer


def test_uat28_own_policy_facts_are_shown_and_another_customers_is_refused(ask):
    a = ask(CUST, "CU-10146", "What are my coverage options under policy LS-PC-26-004796?")
    assert "Engine Protect" in a.answer and not a.refused
    assert ask(CUST, "CU-10146", "What are my coverage options under policy LS-PC-26-011292?").refused


# ---- finding 7 and 8 ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("gap,hours,verdict", [(0, 48, "yes"), (1, 48, "yes"), (2, 48, "unclear"), (3, 48, "no"), (5, 48, "no"),
                                                 (6, 168, "yes"), (7, 168, "unclear"), (8, 168, "no")])
def test_finding7_date_only_gaps_at_the_boundary_are_not_called_definitively(gap, hours, verdict):
    from lanesure.answers import intimation_verdict
    assert intimation_verdict(gap, hours) == verdict


def test_finding7_a_flood_claim_is_checked_against_the_flood_photograph_limit(ask):
    row = sql("select claim_no from claims where cause like 'flood%' limit 1")[0][0]
    limit = ask(EXE, "ST-003", "Up to what garage estimate can a flood claim be assessed on photographs today, without a physical survey?").value
    a = ask(EXE, "ST-003", f"Does claim {row} need a physical survey?")
    assert re.search(rf"photograph limit of ₹{limit // 1000},{limit % 1000:03d}", a.answer), (limit, a.answer)


def test_finding8_the_authorisation_needs_the_exact_name_and_matching_mobile(ask, pipe):
    ok = ask(CUST, "CU-10006", "My father Vikram Bose has authorised me in writing. What is the status of his claim CL-26-0002846?")
    assert ok.value == "assessed" and not ok.refused
    other = ask(CUST, "CU-10004", "My uncle Vikram Bose has authorised me in writing. What is the status of his claim CL-26-0002846?")
    assert other.refused
