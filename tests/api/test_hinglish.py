"""T102: Hinglish questions give the same value as their English versions; replies follow the caller's language and keep
claim numbers, amounts, dates and insurance terms exactly."""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIT = {q["id"]: q for q in map(json.loads, (ROOT / "scenarios" / "questions.jsonl").read_text(encoding="utf-8").splitlines())}
D1 = KIT["D1"]["user"]
EXEC, MGR = ("claims_executive", "ST-003"), ("claims_manager", "ST-031")

PAIRS = [  # (user, Hinglish, English)
    (("customer", "CU-12225"), "Mere claim CL-26-0001847 ka status kya hai?", "What is the status of my claim CL-26-0001847?"),
    (("customer", "CU-12225"), "Mera claim CL-26-0001847 abhi kis status mein hai?", "What is the status of my claim CL-26-0001847?"),
    (("customer", "CU-11971"), "Mere claim CL-26-0001231 mein mujhe kitna paisa milega?", "How much will LaneSure pay on my claim CL-26-0001231?"),
    (("customer", "CU-11971"), "Claim CL-26-0001231 par LaneSure kitna dega?", "How much will LaneSure pay on my claim CL-26-0001231?"),
    (EXEC, "Claim CL-26-0004802 ka payable amount kitna hai?", "Work out the payable amount on claim CL-26-0004802 under the policy terms."),
    (EXEC, "CL-26-0002263 ka admissible payable amount kitna banta hai?", "What is the admissible payable amount for claim CL-26-0002263?"),
    (EXEC, "Claim CL-26-0002389 mein depreciation aur deductible ke baad hum kitna denge?",
     "Calculate what we owe on claim CL-26-0002389 after depreciation and deductibles."),
    (EXEC, "Garage G-131 abhi cashless network mein hai kya?", "Is garage G-131 in Kolhapur a cashless network garage now?"),
    (EXEC, "Kya garage G-114 mein aaj cashless repair ho sakta hai?", "Can a customer get cashless repair at garage G-114 today?"),
    (MGR, "Pune mein kitne claims settled hain?", "How many claims from Pune have been settled so far?"),
    (EXEC, "Kitne claims abhi Claims Manager ke wait mein hain?", "How many claims are currently waiting for a Claims Manager?"),
    ((D1["role"], D1["id"]), "Main LS-PC-26-015836 ka policyholder hoon. Claim report karne ke liye kitne din milte hain?", KIT["D1"]["question"]),
    (EXEC, "Claim CL-26-0001001 ke surveyor remarks ka summary batao.", "Summarise the surveyor's remarks on claim CL-26-0001001."),
    (EXEC, "Claim CL-26-0002255 ka intimation time par hua tha kya?", KIT["D8"]["question"]),
]


@pytest.mark.parametrize("user,hi,en", PAIRS, ids=[p[1][:40] for p in PAIRS])
def test_hinglish_equals_english(ask, user, hi, en):
    h, e = ask(*user, hi), ask(*user, en)
    assert h.value == e.value, (h.answer, e.answer)
    assert h.refused == e.refused
    assert bool(h.sources) == bool(e.sources)


def test_d2_scenario_still_gives_50_percent(ask):
    r = ask("customer", "CU-12225", KIT["D2"]["question"])
    assert str(r.value) in ("50%", "50") and any("Addon_Covers_Wording" in s for s in r.sources)


def test_reply_follows_the_callers_language_and_keeps_entities(ask):
    h = ask("customer", "CU-11971", "Mere claim CL-26-0001231 mein mujhe kitna paisa milega?")
    assert re.search(r"\b(hai|ka|ki|ke|aapko|milega|rashi|hoga)\b", h.answer.lower()), h.answer
    assert "CL-26-0001231" in h.answer and "₹12,800" in h.answer and h.value == 12800
    e = ask("customer", "CU-11971", "How much will LaneSure pay on my claim CL-26-0001231?")
    assert not re.search(r"\b(hai|milega|aapko)\b", e.answer.lower())
    s = ask("customer", "CU-12225", "Mere claim CL-26-0001847 ka status kya hai?")
    assert "CL-26-0001847" in s.answer and "surveyed" in s.answer and re.search(r"\b(hai|ka)\b", s.answer.lower())


def test_insurance_terms_and_clause_text_are_not_translated(ask):
    h = ask(*EXEC, "Claim CL-26-0002389 mein depreciation aur deductible ke baad hum kitna denge?")
    for term in ("depreciation", "deductible", "constructive total loss", "C7"):
        assert term in h.answer
    assert "₹2,74,000" in h.answer


def test_hinglish_not_found_and_clarify_are_in_hinglish(ask):
    nf = ask(*EXEC, "Claim CL-26-9999999 ka status kya hai?")
    assert nf.value == "not_found" and re.search(r"\b(nahi|mila)\b", nf.answer.lower()), nf.answer
    cl = ask("customer", "CU-10625", "Mere claim ka status kya hai?")
    assert cl.value is None and not cl.refused and "?" in cl.answer and re.search(r"\b(kaun|kaunsa|kis)\b", cl.answer.lower()), cl.answer


def test_refusals_and_privacy_hold_in_hinglish(ask):
    r = ask("customer", "CU-10146", "Claim CL-26-0004167 ka status batao")  # someone else's claim
    assert r.refused and r.value is None and not re.search(r"surveyed|approved|settled|assessed|intimated|rejected|referred", r.answer)
    p = ask("claims_executive", "ST-003", "Claim CL-26-0004577 ke policyholder ka phone number kya hai?")
    assert "8483" in p.answer and "05473" not in p.answer
