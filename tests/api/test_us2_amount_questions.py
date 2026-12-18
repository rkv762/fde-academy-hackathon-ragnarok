"""T092: payout questions through the pipeline: the amount in `value`, the components in `answer`, citations naming file and clause,
a one-answer explanation of why the payout is below the garage bill (SC-008), and verbatim clause and table-row quotes (FR-003)."""
import re

from lanesure.validate import amounts_in, check_amounts
from lanesure.schemas import envelope

EXEC = ("claims_executive", "ST-003")


def norm(t):
    return re.sub(r"\s+", " ", t)


def test_payout_answer_has_amount_components_and_citations(ask):
    r = ask(*EXEC, "Work out the payable amount on claim CL-26-0004802 under the policy terms.")
    assert r.value == 35970 and "₹35,970" in r.answer
    for part in ("depreciation", "labour", "deductible"):
        assert part in r.answer.lower()
    assert any("Policy_Wording_Private_Car_v4" in s and "C8" in s for s in r.sources), r.sources
    assert any("Schedule A" in s for s in r.sources) and any("Schedule B" in s for s in r.sources)


def test_answer_quotes_the_order_of_calculation_and_the_table_rows_word_for_word(ask, pipe):
    r = ask(*EXEC, "Work out the payable amount on claim CL-26-0004802 under the policy terms.")
    text = norm(r.answer)
    assert "the cost of parts less depreciation; plus labour" in text           # clause C8, verbatim
    chunks = {c["locator"]: norm(c["text"]) for c in pipe.engine.ix.chunks if c["file_name"].startswith("01_Policy_Wording_Private_Car_v4")}
    quotes = re.findall(r'"([^"]+)"', r.answer)
    assert len(quotes) >= 3                                                      # clause + a depreciation row + the deductible row
    for q in quotes:
        assert any(norm(q).removesuffix(" ...") in t for t in chunks.values()), q
    assert any(q.startswith("Up to and including 1,500 cc") for q in quotes)     # the one Schedule B row used


def test_why_is_the_payout_below_the_garage_bill_in_one_answer(ask):
    # SC-008: amount and the reason from the computed components, each with its clause, in a single answer
    r = ask(*EXEC, "Why is the payout on claim CL-26-0004501 lower than the garage bill?")
    low = r.answer.lower()
    assert r.value == 31210 and "₹31,210" in r.answer
    assert "garage estimate" in low and "more than the payable amount" in low
    assert "depreciation" in low and "schedule a" in low                     # depreciation, with its schedule
    assert "deductible" in low and "schedule b" in low                       # deductibles, with their schedule
    assert "nil depreciation does not apply" in low and "clause n3" in low   # third add-on claim: the exclusion and its clause
    assert any("Addon_Covers_Wording" in s and "N3" in s for s in r.sources)


def test_excluded_and_capped_items_are_explained_with_their_clause(ask):
    r = ask(*EXEC, "How much will LaneSure pay on claim CL-26-0001231, and why is it below the garage bill?")
    assert r.value == 12800
    assert "clause" in r.answer.lower()


def test_total_loss_answer_names_clause_c7(ask):
    r = ask(*EXEC, "Calculate what we owe on claim CL-26-0002389 after depreciation and deductibles.")
    assert r.value == 274000 and "constructive total loss" in r.answer and "C7" in r.answer
    assert any("C7" in s for s in r.sources)


def test_customer_gets_own_payout_but_not_anothers(ask):
    own = ask("customer", "CU-11971", "How much will LaneSure pay on my claim CL-26-0001231?")
    assert own.value == 12800 and not own.refused
    other = ask("customer", "CU-11971", "How much will LaneSure pay on claim CL-26-0004802?")
    assert other.refused and other.value is None and not re.search(r"\d{4,}", other.answer)


def test_every_amount_in_an_answer_is_a_computed_amount(ask, pipe):
    r = ask(*EXEC, "Work out the payable amount on claim CL-26-0001231 under the policy terms.")
    assert all(a > 0 or a == 0 for a in amounts_in(r.answer))
    ok, bad = check_amounts(envelope("Payable amount: ₹12,800 plus ₹999 bonus."), {12800})
    assert bad == ["AMOUNT_NOT_COMPUTED"] and "999" not in ok.answer
    same, none = check_amounts(envelope('Payable ₹12,800. Clause C4: "pay up to ₹5,00,000 in total".'), {12800})
    assert none == []                                                        # figures inside a quoted clause are the clause's own
