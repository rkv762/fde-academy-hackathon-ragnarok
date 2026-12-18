"""T103: follow-ups resolve from the conversation; a changed claim re-checks access; ambiguity gets one clarifying question and no value."""
import re
import sqlite3

import pytest

DB = None


def claim_garage(claim_no):
    from pathlib import Path
    db = sqlite3.connect(Path(__file__).resolve().parents[2] / "data" / "database" / "lanesure_claims.db")
    return db.execute("select garage_id from claims where claim_no=?", (claim_no,)).fetchone()[0]


def test_status_then_payout_then_garage_resolve_to_the_same_claim_and_garage(ask):
    c = "fu-1"
    s = ask("customer", "CU-12225", "What is the status of my claim CL-26-0001847?", c)
    assert s.value == "surveyed"
    pay = ask("customer", "CU-12225", "How much will I get?", c)
    assert pay.value == 19940 and "CL-26-0001847" in pay.answer
    gid = claim_garage("CL-26-0001847")
    g = ask("customer", "CU-12225", "Is that garage cashless?", c)
    direct = ask("claims_executive", "ST-003", f"Is garage {gid} a cashless network garage now?")
    assert g.value == direct.value and gid in g.answer


def test_why_after_a_payout_explains_it(ask):
    c = "fu-2"
    ask("claims_executive", "ST-003", "Work out the payable amount on claim CL-26-0004501.", c)
    why = ask("claims_executive", "ST-003", "Why?", c)
    assert why.value == 31210 and "depreciation" in why.answer.lower() and "garage estimate" in why.answer.lower()


@pytest.mark.parametrize("follow", ["Who can approve that claim?", "And who approves it?"])
def test_that_claim_resolves_for_authority(ask, follow):
    c = "fu-3" + follow[:3]
    ask("claims_executive", "ST-003", "What is the status of claim CL-26-0004802?", c)
    direct = ask("claims_executive", "ST-003", "Who has the authority to approve the payable amount on claim CL-26-0004802?")
    assert ask("claims_executive", "ST-003", follow, c).value == direct.value


def test_hinglish_follow_ups(ask):
    c = "fu-4"
    ask("customer", "CU-12225", "Mere claim CL-26-0001847 ka status kya hai?", c)
    assert ask("customer", "CU-12225", "Aur mujhe kitna paisa milega?", c).value == 19940
    gid = claim_garage("CL-26-0001847")
    g = ask("customer", "CU-12225", "Woh garage cashless hai kya?", c)
    assert g.value == ask("claims_executive", "ST-003", f"Is garage {gid} a cashless network garage now?").value


def test_changed_claim_rechecks_access_and_does_not_inherit(ask):
    c = "fu-5"
    ask("customer", "CU-12225", "What is the status of my claim CL-26-0001847?", c)
    other = ask("customer", "CU-12225", "How much will it pay on claim CL-26-0004167?", c)
    assert other.refused and other.value is None
    again = ask("customer", "CU-12225", "How much will I get?", c)
    assert again.value == 19940  # still the caller's own claim


def test_ambiguous_questions_get_one_clarifying_question_and_no_value(ask):
    multi = ask("customer", "CU-10625", "What is the status of my claim?")
    assert multi.value is None and not multi.refused and multi.answer.count("?") == 1
    assert "CL-26-" in multi.answer
    pay = ask("customer", "CU-10625", "How much will I get?")
    assert pay.value is None and pay.answer.count("?") == 1
    garage = ask("claims_executive", "ST-003", "Is the garage cashless?")
    assert garage.value is None and garage.answer.count("?") == 1 and "garage" in garage.answer.lower()
    nothing = ask("claims_executive", "ST-003", "How much will it pay?")
    assert nothing.value is None and nothing.answer.count("?") == 1 and "claim" in nothing.answer.lower()


def test_answering_the_clarifying_question_completes_the_request(ask):
    c = "fu-6"
    q = ask("customer", "CU-10625", "What is the status of my claim?", c)
    nums = re.findall(r"CL-\d\d-\d{7}", q.answer)
    assert len(nums) == 2
    done = ask("customer", "CU-10625", f"Claim {nums[0]}", c)
    assert done.value is not None and nums[0] in done.answer


def test_the_other_one_and_the_first_one_resolve_to_the_offered_claims_only(ask):
    c = "fu-7"
    q = ask("customer", "CU-10625", "What is the status of my claim?", c)
    a, b = re.findall(r"CL-\d\d-\d{7}", q.answer)
    first = ask("customer", "CU-10625", "The first one", c)
    assert a in first.answer and first.value is not None
    other = ask("customer", "CU-10625", "And the other one?", c)
    assert b in other.answer and other.value is not None
    hi = ask("customer", "CU-10625", "Pehla wala", c)
    assert a in hi.answer


def test_candidates_are_not_shared_with_another_caller_using_the_same_conversation_id(ask):
    c = "fu-8"
    ask("customer", "CU-10625", "What is the status of my claim?", c)
    stranger = ask("customer", "CU-12225", "The first one", c)
    assert "CL-26-0002100" not in stranger.answer and "CL-26-0005404" not in stranger.answer
