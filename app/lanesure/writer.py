"""Answer text helpers (T047). The model, when used at all, only phrases; amounts, sources and excerpts are placed by
code. An excerpt is copied word for word from a chunk's text, cut at a sentence boundary, never written or reworded."""
from __future__ import annotations

import re

from .llm.prompts import PROMPTS
from .security import injection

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
    Hinglish wording and "hi_dev" gives Devanagari Hindi; the insurance terms, clause names, claim number and amounts are identical."""
    hi = lang == "hi"
    dev = lang == "hi_dev"
    if dev:
        head = f"{claim_no} पर payable amount {inr(pay.amount)} है।"
        parts = []
        if pay.ctl:
            parts.append(
                f"Repair estimate {inr(pay.estimate)} insured value {inr(pay.idv)} के 75% से अधिक है, इसलिए यह constructive total loss है "
                f"(clause C7): insured value {inr(pay.idv)} में से deductibles {inr(pay.compulsory)} (Schedule B) और {inr(pay.voluntary)} घटाए गए।")
        else:
            gap = pay.estimate - pay.amount
            if why_lower and gap > 0:
                parts.append(f"Garage estimate {inr(pay.estimate)} है, जो payable amount से {inr(gap)} अधिक है, इन कारणों से।")
            elif why_lower:
                parts.append(f"Payable amount garage estimate {inr(pay.estimate)} से कम नहीं है।")
            for ln in pay.lines:
                if ln.depreciation:
                    parts.append(f"{ln.part} ({ln.material}): {inr(ln.part_cost)} माइनस depreciation {inr(ln.depreciation)} ({round(ln.rate * 100)}%, Schedule A)।")
            parts.append(
                f"Depreciation के बाद parts {inr(pay.parts_after_dep)} (कुल depreciation {inr(pay.depreciation)}; वाहन की आयु {pay.age_months} पूरे महीने), "
                f"प्लस labour {inr(pay.labour)}, प्लस consumables {inr(pay.consumables_paid)}, "
                f"माइनस compulsory deductible {inr(pay.compulsory)} (Schedule B) और voluntary deductible {inr(pay.voluntary)} (clause C8)।")
            if pay.nil_dep:
                parts.append("Nil Depreciation लागू है (tyres और batteries को छोड़कर कोई depreciation नहीं; add-on clauses N1 और N2)।")
            if pay.nil_dep_note:
                parts.append(f"Nil Depreciation लागू नहीं है: {pay.nil_dep_note}।")
            if pay.consumables_note:
                parts.append(f"Consumables {inr(pay.consumables_claimed)} {pay.consumables_note}।")
            if pay.floored:
                parts.append("Deductibles क्लेम की बाकी राशि से अधिक हैं, इसलिए राशि nil दिखाई गई है (clause C8)।")
        return " ".join([head] + parts)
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


# ---- model phrasing for free-form rule answers (T047) -------------------------------------------------------------------------
NOT_FOUND_TOKEN = "NOT_FOUND"
_NUM = re.compile(r"\d[\d,.]*\d|\d")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in _NUM.findall(text)}


def rule_validator(allowed_text: str):
    """The model's sentence is accepted only if it adds no figure that is not in the provisions or the question, has no link,
    and does not read as an instruction. Anything else tries the next model, then falls back to the plain closest-provision text."""
    allowed = _numbers(allowed_text)

    def check(text: str) -> str:
        t = norm(text)
        if not t or len(t) > 700:
            raise ValueError("empty or too long")
        if t == NOT_FOUND_TOKEN:
            return t
        if t[-1] not in ".!?\u0964" and not t.endswith(('."', ")")):
            raise ValueError("cut off")  # a sentence that stops mid-way is never shown
        if re.search(r"https?://|www\.", t):
            raise ValueError("link")
        if injection.detect(t):
            raise ValueError("instruction-like")
        if _numbers(t) - allowed:
            raise ValueError("new figure")
        return t

    return check


def phrase_rule(models, question: str, chunks: list[dict], *, time_left_s: float | None = None):
    """Ask the model for a short answer from the retrieved provisions, which go only in the quoted data slot. Returns
    (sentence, ModelResult); the sentence is NOT_FOUND when the provisions do not answer. Raises LimitReached,
    ModelUnavailable or InvalidModelOutput, which the pipeline turns into a safe reply or the plain fallback text."""
    prompt = PROMPTS["rule_phrase"]
    data = "\n\n".join(f"[{c['file_name']}, {c['locator']}]\n{c['text']}" for c in chunks)
    res = models.call("phrase", prompt.render(question, data), validator=rule_validator(data + " " + question), max_tokens=1000,  # reasoning models spend hundreds of hidden tokens before the sentence; a low cap truncated them
                      
                      time_left_s=time_left_s, prompt=prompt)
    return res.parsed, res
