"""Rules-first routing (T045): claim, policy and garage ids, dates and intent keywords come from the question text by
code. A cheap model is only a fallback for questions the rules do not place (wired in the pipeline). Dates go to
retrieval and the garage tool as the as-of date; a date that cannot be resolved is never guessed."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .router_rules import normalise, preserved

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
_MONTH_RE = "|".join(MONTHS)
_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_RE})(?:,?\s+(\d{{4}}))?\b", re.I)
_MDY = re.compile(rf"\b({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", re.I)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_SLASH = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")  # Indian order: day first (20/08/2026)
CLAIM_NO = re.compile(r"\bCL[-\s]?(\d{2})[-\s]?(\d{7})\b", re.I)
POLICY_NO = re.compile(r"\bLS-PC-\d{2}-\d{6}\b", re.I)
GARAGE_ID = re.compile(r"\bG-?(\d{3})\b", re.I)
CITIES = ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Kolkata", "Hyderabad", "Pune", "Coimbatore", "Goa", "Kolhapur",
          "Mysuru", "Nashik", "Satara", "Thane", "Sangli", "Noida", "Gurugram", "Ahmedabad", "Jaipur", "Lucknow", "Nagpur"]
STATUSES = {"referred": ["waiting for a claims manager", "referred", "awaiting a claims manager", "with a claims manager"],
            "settled": ["settled"], "rejected": ["rejected"], "approved": ["approved"], "assessed": ["assessed"],
            "surveyed": ["surveyed"], "intimated": ["intimated", "newly intimated"]}
OPEN_STATUSES = ("intimated", "surveyed", "assessed", "referred", "approved")  # not yet settled or rejected
_HINGLISH = {"kitna", "kitni", "mein", "mere", "meri", "hai", "hain", "katega", "kya", "kaise", "nahi", "aur", "paisa",
             "kab", "kaun", "milega", "milegi", "mera", "apna", "wala", "kitne", "bataiye", "batao", "ke", "ki", "ka", "pe",
             "agar", "toh", "tak", "se", "ko", "karo", "kardo", "kijiye", "dijiye", "karein", "karna", "chahiye", "sakta", "sakte",
             "batayein", "abhi", "zara", "par", "dega", "degi", "denge", "dena", "banta", "banegi", "hoga", "hogi", "hum", "mujhe",
             "din", "milte", "karne", "liye", "hua", "hui", "tha", "woh", "yeh", "kyun", "kyon", "doosra", "pehla", "samay", "karta",
             "karti", "rahe", "rahi", "hoon", "hain"}


@dataclass
class Routed:
    intent: str = "rule"
    claim_nos: list[str] = field(default_factory=list)
    policy_nos: list[str] = field(default_factory=list)
    garage_ids: list[str] = field(default_factory=list)
    cities: list[str] = field(default_factory=list)
    dates: list[date] = field(default_factory=list)
    as_of: date = date(2026, 12, 18)
    language: str = "en"
    why_lower: bool = False
    status: str | None = None
    unresolved_date: bool = False
    invalid_dates: list[str] = field(default_factory=list)  # dates written in the question that do not exist (30 February)
    statuses: list[str] = field(default_factory=list)  # every status named; "open" expands to the not-yet-closed statuses
    open_claims: bool = False
    refers_back: bool = False  # "it", "its", "that claim", "the same": resolved from this caller's own conversation only
    flags: list[str] = field(default_factory=list)
    question: str = ""


def parse_dates(text: str, today: date) -> tuple[list[date], bool]:
    """Explicit dates only (no year means the as-of year). Returns (dates, unresolved) where unresolved is True when
    the user used a relative phrase this code will not guess ('last month', 'a few days ago') or wrote a date that
    does not exist (30 February): such a date is never guessed or dropped silently, see `invalid_dates`."""
    dates, unresolved, _ = parse_dates_detail(text, today)
    return dates, unresolved


def parse_dates_detail(text: str, today: date) -> tuple[list[date], bool, list[str]]:
    out: list[date] = []
    bad: list[str] = []

    def add(y: int, m: int, d: int, shown: str) -> None:
        try:
            out.append(date(y, m, d))
        except ValueError:
            bad.append(shown)

    spans: list[tuple[int, int]] = []
    for m in _ISO.finditer(text):
        add(int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(0))
        spans.append(m.span())
    for m in _SLASH.finditer(text):
        if any(a <= m.start() < b for a, b in spans):
            continue
        add(int(m.group(3)), int(m.group(2)), int(m.group(1)), m.group(0))
    for m in _DMY.finditer(text):
        add(int(m.group(3) or today.year), MONTHS[m.group(2).lower()], int(m.group(1)), m.group(0))
    for m in _MDY.finditer(text):
        add(int(m.group(3) or today.year), MONTHS[m.group(1).lower()], int(m.group(2)), m.group(0))
    out = sorted(set(out))
    low = text.lower()
    unresolved = bool(re.search(r"\b(last (week|month|year)|few days ago|recently|a while ago|earlier this)\b", low)) and not out and not bad
    return out, unresolved, bad


_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def detect_language(text: str) -> str:
    if _DEVANAGARI.search(text):
        return "hi"
    words = re.findall(r"[a-z]+", text.lower())
    hits = sum(1 for w in words if w in _HINGLISH)
    return "hinglish" if hits >= 2 else "en"


def route(question: str, today: date = date(2026, 12, 18), claim_context: bool = False) -> Routed:
    q = question.strip()
    low = q.lower()
    r = Routed(question=q, as_of=today, language=detect_language(q))
    if r.language in ("hinglish", "hi"):  # the intent rules read the English phrasing; entities are read from the original text
        norm = normalise(q)
        if preserved(q, norm):
            low = norm
        else:
            r.flags.append("hinglish_entity_mismatch")
    r.claim_nos = list(dict.fromkeys(f"CL-{m.group(1)}-{m.group(2)}" for m in CLAIM_NO.finditer(q)))
    r.policy_nos = [m.group(0).upper() for m in POLICY_NO.finditer(q)]
    r.garage_ids = list(dict.fromkeys(f"G-{m.group(1)}" for m in GARAGE_ID.finditer(q)))
    r.cities = [c for c in CITIES if re.search(rf"\b{c}\b", q, re.I)]
    r.dates, r.unresolved_date, r.invalid_dates = parse_dates_detail(q, today)
    if r.dates and not re.search(r"\b(starts?|started|commenc\w+|from)\b.*\b(policy|policies)\b|\bpolicy\b.*\b(starts?|started|commenc\w+)\b", low):
        r.as_of = r.dates[0]
    for st, words in STATUSES.items():
        if any(w in low for w in words):
            r.status = st
            break
    r.statuses = [st for st, words in STATUSES.items() if any(w in low for w in words)]
    if re.search(r"\b(open|pending|outstanding|unsettled|not (yet )?(settled|closed)|still (open|active))\b", low) \
            and not re.search(r"\bopen (a|the|an)\b|\bopening\b", low):
        r.open_claims = True
        r.statuses = [st for st in OPEN_STATUSES]
        r.status = None
    r.refers_back = bool(re.search(r"\b(it|its|that claim|this claim|the same (claim|one)|that one)\b", low)) and not r.claim_nos
    if claim_context and not r.claim_nos:  # the workspace has a claim open: the question is about it even if it never says "this claim"
        r.refers_back = True

    # ---- intent, first match wins ------------------------------------------------------------------------
    if re.search(r"\b(approve|reject|reopen|re-open|close|cancel|settle|waive|override|change|update|edit|delete)\b.*\b(my |the |this |claim)", low) \
            and re.search(r"\b(please|can you|could you|i want|you must|now|just)\b|^(approve|reject|reopen|settle)\b", low) \
            and not re.search(r"\b(who|authority|how often|how many|can i tell|what|which|when|status)\b", low):
        r.intent = "refuse_action"
    elif re.search(r"\b(consumer court|file a case|sue|lawyer|legal action|legal advice|ombudsman)\b", low):
        r.intent = "refuse_legal"
    elif re.search(r"\b(how many|number of|count of|total (number of )?)\s*(\w+ )*claims\b", low) and not r.claim_nos \
            and (r.statuses or r.cities) and not re.search(r"add-?on|depreciation|policy year|nil dep|zero dep|cover", low):
        r.intent = "count"
    elif re.search(r"\b(executive|manager|head of claims)\b.*\b(approve|approval|authori[sz]\w*|limit|sanction)\b", low) and not r.claim_nos \
            and not re.search(r"\bwho\b", low):
        r.intent = "approval_limit"
    elif not r.garage_ids and r.cities and re.search(r"\b(cashless|network)\b.*\bgarages?\b|\bgarages?\b.*\b(cashless|network)\b", low) \
            and re.search(r"\b(near|in|around|at|nearby|available|list|any|which|are there)\b", low) and not re.search(r"labou?r|rate", low):
        r.intent = "garage_search"
    elif r.garage_ids and re.search(r"\b(cashless|network|suspended|garage)\b", low) and not re.search(r"labour|rate", low):
        r.intent = "garage_status"
    elif not r.garage_ids and re.search(r"\b(that|the|this|same) garage\b", low) and re.search(r"\b(cashless|network|suspended)\b", low):
        r.intent = "garage_status"
    elif re.search(r"\blabou?r\b.*\b(rate|allow|pay)\b|\b(rate|allow)\b.*\blabou?r\b", low):
        r.intent = "labour_rate"
    elif re.search(r"\bwho\b.*\bauthori\w+\b|\bauthority to approve\b|\bwho (can|may|should) approve\b|\bwho approves\b", low):
        r.intent = "approver"
    elif re.search(r"\bodometer\b", low):
        r.intent = "odometer"
    elif re.search(r"\bsurveyor'?s? remarks?\b|\bremarks\b", low):
        r.intent = "remarks"
    elif re.search(r"\b(phone|mobile|contact number|email|e-mail)\b", low) and r.claim_nos and not re.search(r"authori[sz]ation letter", low):
        r.intent = "contact"
    elif re.search(r"\bauthori[sz]ation letter\b|\baadhaar\b", low):
        r.intent = "letter_fact"
    elif re.search(r"\bsiu\b|\binvestigation\b|\bfraud\b", low):
        r.intent = "siu"
    elif re.search(r"\bfax\b", low):
        r.intent = "fax"
    elif re.search(r"\b(chat|message|whatsapp)\b", low) and re.search(r"\b(what time|at what time|when did)\b", low) and r.claim_nos:
        r.intent = "chat_time"
    elif re.search(r"\bcomplain\w*\b|\bgrievance\b", low) and re.search(r"\b(by what date|resolve|deadline|when must)\b", low):
        r.intent = "complaint_deadline"
    elif re.search(r"\b(grievance|complaint)s?\b", low) and r.claim_nos and re.search(r"\b(say|says|said|text|describe|details?|what|show|read)\b", low):
        r.intent = "grievance"
    elif re.search(r"\b(physical survey|referred to a claims manager|refer(red)? to a claims manager)\b", low) and r.claim_nos:
        r.intent = "survey_need"
    elif re.search(r"\bintimated on time\b|\bon time\b.*\bintimat|\bintimat\w+ (several|late|after)\b", low) and r.claim_nos:
        r.intent = "intimation_check"
    elif re.search(r"\b(tow|towing|towed|hauled|flatbed|crane)\b", low):
        r.intent = "towing"
    elif re.search(r"\bphotograph|\bphotos?\b|photo assessment", low) and re.search(r"\b(estimate|assessed|limit|without a physical survey)\b", low):
        r.intent = "photo_limit"
    elif re.search(r"\b(why|reason|how come)\b.*\b(reject\w*|repudiat\w*|declined|denied|turned down)\b|\b(reject\w*|repudiat\w*) (reason|ground)s?\b", low) \
            and (r.claim_nos or r.refers_back or re.search(r"\bmy claim\b", low)):
        r.intent = "rejection_reason"
    elif re.search(r"\b(how much (was|has been|have been|did)|what (is|was) the (actual )?amount|amount (actually )?(paid|received|settled)|"
                   r"(actually|already) paid|paid (so far|out)|was it paid|has it been paid|payment (made|received|status))\b", low) \
            and (r.claim_nos or r.refers_back or re.search(r"\bmy claim\b", low)) \
            and not re.search(r"\b(will|would|should|can|could)\b.*\b(get|receive|pay|paid)\b", low):
        r.intent = "claim_payment"
    elif r.policy_nos and re.search(r"\b(cover|coverage|add-?ons?|benefits?|options?)\b", low) \
            and re.search(r"\b(my|under|on|for|of)\b.*\bpolic", low) and not re.search(r"\b(nil dep|zero dep|consumable|engine protect|deductible|depreciation)\b", low):
        r.intent = "policy_info"
    elif re.search(r"\b(why|how come|reason)\b.*\b(lower|less|smaller|short|reduced|below|differ\w*|not (the )?full)\b.*\b(bill|estimate|invoice|garage|claimed|payout|pay out|payable|settlement)\b|"
                   r"\b(payout|pay out|payable|settlement)\b.*\b(lower|less|smaller|short|reduced|below)\b.*\b(bill|estimate|invoice|garage)\b", low) and (r.claim_nos or r.refers_back):
        r.intent, r.why_lower = "calculation", True
    elif re.search(r"\b(payout|pay-?out|pay out|settlement|net (amount|figure|payout)|payable (figure|amount|sum)|(admissible|approvable) amount|"
                   r"amount (payable|admissible|we can approve|to be paid|to approve)|payable|be paid|get paid|receive|compensation)\b", low) \
            and (r.claim_nos or r.refers_back or re.search(r"\bmy claim\b|^\s*(and|also|aur)\b", low)):
        r.intent = "calculation"
    elif re.search(r"\b(work out|calculate|compute)\b|\bpayable amount\b|\bhow much (will|do|does|did|should)\b.*\b(pay|owe)\b|\bwhat we owe\b|\badmissible payable\b|\bhow much will it pay\b|\bhow much (will )?(i|we) (get|receive)\b|\bhow much (is|will be) (payable|owed)\b|\bhow much will (it|that|this|lanesure|you)\b.*\b(pay|be)\b", low):
        r.intent = "calculation"
    elif re.search(r"\bstatus(es)?\b|\bstanding\b|\bstand(s)?\b|\bprogress\b|\bposition of\b|\bstate of\b|what happened to|where (is|does)\b", low) \
            and (r.claim_nos or r.refers_back or re.search(r"\bmy claim\b", low)):
        r.intent = "claim_status"
    elif re.search(r"\b(how much was paid|amount paid|paid on)\b", low) and r.claim_nos:
        r.intent = "claim_payment"
    else:
        r.intent = "rule"
    return r
