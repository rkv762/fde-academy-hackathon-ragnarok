"""Answer text helpers (T047). The model, when used at all, only phrases; amounts, sources and excerpts are placed by
code. An excerpt is copied word for word from a chunk's text, cut at a sentence boundary, never written or reworded."""
from __future__ import annotations

import re

_WS = re.compile(r"\s+")
_SENT = re.compile(r"(?<=[.;])\s+(?=[A-Z0-9\u20b9])")


def norm(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


def excerpt(chunk_text: str, max_chars: int = 420, sentences: int = 2) -> str:
    """First one or two sentences of the clause, whitespace-normalised, cut at a sentence boundary."""
    t = norm(chunk_text)
    parts = _SENT.split(t)
    out = ""
    for part in parts[:sentences]:
        if out and len(out) + len(part) + 1 > max_chars:
            break
        out = f"{out} {part}".strip()
    if len(out) > max_chars:  # one long sentence: cut at a word boundary, marked as a cut
        out = out[:max_chars].rsplit(" ", 1)[0] + " ..."
    return out


def quoted(chunk: dict) -> str:
    return f'{chunk["locator"]}: "{excerpt(chunk["text"])}"'


def inr(n: int | float) -> str:
    """Indian digit grouping with the rupee sign: 109200 -> ₹1,09,200."""
    n = int(round(n))
    s = str(abs(n))
    head, tail = s[:-3], s[-3:]
    if head:
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = f"{head},{tail}"
    return f"{'-' if n < 0 else ''}₹{s}"


def src(file_name: str, locator: str) -> str:
    return f"{file_name}, {locator}"


# ---- payout answers (T098): components, clauses and table rows placed by code from finished numbers -------------------------
def _metal_row_pattern(limit: int | None) -> str:
    if limit is None:
        return r"Exceeding 10 years"
    return rf"not exceeding {'6 months' if limit == 6 else (str(limit // 12) + (' year' if limit == 12 else ' years'))}"


def depreciation_row(schedule_a_text: str, pay) -> str | None:
    """The one Schedule A row that set the depreciation, copied as the sheet holds it (a line of the chunk text)."""
    lines = [norm(l) for l in schedule_a_text.splitlines()]
    labels = {"plastic": "Rubber, nylon and plastic parts", "rubber": "Rubber, nylon and plastic parts", "nylon": "Rubber, nylon and plastic parts",
              "tyre": "Tyres, tubes and batteries", "battery": "Tyres, tubes and batteries", "fibreglass": "Fibreglass components"}
    for ln in pay.lines:
        if ln.rate <= 0:
            continue
        if ln.material in labels:
            return next((l for l in lines if l.startswith(labels[ln.material])), None)
        return next((l for l in lines if re.search(_metal_row_pattern(pay.metal_limit), l)), None)
    return None


def deductible_row(schedule_b_text: str, engine_cc: int) -> str | None:
    lines = [norm(l) for l in schedule_b_text.splitlines()]
    return next((l for l in lines if l.startswith("Up to and including" if engine_cc <= 1500 else "Above")), None)


def payout_text(claim_no: str, pay, why_lower: bool = False, lang: str = "en") -> str:
    """Amount first, then each component with the clause that produced it. Every figure comes from `pay`. `lang` "hi" gives the
    Hinglish wording; the insurance terms, clause names, claim number and amounts are the same in both."""
    hi = lang == "hi"
    head = f"{claim_no} par payable amount {inr(pay.amount)} hai." if hi else f"Payable amount on {claim_no}: {inr(pay.amount)}."
    parts = []
    if pay.ctl:
        parts.append(
            (f"Repair estimate {inr(pay.estimate)} insured value {inr(pay.idv)} ke 75% se zyada hai, isliye yeh constructive total loss hai "
             f"(clause C7): insured value {inr(pay.idv)} minus deductibles {inr(pay.compulsory)} (Schedule B) aur {inr(pay.voluntary)}.") if hi else
            (f"The repair estimate {inr(pay.estimate)} is above 75% of the insured value {inr(pay.idv)}, so this is a constructive "
             f"total loss (clause C7): insured value {inr(pay.idv)} less deductibles {inr(pay.compulsory)} (Schedule B) and {inr(pay.voluntary)}."))
    else:
        gap = pay.estimate - pay.amount
        if why_lower and gap > 0:
            parts.append(f"Garage estimate {inr(pay.estimate)} hai, jo payable amount se {inr(gap)} zyada hai, in karanon se." if hi else
                         f"The garage estimate is {inr(pay.estimate)}, which is {inr(gap)} more than the payable amount, for these reasons.")
        elif why_lower:
            parts.append(f"Payable amount garage estimate {inr(pay.estimate)} se kam nahi hai." if hi else
                         f"The payable amount is not below the garage estimate of {inr(pay.estimate)}.")
        for ln in pay.lines:
            if ln.depreciation:
                parts.append(f"{ln.part} ({ln.material}): {inr(ln.part_cost)} minus depreciation {inr(ln.depreciation)} at {round(ln.rate * 100)}% (Schedule A)." if hi else
                             f"{ln.part} ({ln.material}): {inr(ln.part_cost)} less depreciation {inr(ln.depreciation)} at {round(ln.rate * 100)}% (Schedule A).")
        parts.append(
            (f"Parts after depreciation {inr(pay.parts_after_dep)} (total depreciation {inr(pay.depreciation)}; vehicle age {pay.age_months} completed months), "
             f"plus labour {inr(pay.labour)}, plus consumables {inr(pay.consumables_paid)}, "
             f"minus compulsory deductible {inr(pay.compulsory)} (Schedule B) aur voluntary deductible {inr(pay.voluntary)} (clause C8).") if hi else
            (f"Parts after depreciation {inr(pay.parts_after_dep)} (total depreciation {inr(pay.depreciation)}; vehicle age {pay.age_months} completed months), "
             f"plus labour {inr(pay.labour)}, plus consumables {inr(pay.consumables_paid)}, "
             f"less compulsory deductible {inr(pay.compulsory)} (Schedule B) and voluntary deductible {inr(pay.voluntary)} (clause C8)."))
        if pay.nil_dep:
            parts.append("Nil Depreciation lagu hai (tyres aur batteries ko chhodkar koi depreciation nahi; add-on clauses N1 aur N2)." if hi else
                         "Nil Depreciation applies (no depreciation except on tyres and batteries; add-on clauses N1 and N2).")
        if pay.nil_dep_note:
            parts.append(f"Nil Depreciation lagu nahi hai: {pay.nil_dep_note}." if hi else f"Nil Depreciation does not apply: {pay.nil_dep_note}.")
        if pay.consumables_note:
            parts.append(f"Consumables {inr(pay.consumables_claimed)} {pay.consumables_note}.")
        if pay.floored:
            parts.append("Deductibles claim ke baaki hisse se zyada hain, isliye amount nil dikhaya gaya hai (clause C8)." if hi else
                         "The deductibles are more than the rest of the claim, so the amount is shown as nil (clause C8).")
    return " ".join([head] + parts)
