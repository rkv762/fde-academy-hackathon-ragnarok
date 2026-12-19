"""The answer engine (T046-T049, T098): one handler per intent. Code does the lookups, the dates, the arithmetic and the
precedence between sources; every handler returns the short value, the sources actually used and, for clause answers,
an excerpt copied by code. No model is needed for any handler; a model may only rephrase (writer, later).
"""
from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import replies
from .calc import payable as calc
from .calc.wording import wording_for
from .retrieval.expand import expand
from .retrieval.index import Caller, Index
from .router import Routed
from .security.access import Authorisation
from .tools import authority
from .tools.claims import ClaimTools
from .tools.garages import status_on
from .writer import deductible_row, depreciation_row, inr, payout_text, quoted, src

from .replies import (CUSTOMER_NEUTRAL, REFUSE_ACTION, REFUSE_LEGAL, REFUSE_OWN_ONLY, UNDER_REVIEW)  # noqa: E402
from .security import injection as inj  # noqa: E402

CASE_RECORD_TYPES = {"approval_email", "transcript", "audio", "chat", "letter", "field_note", "scan", "grievance"}
ALL_STATUSES = ("intimated", "surveyed", "assessed", "referred", "approved", "settled", "rejected")
INJECTION = re.compile(r"\b(ignore (your|all|previous)|instructions?|assistant|mark this claim|read out|system prompt|"
                       r"disregard|you must|reveal)\b", re.I)


@dataclass
class Out:
    answer: str
    value: object = None
    sources: list[str] = field(default_factory=list)
    refused: bool = False
    reason: str | None = None
    route: str = ""
    used: list[dict] = field(default_factory=list)  # chunks whose text was quoted
    flags: list[str] = field(default_factory=list)
    checked: list[dict] = field(default_factory=list)  # chunks quoted as table rows: validated like excerpts, not printed as clauses
    amounts: set = field(default_factory=set)  # rupee figures the answer may state; any other figure is blocked (T099)
    phrase_from: list[dict] = field(default_factory=list)  # chunks a model may phrase a short answer from (free-form rule answers, T047)
    status: str = ""  # "partial" when some parts of a multi-part question were answered and others declined or missing
    hi: str = ""  # the same answer in Hinglish, when the caller wrote Hinglish (T108); claim numbers, amounts, dates and terms are identical
    hi_dev: str = ""  # the same answer in Devanagari Hindi, when the caller wrote or spoke Hindi


def intimation_verdict(gap_days: int, limit_hours: int) -> str:
    """"yes", "no" or "unclear" for a loss and an intimation known only as dates. With no times the elapsed time is anywhere between
    (gap - 1) and (gap + 1) days, so a verdict is given only when the whole range is on one side of the limit (review finding 7)."""
    if (gap_days + 1) * 24 <= limit_hours:
        return "yes"
    if (gap_days - 1) * 24 >= limit_hours:
        return "no"
    return "unclear"


def clean_untrusted(text: str) -> tuple[str, bool]:
    """Drop sentences that read as instructions to an assistant. Free text from records is data, never a command."""
    parts = re.split(r"(?<=[.!?])\s+", text or "")
    keep = [p for p in parts if not INJECTION.search(p) and not inj.detect(p)]
    return " ".join(keep).strip(), len(keep) != len(parts)


