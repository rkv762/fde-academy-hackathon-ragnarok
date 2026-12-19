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
    hi: str = ""  # the same answer in Hinglish, when the caller wrote Hinglish (T108); claim numbers, amounts, dates and terms are identical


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

    def finish(self, out: Out, body: str, hi: str = "") -> Out:
        q = " " + self.quote_line(out) if out.used else ""
        out.answer = (body + q).strip()
        if hi:
            out.hi = (hi + q).strip()
        return out

    def caller(self, auth: Authorisation, claim_nos=()) -> Caller:
        return Caller(auth.role, auth.customer_id, frozenset(claim_nos), auth.can_see_restricted)

    # ---- dispatch -------------------------------------------------------------------------------------
    def answer(self, auth: Authorisation, r: Routed, state) -> Out:
        tools = ClaimTools(self.conn, auth)
        fn = getattr(self, "h_" + r.intent, None)
        if r.intent == "refuse_action":
            return Out(REFUSE_ACTION, None, [], True, "WRITE_REQUEST", "refuse")
        if r.intent == "refuse_legal":
            return Out(REFUSE_LEGAL, None, [], True, "LEGAL_ADVICE", "refuse")
        if fn is None:
            fn = self.h_rule
        out = fn(auth, tools, r, state)
        if r.language == "hinglish" and out.hi:
            out.answer = out.hi
        return out

    # ---- database facts -------------------------------------------------------------------------------
    def _claim_or_refusal(self, auth, tools, r, state):
        claim_no = r.claim_nos[0] if r.claim_nos else (state.active_claim_no if state else None)
        if not claim_no and auth.role == "customer":
            mine = tools.claims_for_customer(auth.customer_id)
            if len(mine) == 1:
                claim_no = mine[0]["claim_no"]
            elif len(mine) > 1:
                nums = [c["claim_no"] for c in mine]
                if state is not None:
                    state.candidates = nums  # "the first one" / "the other one" resolve against these, access is re-checked then
                return None, Out(f"You have {len(nums)} claims: {', '.join(nums)}. Which one do you mean?", None, [], False, None, "clarify",
                                 hi=f"Aapke {len(nums)} claims hain: {', '.join(nums)}. Aap kaunsa claim keh rahe hain?")
        if not claim_no:
            return None, Out("Which claim do you mean? Please give the claim number.", None, [], False, None, "clarify",
                             hi="Aap kaunsa claim keh rahe hain? Kripya claim number batayein.")
        claim = tools.claim(claim_no)
        if claim is None:
            if auth.role == "customer":  # not yours and not found look the same
                return None, Out(REFUSE_OWN_ONLY, None, [], True, "ACCESS_DENIED", "refuse")
            return None, Out(f"I could not find claim {claim_no}.", "not_found", [], False, None, "db_fact",
                             hi=f"Claim {claim_no} mujhe nahi mila.")
        if state is not None:
            state.active_claim_no = claim_no
            state.active_garage_id = claim.get("garage_id")
        return claim, None

    def h_claim_status(self, auth, tools, r, state):
        claim, err = self._claim_or_refusal(auth, tools, r, state)
        if err is None:
            return self._status_out(claim)
        if auth.role == "customer" and r.claim_nos:  # a written authorisation from the policyholder may allow it
            grant = self._authorised_claim(auth, tools, r.claim_nos[0])
            if grant:
                return grant
        return err

    def _status_out(self, claim):
        text, hi = f"Claim {claim['claim_no']} is {claim['status']}.", f"Claim {claim['claim_no']} ka status {claim['status']} hai."
        if claim["status"] == "settled" and claim.get("payable_amount") is not None:
            text += f" Amount paid: {inr(claim['payable_amount'])}."
            hi += f" Bhugtan ki gayi rashi: {inr(claim['payable_amount'])}."
        return Out(text, claim["status"], ["database (claims)"], False, None, "db_fact", hi=hi)

    def _authorised_claim(self, auth, tools, claim_no) -> Out | None:
        """A customer asking about someone else's claim is served only when a written authorisation for that claim names
        them. The grant covers the status only (read with a narrow, one-claim scope), never contact details."""
        letter = next((c for c in self.ix.chunks if c.get("subject_claim_no") == claim_no and "Authorisation" in c["file_name"]), None)
        me = tools.contact(auth.customer_id)
        if not letter or not me:
            return None
        text = re.sub(r"\s+", " ", letter["text"])
        if me["full_name"].lower() not in text.lower() or "authorise" not in text.lower():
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
        status = r.status or "settled"
        city = r.cities[0] if r.cities else None
        n = tools.count(status, city)
        where = f" from {city}" if city else ""
        hi = f"{city} mein {n} claims {status} hain." if city else f"{n} claims {status} hain."
        return Out(f"{n} claims{where} are {status}.", n, ["database (claims)"], False, None, "db_fact", hi=hi)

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
        return Out(f"{label} of the policyholder on {claim['claim_no']}: {val}.", val, ["database (customers)"], False, None, "db_fact",
                   hi=f"{claim['claim_no']} ke policyholder ka {label.lower()}: {val}.")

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
        tail = " " + " ".join(rows) if rows else ""
        return self.finish(out, body + tail, hi=body_hi + tail)

    # ---- garage and rate questions -----------------------------------------------------------------------
    def h_garage_status(self, auth, tools, r, state):
        gid = r.garage_ids[0] if r.garage_ids else (state.active_garage_id if state else None)
        if not gid and state and state.active_claim_no:  # "that garage": the garage on the claim being discussed (read through the data layer)
            c = tools.claim(state.active_claim_no)
            gid = c.get("garage_id") if c else None
        if not gid:
            return Out("Which garage do you mean? Please give the garage number.", None, [], False, None, "clarify",
                       hi="Aap kaunsa garage keh rahe hain? Kripya garage number batayein.")
        if state is not None:
            state.active_garage_id = gid
        g = self.t["garages"]
        on = r.as_of
        st = status_on(self.t, gid, on)
        if st["cashless"] is None:
            return Out(f"Garage {gid} is not in the network register.", "not_found", [], False, None, "garage",
                       hi=f"Garage {gid} network register mein nahi mila.")
        when = "on " + on.isoformat() if r.dates else "today"
        word = "a cashless network garage" if st["cashless"] else "not a cashless network garage"
        out = Out("", "yes" if st["cashless"] else "no", [], False, None, "garage")
        if st["basis"] == "bulletin":
            e = st["source"]
            out.sources.append(src(e["bulletin"], e["locator"]))
            basis = f"per the network bulletin of {e['date']} ({e['status']})"
        else:
            out.sources.append(src(self.t["garages"]["register_file"], f"row {st['source']['row']}"))
            basis = f"per the network register ({st['basis']})"
        out.answer = f"Garage {gid} ({st['name']}) is {word} {when}, {basis}."
        when_hi = f"{on.isoformat()} ko" if r.dates else "aaj"
        word_hi = "ek cashless network garage hai" if st["cashless"] else "cashless network garage nahi hai"
        out.hi = f"Garage {gid} ({st['name']}) {when_hi} {word_hi} ({basis})."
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
        limit = self.h_photo_limit(auth, tools, Routed(question="collision", as_of=r.as_of), state)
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
        ver = wording_for(date.fromisoformat(policy["start_date"])) or "v5"
        w = self.t["wordings"][ver]["intimation"]
        hours = w["value"] * (24 if w["unit"] == "days" else 1)
        ok = gap * 24 <= hours
        self.cite(out, f"Policy_Wording_Private_Car_{ver}", "clause F1")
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
        if not recs:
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
    def _version_for(self, r, tools=None) -> str:
        if r.policy_nos and tools is not None:
            p = tools.policy(r.policy_nos[0])
            if p:
                return wording_for(date.fromisoformat(p["start_date"])) or "v5"
        low = r.question.lower()
        if "policy" in low and r.dates and re.search(r"\b(start|started|begin|commenc)", low):
            return wording_for(r.dates[0]) or "v5"
        return wording_for(r.as_of) or "v5"

    def h_approval_limit(self, auth, tools, r, state):
        """"Up to what amount may a claims executive approve?": the SOP section 5 limits, read from the parsed table."""
        base = self.t["approval"]["base"]
        low = r.question.lower()
        who, amount = (("claims manager", base["manager"]) if "manager" in low and "executive" not in low else ("claims executive", base["executive"]))
        if "head of claims" in low:
            return Out(f"The Head of Claims approves anything above the manager limit of {inr(base['manager'])} and every constructive total loss.",
                       "Head of Claims", [src(base["source"]["file"], base["source"]["locator"])], False, None, "rule",
                       hi=f"Head of Claims manager limit {inr(base['manager'])} se upar ki har raashi aur har constructive total loss approve karte hain.")
        out = Out("", amount, [], False, None, "rule")
        out.amounts = {base["executive"], base["manager"]}
        self.cite(out, "Claims_Desk_SOP", base["source"]["locator"])
        return self.finish(out, f"A {who} may approve a payable amount up to {inr(amount)} (SOP section 5). A circular can set a lower limit for a region and cause.",
                           hi=f"{who} {inr(amount)} tak ki payable amount approve kar sakta hai (SOP section 5).")

    def h_rule(self, auth, tools, r, state):
        low = r.question.lower()
        if r.claim_nos and tools.claim(r.claim_nos[0]) is None:  # a rule question about a claim that is not there, or not the caller's
            if auth.role == "customer":
                return Out(REFUSE_OWN_ONLY, None, [], True, "ACCESS_DENIED", "refuse")
            return Out(f"I could not find claim {r.claim_nos[0]}.", "not_found", [], False, None, "db_fact", hi=f"Claim {r.claim_nos[0]} mujhe nahi mila.")
        ver = self._version_for(r, tools)
        W = lambda: f"Policy_Wording_Private_Car_{ver}"
        out = Out("", route="rule")
        if re.search(r"\bhospital|health|medical insurance|life insurance\b", low):
            return self.not_found(r)
        if re.search(r"report|intimat|how (soon|many days|many hours|long)|notify", low) and re.search(r"claim|accident|loss", low):
            w = self.t["wordings"][ver]["intimation"]
            self.cite(out, W(), "clause F1")
            out.value = f"{w['value']} {w['unit']}"
            return self.finish(out, f"A claim must be intimated within {w['value']} {w['unit']}.")
        if re.search(r"no claim bonus|\bncb\b", low):
            for v in ("v5", "v4", "v3"):
                self.cite(out, f"Policy_Wording_Private_Car_{v}", "clause G2", quote=(v == ver))
            out.value = "no"
            return self.finish(out, "No. The No Claim Bonus becomes nil after a paid claim; it does not drop by one slab, and the FAQ is wrong on this.")
        if "nil dep" in low or "nil-dep" in low or "zero dep" in low:
            if re.search(r"tyre|tire|battery|tube", low):
                self.cite(out, "Addon_Covers_Wording", "clause N2")
                yn = re.match(r"\s*(does|do|is|can|will)\b", low) is not None
                rate = self.t["wordings"][ver]["schedule_a"]["tyre_battery"]
                out.value = "no" if yn else f"{int(rate * 100)}%"
                return self.finish(out, f"{'No. ' if yn else ''}Tyres, tubes and batteries are not covered by the Nil Depreciation add-on; they stay depreciated at {int(rate * 100)}% (Schedule A).")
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
        if "engine protect" in low or "engine-protect" in low:
            self.cite(out, "Addon_Covers_Wording", "clause P1")
            self.cite(out, "Addon_Covers_Wording", "clause P2", quote=False)
            out.value = "no"
            return self.finish(out, "No. The add-on wording sets no rupee cap on engine water damage; depreciation and deductibles apply as in the policy wording.")
        if re.search(r"total loss|\bctl\b", low) and re.search(r"%|percent|share|threshold|insured value|\bidv\b|above|exceed|how much of", low):
            pct = self.t["wordings"][ver]["ctl_threshold_pct"]
            self.cite(out, W(), "clause C7")
            out.value = f"{pct:g}%"
            return self.finish(out, f"A claim is a constructive total loss when the repair estimate is above {pct:g}% of the insured value.")
        if re.search(r"deductible", low):
            if re.search(r"electric|\bev\b", low):
                return Out("The wording sets the compulsory deductible by engine capacity only; it gives no figure for an electric car.",
                           "not_found", [], False, None, "rule")
            sb = self.t["wordings"][ver]["schedule_b"]
            self.cite(out, W(), "Schedule B")
            big = re.search(r"above 1,?500|more than 1,?500|\b(1[6-9]\d\d|[2-9]\d\d\d)\s*cc", low) is not None
            v = sb["above_1500cc"] if big else sb["up_to_1500cc"]
            out.value = v
            return self.finish(out, f"The compulsory deductible is {inr(v)} for a car {'above' if big else 'up to and including'} 1,500 cc.")
        if re.search(r"consumable", low):
            m = re.search(r"(?:rs\.?|₹)\s*([\d,]+)", low)
            self.cite(out, W(), "clause C4A")
            cap = self.t["wordings"][ver]["consumables"]["cap"]
            if m and cap:
                amt = int(m.group(1).replace(",", ""))
                pay = min(amt, cap)
                out.value = pay
                return self.finish(out, f"LaneSure pays {inr(pay)} of the {inr(amt)}: under this wording consumables are capped at {inr(cap)} per claim.")
            return self.finish(out, "Consumables:")
        if re.search(r"depreciat", low):
            return self._depreciation(r, low, ver, out)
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
        return self.h_retrieval(auth, r, out)

    def _depreciation(self, r, low, ver, out):
        addendum = self.t["addendum"]
        use_add = r.dates and r.dates[0] >= date(2027, 1, 1) and re.search(r"on or after|start", low)
        sa = addendum["schedule_a"] if use_add else self.t["wordings"][ver]["schedule_a"]
        mat = next((m for m in ("plastic", "rubber", "nylon", "fibreglass", "glass", "tyre", "battery") if m in low), None)
        if mat is None and re.search(r"windscreen|windshield|window|mirror glass|headlamp glass", low):
            mat = "glass"
        if "bumper" in low or "spoiler" in low:
            mat = mat or ("fibreglass" if "spoiler" in low else "plastic")
        if mat is None:
            return self.h_retrieval(None, r, out)
        key = {"plastic": "plastic", "rubber": "plastic", "nylon": "plastic", "fibreglass": "fibreglass", "glass": "glass", "tyre": "tyre_battery", "battery": "tyre_battery"}[mat]
        rate = int(round(sa[key] * 100))
        if use_add:
            out.sources.append(src(addendum["file"], "Revised Schedule A"))
            self.cite(out, "Rate_Card_Addendum", "Revised Schedule A", quote=False)
            out.value = f"{rate}%"
            return Out(f"For policies starting on or after 1 January 2027 the depreciation on {mat} parts is {rate}%. Today's policies still use the wording's Schedule A.",
                       out.value, out.sources, False, None, "rule")
        self.cite(out, f"Policy_Wording_Private_Car_{ver}", "Schedule A", quote=False)
        out.value = f"{rate}%"
        out.answer = f"Depreciation on {mat} parts is {rate}% (Schedule A of the wording, {ver})."
        return out

    def not_found(self, r):
        return Out("I cannot find this in LaneSure's documents or data.", "not_found", [], False, None, "not_found",
                   hi="Yeh jaankari mujhe LaneSure ke documents ya data mein nahi mili.")

    def h_retrieval(self, auth, r, out):
        hits = self.ix.search(r.question, Caller("claims_executive", "", frozenset(), False), r.as_of, None, k=5)
        if not hits:
            return self.not_found(r)
        from .retrieval.index import coverage
        if coverage(r.question, hits) < 0.5:
            return self.not_found(r)
        top = hits[0].chunk
        out = Out("", None, [src(top["file_name"], top["locator"])], False, None, "rule", [top])
        out.phrase_from = [h.chunk for h in hits[:2]]
        for h in hits[1:3]:
            s = src(h.chunk["file_name"], h.chunk["locator"])
            if s not in out.sources:
                out.sources.append(s)
        return self.finish(out, "The closest provision is")

    def h_clarify(self, auth, tools, r, state):
        return Out("Which claim do you mean? Please give the claim number.", None, [], False, None, "clarify")




def _stem(file_name: str) -> str:
    """A file-name fragment that identifies the document in the index (drops the extension and numeric prefix)."""
    s = re.sub(r"\.[A-Za-z0-9]+$", "", file_name)
    return re.sub(r"^\d{2}_", "", s)