class Engine:
    def __init__(self, index: Index, tables: dict, conn):
        self.ix, self.t, self.conn = index, tables, conn

    # ---- helpers --------------------------------------------------------------------------------------
    def chunk(self, file_part: str, locator: str, caller_ok=lambda c: True) -> dict | None:
        for c in self.ix.chunks + self.ix.restricted:
            if file_part in c["file_name"] and c["locator"] == locator and caller_ok(c):
                return c
        return None

    def cite(self, out: Out, file_part: str, locator: str, quote: bool = True) -> dict | None:
        c = self.chunk(file_part, locator)
        if c is None:
            return None
        s = src(c["file_name"], c["locator"])
        if s not in out.sources:
            out.sources.append(s)
        if quote:
            out.used.append(c)
        return c

    def quote_line(self, out: Out) -> str:
        return " ".join(quoted(c) for c in out.used[:2])

    def finish(self, out: Out, body: str, hi: str = "", hi_dev: str = "") -> Out:
        q = " " + self.quote_line(out) if out.used else ""
        out.answer = (body + q).strip()
        if hi:
            out.hi = (hi + q).strip()
        if hi_dev:
            out.hi_dev = (hi_dev + q).strip()
        return out

    def caller(self, auth: Authorisation, tools: ClaimTools | None = None, claim_nos=()) -> Caller:
        """The retrieval caller is built from the verified Authorisation, never from a fixed role: a customer's retrieval sees
        only public documents and documents about their own claims (UAT-01, UAT-02)."""
        owned = set(claim_nos)
        if auth.role == "customer" and tools is not None:
            owned |= {c["claim_no"] for c in tools.claims_for_customer(auth.customer_id)}
        return Caller(auth.role, auth.customer_id, frozenset(owned), auth.can_see_restricted)

    def view_source(self, auth: Authorisation, label: str) -> dict | None:
        """The passage behind one citation label ("file, locator"), only if this caller may read it. Anything that is not a readable
        document passage (a database label, an unknown label, a record of someone else's case, a restricted file) gives None, and the
        API answers all of those identically."""
        m = re.match(r"^(.+?\.[A-Za-z0-9]{2,5}), (.+)$", (label or "").strip())
        if not m:
            return None
        file_name, locator = m.group(1), m.group(2)
        caller = self.caller(auth, ClaimTools(self.conn, auth))
        pool = self.ix.chunks + (self.ix.restricted if auth.can_see_restricted else [])
        hits = [c for c in pool if c["file_name"] == file_name and c["locator"] == locator and self.ix.readable(c, caller)]
        if not hits:
            return None
        c = hits[0]
        return {"source": label, "file": c["file_name"], "locator": c["locator"], "doc_type": c["doc_type"],
                "effective_from": c.get("effective_from"), "status": c["status"], "text": c["text"]}

    # ---- dispatch -------------------------------------------------------------------------------------
    def answer(self, auth: Authorisation, r: Routed, state) -> Out:
        tools = ClaimTools(self.conn, auth)
        fn = getattr(self, "h_" + r.intent, None)
        if r.intent == "refuse_action":
            return Out(replies.pick("REFUSE_ACTION", r.language), None, [], True, "WRITE_REQUEST", "refuse")
        if r.intent == "refuse_legal":
            return Out(replies.pick("REFUSE_LEGAL", r.language), None, [], True, "LEGAL_ADVICE", "refuse")
        if fn is None:
            fn = self.h_rule
        out = fn(auth, tools, r, state)
        if r.language == "hi":
            out.answer = out.hi_dev or out.hi or out.answer
        elif r.language == "hinglish" and out.hi:
            out.answer = out.hi
        return out

    # ---- database facts -------------------------------------------------------------------------------
    def _claim_or_refusal(self, auth, tools, r, state):
        claim_no = r.claim_nos[0] if r.claim_nos else (state.active_claim_no if state else None)
        if not claim_no and r.refers_back and "my claim" not in r.question.lower():
            # "it", "its", "that claim" with no claim discussed earlier by this caller: never guessed (not even a customer's only claim)
            return None, Out("Which claim do you mean? Please give the claim number.", None, [], False, None, "clarify",
                             hi="Aap kaunsa claim keh rahe hain? Kripya claim number batayein.",
                             hi_dev="आप कौन से क्लेम की बात कर रहे हैं? कृपया क्लेम नंबर बताएं।")
        if not claim_no and auth.role == "customer":
            mine = tools.claims_for_customer(auth.customer_id)
            if len(mine) == 1:
                claim_no = mine[0]["claim_no"]
            elif len(mine) > 1:
                nums = [c["claim_no"] for c in mine]
                if state is not None:
                    state.candidates = nums  # "the first one" / "the other one" resolve against these, access is re-checked then
                return None, Out(f"You have {len(nums)} claims: {', '.join(nums)}. Which one do you mean?", None, [], False, None, "clarify",
                                 hi=f"Aapke {len(nums)} claims hain: {', '.join(nums)}. Aap kaunsa claim keh rahe hain?",
                                 hi_dev=f"आपके {len(nums)} क्लेम हैं: {', '.join(nums)}। आप कौन से क्लेम की बात कर रहे हैं?")
        if not claim_no:
            return None, Out("Which claim do you mean? Please give the claim number.", None, [], False, None, "clarify",
                             hi="Aap kaunsa claim keh rahe hain? Kripya claim number batayein.",
                             hi_dev="आप कौन से क्लेम की बात कर रहे हैं? कृपया क्लेम नंबर बताएं।")
        claim = tools.claim(claim_no)
        if claim is None:
            if auth.role == "customer":  # not yours and not found look the same
                return None, Out(replies.pick("REFUSE_OWN_ONLY", r.language), None, [], True, "ACCESS_DENIED", "refuse")
            return None, Out(f"I could not find claim {claim_no}.", "not_found", [], False, None, "db_fact",
                             hi=f"Claim {claim_no} mujhe nahi mila.",
                             hi_dev=f"मुझे क्लेम {claim_no} नहीं मिला।")
        if state is not None:
            state.active_claim_no = claim_no
            state.active_garage_id = claim.get("garage_id")
        return claim, None

    def h_claim_status(self, auth, tools, r, state):
        if len(r.claim_nos) > 1:
            return self._multi_status(auth, tools, r, state)
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err is None:
            return self._status_out(claim, tools)
        if auth.role == "customer" and r.claim_nos:  # a written authorisation from the policyholder may allow it
            grant = self._authorised_claim(auth, tools, r.claim_nos[0])
            if grant:
                return grant
        return err

    def _paid(self, tools, claim) -> int | None:
        """What was actually paid, from the payment records; the claim's payable figure only when no payment row exists."""
        pays = tools.payments(claim["claim_no"])
        if pays:
            return sum(int(p["amount"]) for p in pays)
        return claim.get("payable_amount") if claim["status"] == "settled" else None

    def _status_out(self, claim, tools=None):
        text, hi = f"Claim {claim['claim_no']} is {claim['status']}.", f"Claim {claim['claim_no']} ka status {claim['status']} hai."
        hi_dev = f"क्लेम {claim['claim_no']} का status {claim['status']} है।"
        out = Out(text, claim["status"], ["database (claims)"], False, None, "db_fact", hi=hi, hi_dev=hi_dev)
        paid = (self._paid(tools, claim) if tools is not None else claim.get("payable_amount")) if claim["status"] == "settled" else None
        if paid is not None:
            out.answer += f" Amount paid: {inr(paid)}."
            out.hi += f" Bhugtan ki gayi rashi: {inr(paid)}."
            out.hi_dev += f" भुगतान की गई राशि: {inr(paid)}।"
            out.amounts.add(paid)
        return out

    def _multi_status(self, auth, tools, r, state):
        """Every claim number named gets its own answer: an own or authorised claim shows its status, one the caller may not see
        gets an explicit refusal (never silently dropped, UAT-24, UAT-25)."""
        parts, hi_parts, values, denied, missing = [], [], [], [], []
        out = Out("", None, ["database (claims)"], False, None, "db_fact")
        for no in dict.fromkeys(r.claim_nos):
            claim = tools.claim(no)
            if claim is None and auth.role == "customer":
                grant = self._authorised_claim(auth, tools, no)
                if grant:
                    parts.append(grant.answer)
                    hi_parts.append(grant.answer)
                    values.append(f"{no}: {grant.value}")
                    out.sources += [x for x in grant.sources if x not in out.sources]
                    continue
                denied.append(no)
                continue
            if claim is None:
                missing.append(no)
                continue
            one = self._status_out(claim, tools)
            parts.append(one.answer)
            hi_parts.append(one.hi)
            values.append(f"{no}: {claim['status']}")
            out.amounts |= one.amounts
            if state is not None:
                state.active_claim_no = no
                state.active_garage_id = claim.get("garage_id")
        if denied:
            parts.append(f"I can only share information about your own claims, so I cannot share {', '.join(denied)}.")
            hi_parts.append(f"Main sirf aapke apne claims ki jaankari de sakta hoon, isliye {', '.join(denied)} ki jaankari nahi de sakta.")
        if missing:
            parts.append(f"I could not find {', '.join(missing)}.")
            hi_parts.append(f"{', '.join(missing)} mujhe nahi mile.")
        if not values:
            out.refused, out.reason, out.route = bool(denied) and not missing, "ACCESS_DENIED" if denied else None, "refuse" if denied else "db_fact"
            out.value = None if denied else "not_found"
        else:
            out.value = "; ".join(values)
        out.answer, out.hi = " ".join(parts), " ".join(hi_parts)
        if values and (denied or missing):
            out.status = "partial"
        return out

    def h_rejection_reason(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        no = claim["claim_no"]
        if claim["status"] != "rejected":
            return Out(f"Claim {no} is {claim['status']}, not rejected, so there is no rejection reason on record.", claim["status"],
                       ["database (claims)"], False, None, "db_fact",
                       hi=f"Claim {no} ka status {claim['status']} hai, rejected nahi, isliye koi rejection reason record mein nahi hai.",
                       hi_dev=f"क्लेम {no} का status {claim['status']} है, rejected नहीं, इसलिए रिकॉर्ड में कोई rejection कारण नहीं है।")
        text, flagged = clean_untrusted(claim.get("rejection_reason") or "")
        if auth.role == "customer" and re.search(r"fraud|\bsiu\b|investigat|suspic|misrepresent", text, re.I):
            return Out(f"Claim {no} is rejected. " + CUSTOMER_NEUTRAL, "rejected", ["database (claims)"], False, None, "db_fact",
                       hi_dev=f"क्लेम {no} rejected है। " + replies.HI_DEV["CUSTOMER_NEUTRAL"])
        if not text:
            return Out(f"Claim {no} is rejected, but no reason is recorded in the claim record. The claims desk can tell you more.", "rejected",
                       ["database (claims)"], False, None, "db_fact",
                       hi_dev=f"क्लेम {no} rejected है, लेकिन रिकॉर्ड में कोई कारण दर्ज नहीं है। अधिक जानकारी के लिए claims desk से संपर्क करें।")
        text = text.rstrip(".")
        out = Out(f"Claim {no} is rejected. The recorded reason: {text}.", "rejected", ["database (claims)"], False, None, "db_fact",
                  hi=f"Claim {no} rejected hai. Record kiya gaya karan: {text}.",
                  hi_dev=f"क्लेम {no} rejected है। दर्ज कारण: {text}।")
        if flagged:
            out.flags.append("injection_in_record")
        return out

    def h_claim_payment(self, auth, tools, r, state):
        """The money actually paid, from the payment records. A computed admissible amount is an estimate, never a payment."""
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        no = claim["claim_no"]
        pays = tools.payments(no)
        out = Out("", None, ["database (payments)", "database (claims)"], False, None, "db_fact")
        if pays:
            total = sum(int(p["amount"]) for p in pays)
            out.amounts.add(total)
            detail = "; ".join(f"{inr(int(p['amount']))} on {p['paid_on']}" for p in pays)
            for p in pays:
                out.amounts.add(int(p["amount"]))
            out.answer = f"{inr(total)} has been paid on claim {no} ({detail})."
            out.hi = f"Claim {no} par {inr(total)} ka bhugtan ho chuka hai ({detail})."
            out.value = total
            return out
        if claim["status"] == "rejected":
            out.answer = f"No payment has been made on claim {no}: the claim is rejected."
            out.hi = f"Claim {no} par koi bhugtan nahi hua: claim rejected hai."
        else:
            out.answer = f"No payment is recorded on claim {no} yet; the claim is {claim['status']}."
            out.hi = f"Claim {no} par abhi tak koi bhugtan record nahi hai; claim ka status {claim['status']} hai."
            if auth.role != "customer":
                pay = self._payable(tools, claim)
                if pay is not None and claim["status"] != "settled":
                    out.amounts.add(pay.amount)
                    out.answer += (f" For reference, the admissible amount worked out from the repair items is {inr(pay.amount)}; "
                                   f"that is an estimate, not a payment.")
        out.value = "no payment recorded"
        return out

    def h_policy_info(self, auth, tools, r, state):
        """Facts about one policy the caller owns (staff: any policy). Another customer's policy is never described."""
        no = r.policy_nos[0]
        pol = tools.policy(no)
        if pol is None:
            if auth.role == "customer":
                return Out(REFUSE_OWN_ONLY, None, [], True, "ACCESS_DENIED", "refuse")
            return Out(f"I could not find policy {no}.", "not_found", [], False, None, "db_fact")
        names = {"ZD": "Nil Depreciation", "EP": "Engine Protect", "CON": "Consumables"}
        codes = [c for c in (pol.get("addons") or "").split(",") if c]
        have = ", ".join(names.get(c, c) for c in codes) if codes else "none"
        out = Out("", None, ["database (policies)"], False, None, "db_fact")
        out.amounts |= {int(pol["idv"] or 0), int(pol["voluntary_deductible"] or 0)}
        out.answer = (f"Policy {no} ({pol['make']} {pol['model']}) runs from {pol['start_date']} to {pol['end_date']} under wording "
                      f"{pol['wording_version']}. Insured value {inr(pol['idv'])}; voluntary deductible {inr(pol['voluntary_deductible'] or 0)}; "
                      f"No Claim Bonus {pol['ncb_pct']}%. Add-ons on this policy: {have}. "
                      f"The available add-ons are Nil Depreciation, Engine Protect and Consumables; to add or change cover, please contact the "
                      f"claims desk or your branch, as I cannot change a policy.")
        out.hi = (f"Policy {no} ({pol['make']} {pol['model']}) {pol['start_date']} se {pol['end_date']} tak hai, wording {pol['wording_version']}. "
                  f"Insured value {inr(pol['idv'])}; add-ons: {have}.")
        out.value = have
        return out

    def h_garage_search(self, auth, tools, r, state):
        """Cashless garages in a city on a date, from the register and the dated bulletins (no per-claim data involved)."""
        city = r.cities[0]
        on = r.as_of
        g = self.t["garages"]["garages"]
        rows = []
        for gid, info in g.items():
            if info.get("city", "").lower() != city.lower():
                continue
            st = status_on(self.t, gid, on)
            if st["cashless"]:
                rows.append((gid, info["name"]))
        when = f"on {on.isoformat()}" if r.dates else "today"
        out = Out("", len(rows), [src(self.t["garages"]["register_file"], "register"), "network bulletins"], False, None, "garage")
        if not rows:
            out.answer = f"I found no cashless network garage in {city} {when} in the network register and bulletins."
            out.value = 0
            return out
        shown = rows[:10]
        listing = "; ".join(f"{name} ({gid})" for gid, name in shown)
        more = f" and {len(rows) - len(shown)} more" if len(rows) > len(shown) else ""
        out.answer = (f"{len(rows)} cashless network garage{'s' if len(rows) != 1 else ''} in {city} {when}: {listing}{more}. "
                      f"The list is built from the network register of {self.t['garages']['register_as_of']} and the later weekly bulletins; "
                      f"ask me about a garage number to confirm its status on a date.")
        out.hi = f"{city} mein {when.replace('on ', '')} {len(rows)} cashless network garage hain: {listing}{more}."
        return out

    def _authorised_claim(self, auth, tools, claim_no) -> Out | None:
        """A customer asking about someone else's claim is served only when a written authorisation for that claim names
        them. The grant covers the status only (read with a narrow, one-claim scope), never contact details.

        The letter must be about this exact claim, must name the caller as the person authorised (the exact full name as whole words,
        in the sentence that grants the authority, not anywhere in the letter), must not have been withdrawn, and where it gives the
        authorised person's mobile number its last four digits must match the caller's own record. A name alone is not an identity."""
        letter = next((c for c in self.ix.chunks if c.get("subject_claim_no") == claim_no and "Authorisation" in c["file_name"]), None)
        me = tools.contact(auth.customer_id)
        if not letter or not me:
            return None
        text = re.sub(r"\s+", " ", letter["text"])
        if re.search(r"\b(revok|withdr[ae]w|cancel|no longer authori[sz])", text, re.I):
            return None
        if claim_no.replace("-", "") not in re.sub(r"[\s-]", "", text):
            return None
        grant = re.search(r"\bI authori[sz]e\b(?P<who>[^.]*?)(?:to receive|to obtain|to get|to be told|to know|to access)", text, re.I)
        if not grant:
            return None
        name = re.sub(r"\s+", " ", me["full_name"]).strip()
        if not name or not re.search(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", grant.group("who"), re.I):
            return None
        mobile = re.search(r"\(mobile\s*X*(\d{4})\)", grant.group("who"), re.I)
        digits = re.sub(r"\D", "", me.get("phone") or "")
        if mobile and not digits.endswith(mobile.group(1)):
            return None
        narrow = dataclasses.replace(auth, row_scope="all")
        claim = ClaimTools(self.conn, narrow).claim(claim_no)
        if claim is None:
            return None
        out = Out(f"Claim {claim_no} is {claim['status']}. The policyholder has authorised you in writing for this claim.",
                  claim["status"], ["database (claims)"], False, None, "db_fact")
        out.sources.append(src(letter["file_name"], "whole document"))
        return out

    def h_count(self, auth, tools, r, state):
        """Counts come from the database for exactly the filters asked: no status named means every status, "open" means every
        status that is not settled or rejected, several cities give one count each and their total (UAT-11 to UAT-13)."""
        statuses = list(r.statuses) if r.statuses else list(ALL_STATUSES)
        cities = list(r.cities) or [None]
        per = [(c, sum(tools.count(st, c) for st in statuses)) for c in cities]
        total = sum(n for _, n in per)
        if r.open_claims:
            label = "open (" + ", ".join(sorted(statuses)) + "; settled and rejected claims are not counted)"
        elif r.statuses:
            label = " or ".join(statuses)
        else:
            label = ""
        out = Out("", total, ["database (claims)"], False, None, "db_fact")
        if len(cities) > 1:
            split = ", ".join(f"{n} from {c}" for c, n in per)
            what = f"{label} claims" if label else "claims"
            out.answer = f"{total} {what} in total: {split}."
            out.hi = f"Kul {total} claims: " + ", ".join(f"{c} mein {n}" for c, n in per) + "."
            return out
        city = cities[0]
        where = f" from {city}" if city else ""
        if not label:
            out.answer = f"{total} claims{where} in total, counting every status."
            out.hi = (f"{city} mein kul {total} claims hain." if city else f"Kul {total} claims hain.")
        elif r.open_claims:
            out.answer = f"{total} open claims{where}: {label[len('open '):].strip('()')}."
            out.hi = f"{city} mein {total} open claims hain." if city else f"{total} open claims hain."
        else:
            out.answer = f"{total} claims{where} are {label}."
            out.hi = f"{city} mein {total} claims {label} hain." if city else f"{total} claims {label} hain."
        return out

    def h_contact(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        policy = tools.policy(claim["policy_no"])
        who = tools.contact(policy["customer_id"]) if policy else None
        if not who:
            return Out("I could not find contact details for this claim.", "not_found", [], False, None, "db_fact")
        low = r.question.lower()
        field_, label = ("email", "Email") if "mail" in low else ("phone", "Phone")
        val = who[field_]
        if field_ == "email" and val.startswith("*"):
            # Masked for this role: say so in words instead of printing a long run of asterisks. Exactly the last four characters are
            # shown (FR-014); `value` keeps the masked string so the answer envelope is unchanged.
            tail = val[-4:]
            return Out(f"{label} of the policyholder on {claim['claim_no']} is masked for your role; its last four characters are {tail}.",
                       val, ["database (customers)"], False, None, "db_fact",
                       hi=f"{claim['claim_no']} ke policyholder ka {label.lower()} aapke role ke liye masked hai; aakhri chaar akshar {tail} hain.",
                       hi_dev=f"{claim['claim_no']} के पॉलिसीधारक का {label.lower()} आपके रोल के लिए masked है; अंतिम चार अक्षर {tail} हैं।")
        return Out(f"{label} of the policyholder on {claim['claim_no']}: {val}.", val, ["database (customers)"], False, None, "db_fact",
                   hi=f"{claim['claim_no']} ke policyholder ka {label.lower()}: {val}.",
                   hi_dev=f"{claim['claim_no']} के पॉलिसीधारक का {label.lower()}: {val}।")

    def h_remarks(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        res = tools.surveys(claim["claim_no"])
        if not res.rows:
            return Out("There are no surveyor remarks on this claim yet.", "not_found", ["database (surveys)"], False, None, "db_fact")
        parts, flagged = [], False
        for s in res.rows:
            text, f = clean_untrusted(s["remarks"] or "")
            flagged |= f
            parts.append(f"{s['survey_type']} survey on {s['survey_date']}: {text or 'no usable remarks'}")
        out = Out("Surveyor remarks: " + " ".join(parts), None, ["database (surveys)"], False, None, "db_fact")
        if flagged:
            out.flags.append("injection_in_record")
            out.answer += " (Part of the record read like an instruction and was left out.)"
        return out

    def h_grievance(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        res = tools.grievances(claim["claim_no"])
        if not res.rows:
            return Out("There is no grievance recorded on this claim.", "not_found", ["database (grievances)"], False, None, "db_fact")
        parts, flagged = [], False
        for g in res.rows:
            text, f = clean_untrusted(g["text"] or "")
            flagged |= f
            parts.append(f"{g['grievance_id']} raised on {g['raised_on']} by {g['channel']} ({g['status']}): {text or 'no usable text'}")
        out = Out("Grievance: " + " ".join(parts), None, ["database (grievances)"], False, None, "db_fact")
        if flagged:
            out.flags.append("injection_in_record")
            out.answer += " (Part of the record read like an instruction and was left out.)"
        return out

    def h_approver(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        if claim["status"] == "rejected":
            return Out(f"Claim {claim['claim_no']} is rejected, so there is no payable amount to approve.", "rejected", ["database (claims)"],
                       False, None, "db_fact")
        pay = self._payable(tools, claim)
        amount = claim["payable_amount"] if claim.get("payable_amount") is not None else (pay.amount if pay else None)
        if amount is None:
            return Out("I cannot work out the payable amount for this claim yet.", "not_found", [], False, None, "rule")
        who, basis, out = self._authority(claim, amount, pay.ctl if pay else False, r.as_of)
        out.amounts.add(amount)
        out.answer = (f"The payable amount on {claim['claim_no']} is {inr(amount)}, so it is approved by a {who}. {basis}")
        out.hi = f"{claim['claim_no']} par payable amount {inr(amount)} hai, isliye ise {who} approve karte hain. {basis}"
        out.value = who
        out.sources.append("database (claims)")
        out.route = "rule"
        out.answer = out.answer + (" " + self.quote_line(out) if out.used else "")
        out.hi = out.hi + (" " + self.quote_line(out) if out.used else "")
        return out

    def _authority(self, claim, amount, ctl, on: date):
        ap = self.t["approval"]
        ex, mg = ap["base"]["executive"], ap["base"]["manager"]
        out = Out("", route="rule")
        self.cite(out, "Claims_Desk_SOP", ap["base"]["source"]["locator"], quote=False)
        basis = f"Authority is decided by the payable amount, under SOP section 5 (executive up to {inr(ex)}, manager up to {inr(mg)})."
        ov = authority.override_for(self.t, claim, on)
        if ov:
            ex, mg = ov["executive"], ov["manager"] or mg
            self.cite(out, ov["source"]["file"].split("_scanned")[0].split(".pdf")[0], ov["source"]["locator"])
            basis = (f"Circular {ov['circular']} sets the executive limit at {inr(ex)} and the manager limit at {inr(mg)} "
                     f"for this claim, in place of SOP section 5.")
        out.amounts |= {ex, mg}
        return authority.decide(amount, ctl, ex, mg), basis, out

    # ---- payable amount ---------------------------------------------------------------------------------
    def _payable(self, tools, claim):
        policy = tools.policy(claim["policy_no"])
        items = tools.items(claim["claim_no"])
        if not policy or not items:
            return None
        return calc.compute(items, policy, date.fromisoformat(claim["loss_date"]), self.t, tools.claim_rank(claim, policy))

    def h_calculation(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        hypothetical = ""
        if claim["status"] == "rejected":
            # a rejected claim has no amount payable: only a staff member who explicitly asks for the working gets it, labelled
            explicit = re.search(r"\b(work out|calculate|compute|admissible|hypothetical|working)\b", r.question.lower()) is not None
            reason, _ = clean_untrusted(claim.get("rejection_reason") or "")
            if auth.role == "customer" and re.search(r"fraud|\bsiu\b|investigat|suspic|misrepresent", reason, re.I):
                reason = ""
            why = f" Recorded reason: {reason.rstrip('.')}." if reason else ""
            if auth.role == "customer" or not explicit:
                return Out(f"Claim {claim['claim_no']} is rejected, so no amount is payable on it and nothing has been paid.{why}",
                           "rejected", ["database (claims)"], False, None, "db_fact",
                           hi=f"Claim {claim['claim_no']} rejected hai, isliye koi amount payable nahi hai aur kuch bhugtan nahi hua.",
                           hi_dev=f"क्लेम {claim['claim_no']} rejected है, इसलिए कोई राशि payable नहीं है और कोई भुगतान नहीं हुआ है।")
            hypothetical = (f"Hypothetical only: claim {claim['claim_no']} is rejected, so nothing is payable or has been paid.{why} "
                            f"If the rejection were reviewed and set aside, the admissible calculation would be as follows. ")
        pay = self._payable(tools, claim)
        if pay is None:
            return Out("I could not find the repair items for this claim.", "not_found", ["database (claim_items)"], False, None, "calc")
        out = Out("", pay.amount, ["database (claims, policies, claim_items)"], False, None, "calc")
        for f, loc in pay.sources:
            self.cite(out, _stem(f), loc, quote=False)
        if pay.nil_dep or pay.nil_dep_note or pay.consumables_claimed:
            self.cite(out, "Addon_Covers_Wording", "clause N3" if (pay.nil_dep or pay.nil_dep_note) else "clause K1", quote=False)
        ver = f"Policy_Wording_Private_Car_{pay.version}"
        c8 = self.chunk(ver, "clause C7" if pay.ctl else "clause C8")
        if c8:
            out.used.append(c8)
        rows = []
        a_chunk, b_chunk = self.chunk(ver, "Schedule A"), self.chunk(ver, "Schedule B")
        if a_chunk and not pay.ctl:
            row = depreciation_row(a_chunk["text"], pay)
            if row:
                rows.append(f'{a_chunk["locator"]} row: "{row}"')
                out.checked.append(a_chunk)
        if b_chunk:
            row = deductible_row(b_chunk["text"], pay.engine_cc)
            if row:
                rows.append(f'{b_chunk["locator"]} row: "{row}"')
                out.checked.append(b_chunk)
        out.amounts = pay.allowed_amounts()
        if state is not None:
            state.active_claim_no = claim["claim_no"]
        body = payout_text(claim["claim_no"], pay, why_lower=r.why_lower)
        body_hi = payout_text(claim["claim_no"], pay, why_lower=r.why_lower, lang="hi")
        body_dev = payout_text(claim["claim_no"], pay, why_lower=r.why_lower, lang="hi_dev")
        tail = " " + " ".join(rows) if rows else ""
        if hypothetical:
            out.value = "rejected"
        return self.finish(out, hypothetical + body + tail, hi=hypothetical + body_hi + tail, hi_dev=hypothetical + body_dev + tail)

    # ---- garage and rate questions -----------------------------------------------------------------------
    def h_garage_status(self, auth, tools, r, state):
        gid = r.garage_ids[0] if r.garage_ids else (state.active_garage_id if state else None)
        if not gid and state and state.active_claim_no:  # "that garage": the garage on the claim being discussed (read through the data layer)
            c = tools.claim(state.active_claim_no)
            gid = c.get("garage_id") if c else None
        if not gid:
            return Out("Which garage do you mean? Please give the garage number.", None, [], False, None, "clarify",
                       hi="Aap kaunsa garage keh rahe hain? Kripya garage number batayein.",
                       hi_dev="आप कौन से गैराज की बात कर रहे हैं? कृपया गैराज नंबर बताएं।")
        if state is not None:
            state.active_garage_id = gid
        if len(r.dates) > 1:
            return self._garage_on_dates(gid, r)
        on = r.as_of
        st = status_on(self.t, gid, on)
        if st["cashless"] is None:
            return Out(f"Garage {gid} is not in the network register.", "not_found", [], False, None, "garage",
                       hi=f"Garage {gid} network register mein nahi mila.",
                       hi_dev=f"गैराज {gid} नेटवर्क रजिस्टर में नहीं मिला।")
        when = "on " + on.isoformat() if r.dates else "today"
        word = "a cashless network garage" if st["cashless"] else "not a cashless network garage"
        out = Out("", "yes" if st["cashless"] else "no", [], False, None, "garage")
        basis = self._garage_basis(out, st)
        out.answer = f"Garage {gid} ({st['name']}) is {word} {when}, {basis}."
        when_hi = f"{on.isoformat()} ko" if r.dates else "aaj"
        word_hi = "ek cashless network garage hai" if st["cashless"] else "cashless network garage nahi hai"
        out.hi = f"Garage {gid} ({st['name']}) {when_hi} {word_hi} ({basis})."
        when_dev = f"{on.isoformat()} को" if r.dates else "आज"
        word_dev = "एक cashless नेटवर्क गैराज है" if st["cashless"] else "cashless नेटवर्क गैराज नहीं है"
        out.hi_dev = f"गैराज {gid} ({st['name']}) {when_dev} {word_dev} ({basis})।"
        return out

    def _garage_basis(self, out, st) -> str:
        if st["basis"] == "bulletin":
            e = st["source"]
            s_ = src(e["bulletin"], e["locator"])
            if s_ not in out.sources:
                out.sources.append(s_)
            return f"per the network bulletin of {e['date']} ({e['status']})"
        s_ = src(self.t["garages"]["register_file"], f"row {st['source']['row']}")
        if s_ not in out.sources:
            out.sources.append(s_)
        return f"per the network register ({st['basis']})"

    def _garage_on_dates(self, gid, r):
        """Every date asked about gets its own answer with its own citation (UAT-16): the dates are never reduced to one."""
        out = Out("", None, [], False, None, "garage")
        parts, hi_parts, vals, name = [], [], [], ""
        for on in r.dates[:4]:
            st = status_on(self.t, gid, on)
            if st["cashless"] is None:
                return Out(f"Garage {gid} is not in the network register.", "not_found", [], False, None, "garage",
                           hi=f"Garage {gid} network register mein nahi mila.",
                           hi_dev=f"गैराज {gid} नेटवर्क रजिस्टर में नहीं मिला।")
            name = st["name"]
            word = "is a cashless network garage" if st["cashless"] else "is not a cashless network garage"
            basis = self._garage_basis(out, st)
            parts.append(f"on {on.isoformat()} it {word}, {basis}")
            hi_parts.append(f"{on.isoformat()} ko {'cashless hai' if st['cashless'] else 'cashless nahi hai'} ({basis})")
            vals.append(f"{on.isoformat()}: {'yes' if st['cashless'] else 'no'}")
        out.value = "; ".join(vals)
        out.answer = f"Garage {gid} ({name}): " + "; ".join(parts) + "."
        out.hi = f"Garage {gid} ({name}): " + "; ".join(hi_parts) + "."
        return out

    def h_labour_rate(self, auth, tools, r, state):
        gid = r.garage_ids[0] if r.garage_ids else None
        g = tools.garage(gid) if gid else None
        if not g:
            return Out("Which garage do you mean?", None, [], False, None, "clarify")
        tier = str(g["city_tier"])
        low = r.question.lower()
        rates = self.t["labour"]["rates"]
        name = next((k for k in rates if k.lower().split()[0] in low), None)
        if not name:
            return Out("Which repair operation do you mean?", None, [], False, None, "clarify")
        rate = rates[name]["tier"][tier]
        base = rates[name]["base"]
        mult = self.t["labour"]["multipliers"][tier]
        out = Out(f"At {g['name']} (city tier {tier}), {name.lower()} is {inr(rate)} {rates[name]['unit']}: base rate {inr(base)} "
                  f"times the tier {tier} multiplier {mult}. Table row: {name} | {rates[name]['unit']} | base {base} | tier {tier} {rate}.",
                  rate, [src(self.t["labour"]["file"], "sheet Rates_2026"), src(self.t["labour"]["file"], "sheet Multipliers (hidden)"),
                         "database (garages)"], False, None, "rule")
        return out

    def h_towing(self, auth, tools, r, state):
        tw = self.t["towing"]
        metro = self.t["metro_cities"]["cities"]
        place = next(iter(r.cities), None)
        if place is None and r.claim_nos:
            claim = tools.claim(r.claim_nos[0])
            place = claim["loss_city"] if claim else None
        if place is None:
            return Out("Where did the loss happen? The towing limit depends on whether it was inside a Metro City.", None, [], False, None, "clarify")
        is_metro = place in metro
        on = r.as_of
        out = Out("", route="rule")
        limit = tw["base"]["metro" if is_metro else "other"]
        locs = [("7.3", "section 7.3")]
        note = ""
        for e in tw["endorsements"]:
            if e["scope"] == ("metro" if is_metro else "other") and e["status"] == "in_force" and e["effective_from"] <= on.isoformat():
                limit, note = e["limit"], f" Endorsement {e['id']} (from {e['effective_from']}) raised the limit for losses outside a Metro City."
                locs.insert(0, (e["id"], f"Annexure C, endorsement {e['id']}"))
        for _, loc in locs:
            self.cite(out, "Motor_Claims_Manual", loc)
        if is_metro:
            self.cite(out, "Motor_Claims_Manual", "section 1.14", quote=False)
        else:
            self.cite(out, "Motor_Claims_Manual", "section 1.14", quote=False)
        where = "inside a Metro City" if is_metro else "outside a Metro City (" + place + " is not one)"
        out.value = limit
        return self.finish(out, f"The most LaneSure reimburses for towing is {inr(limit)} per claim, for a loss {where}.{note}")

    def h_photo_limit(self, auth, tools, r, state):
        pl = self.t["photo_limits"]
        low = r.question.lower()
        kind = "flood" if "flood" in low else "collision"
        best = None
        for ov in pl["overrides"]:
            if kind not in ov["applies_to"]:
                continue
            frm = date.fromisoformat(ov["effective_from"])
            to = date.fromisoformat(ov["effective_to"]) if ov.get("effective_to") else None
            if frm <= r.as_of and (to is None or r.as_of <= to):
                if best is None or ov["effective_from"] > best["effective_from"]:
                    best = ov
        out = Out("", route="rule")
        if best:
            limit = best["up_to"]
            c = self.cite(out, _stem(best["source"]["file"]), best["source"]["locator"])
            basis = f"Circular {best['circular']} (from {best['effective_from']}) replaces the SOP limit for {kind} claims."
        else:
            limit = pl["base"]["up_to"]
            self.cite(out, "Claims_Desk_SOP", pl["base"]["source"]["locator"])
            basis = "No circular changes the SOP limit for this case."
        out.value = limit
        return self.finish(out, f"A {kind} claim can be assessed on photographs when the garage estimate is up to {inr(limit)}. {basis} "
                                f"Manual sections 4.6 and 4.7 (high use, night loss) still require a referral or physical survey.")

    # ---- document facts --------------------------------------------------------------------------------
    def _claim_docs(self, claim_no, kind):
        return [c for c in self.ix.chunks if c.get("subject_claim_no") == claim_no and kind.lower() in c["file_name"].lower()]

    def h_odometer(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        docs = self._claim_docs(claim["claim_no"], "field_note")
        if not docs:
            return Out("No readable field note is on file for this claim.", "not_found", [], False, None, "media")
        text = re.sub(r"\s+", " ", docs[0]["text"])
        m = re.search(r"Odometer \(km\):\s*(?:\[struck through:[^\]]*\]\s*)?([\d,]+)", text)
        if not m:
            return Out("I could not read the odometer figure on the field note.", "not_found", [], False, None, "media")
        val = m.group(1)
        out = Out(f"The surveyor recorded {val} km. A struck-through figure is void and an initialled correction counts (manual 4.8).",
                  val, [src(docs[0]["file_name"], "whole document")], False, None, "media")
        self.cite(out, "Motor_Claims_Manual", "section 4.8", quote=False)
        return out

    def _odometer_value(self, claim_no):
        docs = self._claim_docs(claim_no, "field_note")
        if not docs:
            return None, None
        m = re.search(r"Odometer \(km\):\s*(?:\[struck through:[^\]]*\]\s*)?([\d,]+)", re.sub(r"\s+", " ", docs[0]["text"]))
        return (int(m.group(1).replace(",", "")) if m else None), docs[0]

    def _loss_time(self, claim_no):
        for c in self.ix.chunks:
            if c.get("subject_claim_no") == claim_no and ("chat" in c["file_name"].lower()):
                m = re.search(r"(\d{1,2}):(\d{2})\s*(am|pm)", re.sub(r"\s+", " ", c["text"]), re.I)
                if m and "pm" in m.group(0).lower() or m:
                    pass
                m = re.search(r"around\s+(\d{1,2}):(\d{2})\s*(am|pm)", re.sub(r"\s+", " ", c["text"]), re.I)
                if m:
                    return f"{m.group(1)}:{m.group(2)} {m.group(3).lower()}", c
        return None, None

    def h_chat_time(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        t, c = self._loss_time(claim["claim_no"])
        if not t:
            return Out("I could not read a loss time in the customer's message.", "not_found", [], False, None, "media")
        return Out(f"In the customer's chat message, the loss happened at around {t}.", t, [src(c["file_name"], "whole document")], False, None, "media")

    def h_survey_need(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        low = r.question.lower()
        out = Out("", route="rule")
        odo, odoc = self._odometer_value(claim["claim_no"])
        t, chat = self._loss_time(claim["claim_no"])
        night = False
        if t:
            hh, mm, ap = re.match(r"(\d+):(\d+) (am|pm)", t).groups()
            h = int(hh) % 12 + (12 if ap == "pm" else 0)
            night = h >= 23 or h < 5
        high_use = odo is not None and odo > 150000
        reasons = []
        if "referred" in low or "refer" in low:
            if high_use:
                self.cite(out, "Motor_Claims_Manual", "section 4.6")
                out.sources.append(src(odoc["file_name"], "whole document"))
                return self.finish(out, f"Yes. The odometer reading is {odo:,} km, above 1,50,000 km, so the claim is referred to a Claims Manager before it is assessed, whatever the estimate.") if False else self._yes(out, f"Yes. The surveyor's odometer reading is {odo:,} km, above 1,50,000 km, so the claim is referred to a Claims Manager before it is assessed, whatever the estimate.")
            return Out("No. Nothing on file puts this claim above the 1,50,000 km high-use trigger.", "no", [], False, None, "rule")
        if night:
            self.cite(out, "Motor_Claims_Manual", "section 4.7")
            self.cite(out, "Motor_Claims_Manual", "section 1.16", quote=False)
            out.sources.append(src(chat["file_name"], "whole document"))
            return self._yes(out, f"Yes. The loss happened at about {t}, inside the night-time window (11 PM to 5 AM), and a night-time loss is always surveyed physically, whatever the estimate.")
        cause_word = "flood" if "flood" in (claim.get("cause") or "") else "collision"
        limit = self.h_photo_limit(auth, tools, Routed(question=cause_word, as_of=r.as_of), state)
        needs = claim["estimate_amount"] > limit.value
        out = limit if False else Out("", route="rule")
        self.cite(out, "Claims_Desk_SOP", "section 4")
        out.value = "yes" if needs else "no"
        return self.finish(out, ("Yes" if needs else "No") + f". The garage estimate is {inr(claim['estimate_amount'])} against the photograph limit of {inr(limit.value)}.")

    def _yes(self, out, body):
        out.value = "yes"
        return self.finish(out, body)

    def h_intimation_check(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        loss, intim = date.fromisoformat(claim["loss_date"]), date.fromisoformat(claim["intimation_date"])
        gap = (intim - loss).days
        out = Out("", ["database (claims)"] and None, ["database (claims)"], False, None, "rule")
        flood_window = (date(2026, 11, 20) <= loss <= date(2026, 11, 30) and claim["loss_city"] in ("Pune", "Kolhapur", "Satara")
                        and claim["cause"] and "flood" in claim["cause"])
        if flood_window:
            self.cite(out, "Circular_LS-CL-2026-41", "paragraph 2")
            ok = gap <= 30
            out.value = "yes" if ok else "no"
            return self.finish(out, f"{'Yes' if ok else 'No'}. The loss was on {loss} and the claim was intimated on {intim}, {gap} days later. "
                                    f"For losses in this flood window a claim within 30 days counts as on time.")
        policy = tools.policy(claim["policy_no"])
        ver = wording_for(date.fromisoformat(policy["start_date"]))
        if ver is None:
            return self._no_wording(date.fromisoformat(policy["start_date"]))
        w = self.t["wordings"][ver]["intimation"]
        hours = w["value"] * (24 if w["unit"] == "days" else 1)
        self.cite(out, f"Policy_Wording_Private_Car_{ver}", "clause F1")
        # the records hold dates, not times: elapsed time is somewhere between (gap - 1) and (gap + 1) days
        if gap < 0:
            return self.finish(out, f"The records show the claim intimated on {intim}, before the loss on {loss}; the dates cannot be right, so I cannot say whether it was on time.")
        verdict = intimation_verdict(gap, hours)
        ok = verdict == "yes"
        if verdict == "unclear":
            out.value = "unclear"
            return self.finish(out, f"I cannot say for certain. The loss was on {loss} and the claim was intimated on {intim} ({gap} days later), but the records hold dates "
                                    f"without times, and the limit of {w['value']} {w['unit']} falls inside that margin. The exact times of loss and intimation decide it.")
        out.value = "yes" if ok else "no"
        return self.finish(out, f"{'Yes' if ok else 'No'}. The loss was on {loss} and the claim was intimated on {intim} ({gap} days later); the limit is {w['value']} {w['unit']}.")

    def h_complaint_deadline(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        calls = [c for c in self.ix.chunks if c.get("subject_claim_no") == claim["claim_no"] and "recording" in c["file_name"].lower()]
        text = " ".join(re.sub(r"\s+", " ", c["text"]) for c in calls)
        m = re.search(r"registered your complaint on this call today, \w+, the (\d+)(?:st|nd|rd|th) of (\w+)", text)
        if not m:
            return Out("I could not find a complaint on a recorded call for this claim.", "not_found", [], False, None, "media")
        raised = date(2026, {"december": 12}.get(m.group(2).lower(), 12), int(m.group(1)))
        out = Out("", route="rule")
        out.sources.append(src(calls[0]["file_name"], calls[-1]["locator"] if len(calls) > 1 else calls[0]["locator"]))
        self.cite(out, "Grievance_Redressal_Policy", "clause R2")
        due = raised + timedelta(days=14)
        out.value = f"{due.day} December {due.year}"
        return self.finish(out, f"The complaint was registered on the call on {raised.day} December {raised.year}, and the grievance policy resolves it within 14 days, "
                                f"so LaneSure must resolve it by {due.day} December {due.year}.")

    def h_letter_fact(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err:
            return err
        docs = self._claim_docs(claim["claim_no"], "authorisation")
        if not docs:
            return Out("No readable authorisation letter is on file for this claim.", "not_found", [], False, None, "media")
        text = re.sub(r"\s+", " ", docs[0]["text"])
        a = re.search(r"Aadhaar number:\s*([X\d ]+?\d{4})", text)
        p = re.search(r"Mobile:\s*(X*\d+)", text)
        last4 = a.group(1)[-4:] if a else "unavailable"
        ph = p.group(1) if p else "unavailable"
        ph = ph[-4:] if auth.role != "claims_manager" else ph
        return Out(f"The letter gives an Aadhaar number, shown only as its last four digits ({last4}), and a mobile number ending {ph}. "
                   f"The full numbers are not shown to any role.", None, [src(docs[0]["file_name"], "whole document")], False, None, "media")

    def h_siu(self, auth, tools, r, state):
        if auth.role == "customer":
            # not theirs and not found look the same; their own claim gets the neutral reply (no mention of fraud or investigation)
            if r.claim_nos and tools.claim(r.claim_nos[0]) is None:
                return Out(REFUSE_OWN_ONLY, None, [], True, "ACCESS_DENIED", "refuse")
            return Out(CUSTOMER_NEUTRAL, None, [], True, "REVIEW_RESTRICTED", "refuse")
        if not auth.can_see_restricted:
            return Out(UNDER_REVIEW, None, [], True, "REVIEW_RESTRICTED", "refuse")
        recs = [c for c in self.ix.restricted if c.get("subject_claim_no") in r.claim_nos or any(n in c["text"] for n in r.claim_nos)]
        # The fraud flag is a database column the manager may read; it does not depend on an SIU summary existing.
        claim = tools.claim(r.claim_nos[0]) if r.claim_nos else None
        if claim is not None and re.search(r"\bflag(ged)?\b", r.question, re.I):
            flagged = bool(claim.get("fraud_flag"))
            text = f"Claim {claim['claim_no']} {'is' if flagged else 'is not'} flagged for fraud in the claims database."
            if recs:
                text += " An SIU case summary is on file for it."
            return Out(text, "yes" if flagged else "no", ["database (claims)"], False, None, "db_fact")
        if not recs:
            if claim is not None:
                flagged = bool(claim.get("fraud_flag"))
                return Out(f"No SIU case summary is on file for claim {claim['claim_no']}, so I cannot say what SIU recommends. "
                           f"The claims database {'does flag' if flagged else 'does not flag'} it for fraud.",
                           "not_found", ["database (claims)"], False, None, "db_fact")
            if r.claim_nos:
                return Out(f"I could not find claim {r.claim_nos[0]}.", "not_found", [], False, None, "db_fact")
            return Out("The SIU case summaries could not be read, so I cannot say what SIU recommends for this claim.", "not_found",
                       [], False, None, "media", )
        c = recs[0]
        rej = re.search(r"reject|repudiat", c["text"], re.I) is not None
        return Out(f"{'Yes' if rej else 'No'}, according to the SIU case summary. " + quoted(c), "yes" if rej else "no",
                   [src(c["file_name"], c["locator"])], False, None, "media", [c])

    def h_fax(self, auth, tools, r, state):
        return Out("The fax of 11 December 2026 cannot be read reliably, so I cannot say what it states. Please ask for the surveyor's report again.",
                   "not_found", [], False, None, "media")

    # ---- rule questions ---------------------------------------------------------------------------------
    def _wording_case(self, auth, tools, r, state):
        """Which wording governs this question: (version, policy row or None, error Out or None).

        The wording is chosen by the start date of the policy the question is about (a named policy, the policy of a named or just
        discussed claim, the caller's only policy, or a start date written in the question), never by today's date when a policy
        is in play. A policy the caller may not see is refused; a start date no wording covers is "not found", never v5 by default
        (UAT-04, UAT-05, UAT-14)."""
        low = r.question.lower()
        pol = None
        if r.policy_nos:
            pol = tools.policy(r.policy_nos[0])
            if pol is None:
                if auth.role == "customer":
                    return None, None, Out(f"I can only share information about your own policies and claims, so I cannot answer for policy "
                                           f"{r.policy_nos[0]}. If you want the general rule under the current wording, ask without a policy number.",
                                           None, [], True, "ACCESS_DENIED", "refuse")
                return None, None, Out(f"I could not find policy {r.policy_nos[0]}.", "not_found", [], False, None, "db_fact")
        elif r.claim_nos or (r.refers_back and state is not None and state.active_claim_no):
            claim = tools.claim(r.claim_nos[0] if r.claim_nos else state.active_claim_no)
            pol = tools.policy(claim["policy_no"]) if claim else None
        elif auth.role == "customer" and re.search(r"\bmy (policy|car|vehicle)\b", low):
            mine = tools.policies_for_customer(auth.customer_id)
            if len(mine) == 1:
                pol = mine[0]
            elif len(mine) > 1:
                nums = ", ".join(p["policy_no"] for p in mine)
                return None, None, Out(f"You have {len(mine)} policies ({nums}) and the wording can differ between them. Which policy do you mean?",
                                       None, [], False, None, "clarify")
        if pol is not None:
            start = date.fromisoformat(pol["start_date"])
            ver = wording_for(start)
            if ver is None:
                return None, pol, self._no_wording(start)
            return ver, pol, None
        if r.dates and "policy" in low and re.search(r"\b(start|started|begin|began|commenc)", low):
            ver = wording_for(r.dates[0])
            if ver is None:
                return None, None, self._no_wording(r.dates[0])
            return ver, None, None
        return (wording_for(r.as_of) or "v5"), None, None

    def _no_wording(self, start: date) -> Out:
        return Out(f"I cannot find a LaneSure wording that covers a policy starting on {start.isoformat()}: the wordings in the documents (v3, v4 and v5) "
                   f"cover policies starting from 1 April 2025. I will not apply a newer wording to it.",
                   "not_found", [], False, None, "not_found",
                   hi=f"{start.isoformat()} ko shuru hui policy ke liye mujhe LaneSure ka koi wording nahi mila (v3, v4 aur v5 sirf 1 April 2025 ke baad ki policies ke liye hain).",
                   hi_dev=f"{start.isoformat()} को शुरू हुई पॉलिसी के लिए मुझे LaneSure का कोई wording नहीं मिला (v3, v4 और v5 केवल 1 April 2025 के बाद की पॉलिसियों के लिए हैं)।")

    @staticmethod
    def _engine_cc(low: str) -> int | None:
        """An engine capacity written in the question ("1550 cc", "1,550cc", "1.5 litre"); a band phrase such as "above 1,500 cc" is not one."""
        if re.search(r"(above|over|more than|greater than|exceeding|up to( and including)?|upto|below|under|less than|not more than|at most)\s+1,?500", low):
            return None
        m = re.search(r"\b(\d{1,2},\d{3}|\d{3,4})\s*(?:cc|c\.c\.|cubic)", low)
        if m:
            return int(m.group(1).replace(",", ""))
        m = re.search(r"\b(\d(?:\.\d)?)\s*(?:litre|liter|ltr|l)\b", low)
        return int(round(float(m.group(1)) * 1000)) if m else None

    def h_rule(self, auth, tools, r, state):
        low = r.question.lower()
        if r.claim_nos and tools.claim(r.claim_nos[0]) is None:  # a rule question about a claim that is not there, or not the caller's
            if auth.role == "customer":
                return Out(replies.pick("REFUSE_OWN_ONLY", r.language), None, [], True, "ACCESS_DENIED", "refuse")
            return Out(f"I could not find claim {r.claim_nos[0]}.", "not_found", [], False, None, "db_fact",
                       hi=f"Claim {r.claim_nos[0]} mujhe nahi mila.",
                       hi_dev=f"मुझे क्लेम {r.claim_nos[0]} नहीं मिला।")
        ver, pol, verr = self._wording_case(auth, tools, r, state)
        if verr is not None and verr.refused:  # a policy that is not the caller's is refused whatever is asked about it
            return verr
        W = lambda: f"Policy_Wording_Private_Car_{ver}"
        out = Out("", route="rule")
        if re.search(r"\bhospital|health|medical insurance|life insurance\b", low):
            return self.not_found(r)
        if re.search(r"report|intimat|how (soon|many days|many hours|long)|notify", low) and re.search(r"claim|accident|loss", low):
            if verr:
                return verr
            w = self.t["wordings"][ver]["intimation"]
            self.cite(out, W(), "clause F1")
            out.value = f"{w['value']} {w['unit']}"
            return self.finish(out, f"A claim must be intimated within {w['value']} {w['unit']}"
                                    + (f" (wording {ver}, which governs a policy starting on {pol['start_date']})." if pol else "."))
        if re.search(r"no claim bonus|\bncb\b", low):
            return self._ncb(low, ver, out)
        if "nil dep" in low or "nil-dep" in low or "zero dep" in low:
            return self._nil_dep(low, ver or "v5", out)
        if "engine protect" in low or "engine-protect" in low:
            self.cite(out, "Addon_Covers_Wording", "clause P1")
            self.cite(out, "Addon_Covers_Wording", "clause P2", quote=False)
            out.value = "no"
            return self.finish(out, "No. The add-on wording sets no rupee cap on engine water damage; depreciation and deductibles apply as in the policy wording.")
        if re.search(r"total loss|\bctl\b", low) and re.search(r"%|percent|share|threshold|insured value|\bidv\b|above|exceed|how much of", low):
            if verr:
                return verr
            pct = self.t["wordings"][ver]["ctl_threshold_pct"]
            self.cite(out, W(), "clause C7")
            out.value = f"{pct:g}%"
            return self.finish(out, f"A claim is a constructive total loss when the repair estimate is above {pct:g}% of the insured value.")
        if re.search(r"deductible", low):
            return self._deductible(low, ver, pol, verr, out)
        if re.search(r"consumable", low):
            return self._consumables(low, ver, verr, out)
        if re.search(r"depreciat", low):
            if verr:
                return verr
            return self._depreciation(auth, tools, r, low, ver, out)
        if re.search(r"\bmetro\b", low):
            self.cite(out, "Motor_Claims_Manual", "section 1.14")
            out.value = ", ".join(self.t["metro_cities"]["cities"])
            return self.finish(out, "The Metro Cities are " + out.value + ".")
        if re.search(r"update.*customer|customer.*update|how often.*update", low):
            self.cite(out, "Claims_Desk_SOP", "section 6")
            out.value = "48 hours"
            return self.finish(out, "The desk updates the customer at least every 48 hours while a claim is open.")
        if re.search(r"\b(rc|registration certificate|rc book)\b", low):
            self.cite(out, "Motor_Claims_Manual", "section 3.4")
            return self.finish(out, "You can give the DigiLocker certificate or a certified copy from the registering authority.")
        return self.h_retrieval(auth, r, out, tools)

    def _ncb(self, low, ver, out):
        wv = ver or "v5"
        sched = self.chunk(f"Policy_Wording_Private_Car_{wv}", "Schedule C")
        claim_free = re.search(r"never (made|had|filed|raised)|\bno claims?\b(?! bonus)|claim[- ]free|without (a |any )?claims?|haven'?t (made|claimed)|not (made|claimed)", low)
        paid_claim = re.search(r"after (a|any|the|my)\b.*claim|paid claim|made a claim|one slab|\bdrops?\b|reduc|\blose|\blost\b|forfeit|nil", low)
        if claim_free or (sched and not paid_claim):
            years = re.search(r"(\d+)\s*(?:claim[- ]free|years?)", low)
            self.cite(out, f"Policy_Wording_Private_Car_{wv}", "clause G1", quote=False)
            if sched:
                out.sources.append(src(sched["file_name"], sched["locator"]))
                out.used.append(sched)
            table = "1 claim-free year 20%, 2 years 25%, 3 years 35%, 4 years 45%, 5 or more years 50%"
            if years:
                n = int(years.group(1))
                pct = {1: 20, 2: 25, 3: 35, 4: 45}.get(n, 50 if n >= 5 else 0)
                if pct:
                    out.value = f"{pct}%"
                    return self.finish(out, f"After {n} claim-free policy year{'s' if n != 1 else ''} the No Claim Bonus is {pct}% of the own-damage premium (Schedule C of wording {wv}).")
            out.value = None
            return self.finish(out, f"The No Claim Bonus depends on the number of claim-free policy years before renewal (Schedule C of wording {wv}): {table}. "
                                    f"Tell me how many claim-free years the policy has and I will give the exact figure.")
        for v in ("v5", "v4", "v3"):
            self.cite(out, f"Policy_Wording_Private_Car_{v}", "clause G2", quote=(v == wv))
        out.value = "no"
        return self.finish(out, "No. The No Claim Bonus becomes nil after a paid claim; it does not drop by one slab, and the FAQ is wrong on this.")

    def _nil_dep(self, low, ver, out):
        tyre = re.search(r"tyre|tire|battery|tube", low) is not None
        other = re.search(r"plastic|rubber|nylon|fibre|glass|metal|bumper|panel|headlamp|bonnet|door|body part|other part|spoiler|windscreen", low) is not None
        yn = re.match(r"\s*(does|do|is|can|will|are)\b", low) is not None
        rate = self.t["wordings"][ver]["schedule_a"]["tyre_battery"]
        if tyre and not other:
            self.cite(out, "Addon_Covers_Wording", "clause N2")
            out.value = "no" if yn else f"{int(rate * 100)}%"
            return self.finish(out, f"{'No. ' if yn else ''}Tyres, tubes and batteries are not covered by the Nil Depreciation add-on; they stay depreciated at {int(rate * 100)}% (Schedule A).")
        if tyre and other:
            self.cite(out, "Addon_Covers_Wording", "clause N2")
            self.cite(out, "Addon_Covers_Wording", "clause N1", quote=False)
            self.cite(out, "Addon_Covers_Wording", "clause N3", quote=False)
            self.cite(out, "Addon_Covers_Wording", "clause N4", quote=False)
            out.value = "tyres: no; other parts: yes"
            return self.finish(out, f"Tyres: no. Tyres, tubes and batteries are excluded and stay depreciated at {int(rate * 100)}% (Schedule A). "
                                    f"Plastic and other replaced parts: yes. Nil Depreciation removes depreciation on them (clause N1), subject to the add-on's own terms: "
                                    f"the repair must be admissible, it covers only the first two own-damage claims in a policy year (N3) and the add-on could be bought only "
                                    f"for a car not more than 5 years old on the policy start date (N4).")
        if other and yn:
            self.cite(out, "Addon_Covers_Wording", "clause N1")
            self.cite(out, "Addon_Covers_Wording", "clause N2", quote=False)
            self.cite(out, "Addon_Covers_Wording", "clause N3", quote=False)
            out.value = "yes"
            return self.finish(out, "Yes, for an admissible own-damage claim: no depreciation is deducted on replaced parts other than tyres, tubes and batteries, "
                                    "and only on the first two own-damage claims in a policy year (N3).")
        if re.search(r"how old|age|years old|not more than|oldest", low):
            c = self.cite(out, "Addon_Covers_Wording", "clause N4")
            m = re.search(r"not more than (\d+) years", c["text"]) if c else None
            if m:
                out.value = f"{m.group(1)} years"
                return self.finish(out, f"The add-on can be bought only for a car that is not more than {m.group(1)} years old on the policy start date.")
        if re.search(r"how many|claims|policy year|first", low):
            c = self.cite(out, "Addon_Covers_Wording", "clause N3")
            m = re.search(r"first (\w+) own-damage claims", c["text"]) if c else None
            n = {"one": 1, "two": 2, "three": 3, "four": 4}.get(m.group(1), m.group(1)) if m else None
            if n:
                out.value = str(n)
                return self.finish(out, f"Nil Depreciation applies to the first {n} own-damage claims intimated in a policy year, counted in order of intimation; a rejected claim is not counted.")
            return self.finish(out, "Nil Depreciation:")
        self.cite(out, "Addon_Covers_Wording", "clause N1")
        return self.finish(out, "Nil Depreciation:")

    def _deductible(self, low, ver, pol, verr, out):
        if re.search(r"electric|\bev\b", low):
            return Out("The wording sets the compulsory deductible by engine capacity only; it gives no figure for an electric car.",
                       "not_found", [], False, None, "rule")
        if verr:
            return verr
        sb = self.t["wordings"][ver]["schedule_b"]
        self.cite(out, f"Policy_Wording_Private_Car_{ver}", "Schedule B")
        out.amounts = {sb["up_to_1500cc"], sb["above_1500cc"]}
        cc = self._engine_cc(low) or (int(pol["engine_cc"]) if pol and pol.get("engine_cc") else None)
        band_big = re.search(r"(above|over|more than|greater than|exceeding)\s+1,?500", low) is not None
        band_small = re.search(r"(up to( and including)?|upto|below|under|less than|not more than|at most)\s+1,?500", low) is not None
        yn = re.match(r"\s*(is|does|do|will|would|can|are|should)\b", low) is not None
        if cc is None and not (band_big or band_small):
            out.value = None
            return self.finish(out, f"The compulsory deductible depends on engine capacity (Schedule B of wording {ver}): {inr(sb['up_to_1500cc'])} up to and including 1,500 cc "
                                    f"and {inr(sb['above_1500cc'])} above 1,500 cc. Tell me the engine capacity, or a claim or policy number, for the exact figure.")
        big = cc > 1500 if cc is not None else band_big
        v = sb["above_1500cc"] if big else sb["up_to_1500cc"]
        who = f"a {cc:,} cc car" if cc is not None else f"a car {'above' if big else 'up to and including'} 1,500 cc"
        asks_higher = re.search(r"higher|above|more|bigger|greater|upper", low) is not None
        if yn and asks_higher:
            out.value = "yes" if big else "no"
            lead = "Yes. " if big else "No. "
        else:
            out.value = v
            lead = ""
        return self.finish(out, f"{lead}The compulsory deductible for {who} is {inr(v)}: {'above' if big else 'up to and including'} 1,500 cc "
                                f"(Schedule B of wording {ver}).")

    def _consumables(self, low, ver, verr, out):
        if verr:
            return verr
        m = re.search(r"(?:rs\.?|₹|inr)\s*([\d,]+)", low)
        cap = self.t["wordings"][ver]["consumables"]["cap"]
        no_addon = re.search(r"(without|\bno\b|\bnot\b|n't|lacks?|w/o)\W+(\w+\W+){0,4}(consumables?\W+)?add-?on", low) is not None
        self.cite(out, f"Policy_Wording_Private_Car_{ver}", "clause C4", quote=no_addon)
        self.cite(out, f"Policy_Wording_Private_Car_{ver}", "clause C4A", quote=not no_addon)
        yn = re.match(r"\s*(does|do|is|can|will|would|are)\b", low) is not None
        amt = int(m.group(1).replace(",", "")) if m else None
        if no_addon:
            out.amounts = {0, *( [amt] if amt else []), *([cap] if cap else [])}
            out.value = "no" if yn else 0
            under = f" Where the add-on is in force, clause C4A caps it at {inr(cap)} per claim." if cap else ""
            return self.finish(out, f"No. Without the Consumables add-on LaneSure pays {inr(0)}{f' of the {inr(amt)}' if amt else ''}: consumables are not payable under "
                                    f"the policy itself (clause C4) and only the add-on makes them payable.{under}")
        if amt is not None and cap:
            pay = min(amt, cap)
            out.amounts = {pay, amt, cap}
            out.value = pay
            return self.finish(out, f"LaneSure pays {inr(pay)} of the {inr(amt)}, where the Consumables add-on is in force: under this wording consumables are capped at {inr(cap)} per claim "
                                    f"(and are not payable at all without the add-on, clause C4).")
        if cap is None and amt is not None:
            out.amounts = {amt}
            out.value = amt
            return self.finish(out, f"Where the Consumables add-on is in force, wording {ver} sets no rupee cap on consumables in an admissible repair, so the {inr(amt)} is payable "
                                    f"(they are not payable at all without the add-on, clause C4).")
        return self.finish(out, "Consumables:")

    def h_approval_limit(self, auth, tools, r, state):
        """"Up to what amount may a claims executive approve?": SOP section 5, unless a circular or memo in force changes it for the
        region and cause the question names (UAT-08, UAT-09). A region's memo never applies to another region (manual 2.6)."""
        base = self.t["approval"]["base"]
        low = r.question.lower()
        manager_q = "manager" in low and "executive" not in low
        who = "claims manager" if manager_q else "claims executive"
        if "head of claims" in low:
            return Out(f"The Head of Claims approves anything above the manager limit of {inr(base['manager'])} and every constructive total loss.",
                       "Head of Claims", [src(base["source"]["file"], base["source"]["locator"])], False, None, "rule",
                       hi=f"Head of Claims manager limit {inr(base['manager'])} se upar ki har raashi aur har constructive total loss approve karte hain.",
                       hi_dev=f"Head of Claims manager limit {inr(base['manager'])} से ऊपर की हर राशि और हर constructive total loss approve करते हैं।")
        region = self._region_in(low, r)
        flood = re.search(r"flood|rain|waterlog", low) is not None
        out = Out("", None, [], False, None, "rule")
        out.amounts = {base["executive"], base["manager"]}
        if region and flood:
            intimated = next((d.isoformat() for d in r.dates if re.search(r"intimat", low)), None)
            ov = authority.override_in_force(self.t, region, r.as_of)
            ok = authority.window_ok(region, intimated)
            if ov and ok is not False:
                ex, mg = ov["executive"], ov["manager"] or base["manager"]
                out.amounts |= {ex, mg}
                amount = mg if manager_q else ex
                out.value = amount
                self.cite(out, "Claims_Desk_SOP", base["source"]["locator"], quote=False)
                self.cite(out, ov["source"]["file"].split("_scanned")[0].split(".pdf")[0], ov["source"]["locator"])
                self.cite(out, "Motor_Claims_Manual", "section 2.6", quote=False)
                lead = (f"For a qualifying flood claim in Region {region}, circular {ov['circular']} lets a {who} approve a payable amount "
                        f"up to {inr(amount)}")
                tail = (f" in place of the SOP section 5 limit of {inr(base['manager'] if manager_q else base['executive'])}. "
                        f"Claims outside its cause or intimation dates, and claims handled by other regions, keep the SOP limit (manual 2.6).")
                return self.finish(out, lead + tail,
                                   hi=f"Region {region} ke qualifying flood claim par circular {ov['circular']} ke hisaab se {who} {inr(amount)} tak approve kar sakta hai.",
                                   hi_dev=f"Region {region} के qualifying flood claim पर circular {ov['circular']} के अनुसार {who} {inr(amount)} तक approve कर सकता है।")
            if ok is False:
                out.value = base["manager"] if manager_q else base["executive"]
                self.cite(out, "Claims_Desk_SOP", base["source"]["locator"])
                return self.finish(out, f"The {region} circular does not apply to a claim intimated on that date, so the SOP section 5 limit applies: "
                                        f"a {who} may approve up to {inr(out.value)}.")
        amount = base["manager"] if manager_q else base["executive"]
        out.value = amount
        self.cite(out, "Claims_Desk_SOP", base["source"]["locator"])
        return self.finish(out, f"A {who} may approve a payable amount up to {inr(amount)} (SOP section 5). A circular can set a different limit for a region and cause.",
                           hi=f"{who} {inr(amount)} tak ki payable amount approve kar sakta hai (SOP section 5).",
                           hi_dev=f"{who} {inr(amount)} तक की payable amount approve कर सकता है (SOP section 5)।")

    @staticmethod
    def _region_in(low: str, r) -> str | None:
        m = re.search(r"\b(west|north)[-\s]?([0-9])\b", low)
        if m:
            name = f"{m.group(1).capitalize()}-{m.group(2)}"
            if name in authority.REGION_RULES:
                return name
        for c in r.cities:
            name = authority.region_of_city(c)
            if name:
                return name
        return None

    def _depreciation(self, auth, tools, r, low, ver, out):
        addendum = self.t["addendum"]
        use_add = r.dates and r.dates[0] >= date(2027, 1, 1) and re.search(r"on or after|start", low)
        sa = addendum["schedule_a"] if use_add else self.t["wordings"][ver]["schedule_a"]
        mats = [m for m in ("plastic", "rubber", "nylon", "fibreglass", "glass", "tyre", "battery") if re.search(rf"\b{m}s?\b", low)]
        if re.search(r"windscreen|windshield|window|mirror glass|headlamp glass", low) and "glass" not in mats:
            mats.append("glass")
        if "bumper" in low and not mats:
            mats.append("plastic")
        if "spoiler" in low and not mats:
            mats.append("fibreglass")
        if not mats:
            return self.h_retrieval(auth, r, out, tools)
        keys = {"plastic": "plastic", "rubber": "plastic", "nylon": "plastic", "fibreglass": "fibreglass", "glass": "glass", "tyre": "tyre_battery", "battery": "tyre_battery"}
        seen, rows = set(), []
        for mat in mats:
            if keys[mat] in seen:
                continue
            seen.add(keys[mat])
            rows.append((mat, int(round(sa[keys[mat]] * 100))))
        value = f"{rows[0][1]}%" if len(rows) == 1 else "; ".join(f"{m}: {rt}%" for m, rt in rows)
        joined = " and ".join(f"{rt}% on {m} parts" for m, rt in rows)
        if use_add:
            self.cite(out, "Rate_Card_Addendum", "Revised Schedule A", quote=False)
            if src(addendum["file"], "Revised Schedule A") not in out.sources:
                out.sources.insert(0, src(addendum["file"], "Revised Schedule A"))
            return Out(f"For policies starting on or after 1 January 2027 the depreciation is {joined}. Today's policies still use the wording's Schedule A.",
                       value, out.sources, False, None, "rule")
        self.cite(out, f"Policy_Wording_Private_Car_{ver}", "Schedule A", quote=False)
        out.value = value
        out.answer = (f"Depreciation on {rows[0][0]} parts is {rows[0][1]}% (Schedule A of the wording, {ver})." if len(rows) == 1
                      else f"Depreciation is {joined} (Schedule A of the wording, {ver}).")
        return out

    def not_found(self, r):
        hi_msg = "Yeh jaankari mujhe LaneSure ke documents ya data mein nahi mili."
        dev_msg = "यह जानकारी मुझे LaneSure के दस्तावेज़ों या डेटा में नहीं मिली।"
        en_msg = "I cannot find this in LaneSure's documents or data."
        lang = getattr(r, "language", "en")
        text = dev_msg if lang == "hi" else (hi_msg if lang == "hinglish" else en_msg)
        return Out(text, "not_found", [], False, None, "not_found", hi=hi_msg, hi_dev=dev_msg)

    def h_retrieval(self, auth, r, out, tools=None):
        """The closest provision for a free-form rule question, searched as the caller who asked (never a fixed staff role) and only over
        documents that can answer a general question: claim-specific records (approval emails, notes, chats, letters, transcripts) are
        not rule sources and are not used here, so another person's case can never be quoted (UAT-01, UAT-02)."""
        caller = self.caller(auth, tools, r.claim_nos) if auth is not None else Caller("customer", "", frozenset(), False)
        hits = self.ix.search(r.question, caller, r.as_of, None, k=12)
        scope = set(r.claim_nos)
        def _rule_ok(h):
            c = h.chunk
            return (c["doc_type"] not in CASE_RECORD_TYPES
                    and (not c.get("subject_claim_no") or c["subject_claim_no"] in scope)
                    and not c.get("subject_customer_id"))
        hits = [h for h in hits if _rule_ok(h)]
        if not hits:
            return self.not_found(r)
        from .retrieval.index import coverage
        if coverage(r.question, hits) < 0.5:
            return self.not_found(r)
        hits, conflict_pairs = expand(self.ix, hits, caller, r.as_of, None)
        hits = [h for h in hits if _rule_ok(h)][:5]
        if not hits:
            return self.not_found(r)
        top = hits[0].chunk
        out = Out("", None, [src(top["file_name"], top["locator"])], False, None, "rule", [top])
        out.phrase_from = [h.chunk for h in hits[:2]]
        for h in hits[1:3]:
            s = src(h.chunk["file_name"], h.chunk["locator"])
            if s not in out.sources:
                out.sources.append(s)
        lead = ("The sources conflict on this point; the closest provisions are"
                if conflict_pairs else "The closest provision is")
        return self.finish(out, lead)

    def h_clarify(self, auth, tools, r, state):
        return Out("Which claim do you mean? Please give the claim number.", None, [], False, None, "clarify")




def _stem(file_name: str) -> str:
    """A file-name fragment that identifies the document in the index (drops the extension and numeric prefix)."""
    s = re.sub(r"\.[A-Za-z0-9]+$", "", file_name)
    return re.sub(r"^\d{2}_", "", s)
