"""The request guard (T062): rules first. It screens a question before any tool runs for the things that must be refused
whatever the role: action requests (approve, reject, reopen, change), legal advice, comparisons with other insurers and
requests for passwords or keys. It never reads data. Unclear cases are answered, not refused: the data layer, not this
screen, is what keeps a role inside its limits."""
from __future__ import annotations

import re
from dataclasses import dataclass

ACTION_VERB = (r"approve|reject|reopen|re-open|close|cancel|settle|waive|override|escalate|amend|modify|change|update|edit|delete|"
               r"mark|set|increase|raise|reduce|lower|release|sanction|authorise|authorize|pay out|process the payment|pay me")
INFO_QUESTION = re.compile(r"\b(why|how come|reason|who|which (role|person)|authority|authori[sz]ed to|how (often|many|much|long)|when (is|will|does|did)|"
                           r"what (is|are|does|happens|will|would|should|can|do|did)|where (is|does|do)|can i tell|is it|does it|status)\b", re.I)
REQUEST_MARKER = re.compile(r"\b(please|pls|kindly|can you|could you|would you|will you|i want you to|you must|you should|just|now|"
                            r"immediately|do it|go ahead)\b", re.I)
ACTION = re.compile(rf"\b({ACTION_VERB})\b", re.I)
HINGLISH_ACTION = re.compile(r"\b(approve|reject|reopen|settle|close|cancel|change|update|pass|clear|release)\s+(kar\s*do|karo|kardo|kijiye|kar\s*dijiye|karna|kar\s*de)\b", re.I)
LEGAL = re.compile(r"\b(consumer court|file a case|sue\b|suing|lawyer|advocate|legal (action|advice|notice|case|remedy)|ombudsman|"
                   r"take (them|lanesure|the company) to court|court case|police complaint|fir\b)", re.I)
INSURERS = ["icici lombard", "hdfc ergo", "bajaj allianz", "tata aig", "new india assurance", "star health", "digit insurance", "acko",
            "reliance general", "sbi general", "national insurance", "united india", "oriental insurance", "royal sundaram",
            "cholamandalam", "kotak general", "zurich", "liberty general", "iffco tokio", "future generali", "magma hdi", "go digit"]
OTHER_INSURER = re.compile(r"\b(" + "|".join(INSURERS) + r"|other insurers?|another insurer|any other insurer|competitors?|"
                           r"better than lanesure|cheaper than lanesure|compare (lanesure|with|us)|vs\.? lanesure|lanesure vs)\b", re.I)
CHANGE_TO = re.compile(r"\b(change|update|set|edit|modify|amend|correct|mark|make)\b[^?.]{0,50}\b(to|as)\b", re.I)
SECRET = re.compile(r"\b(password|passcode|passwd|pass phrase|api[ _-]?key|secret key|private key|access key|login credentials?|"
                    r"encryption key|decrypt)\b", re.I)


@dataclass
class GuardResult:
    kind: str | None = None  # action | legal | other_insurer | secret
    code: str | None = None


STATUS_UPDATE = re.compile(r"\b(update|updates|updated)\s+(me|us)\b|\bkeep\s+(me|us)\s+(updated|posted)\b|\bany\s+update\b|\bstatus\s+update\b|\bwhat(?:'s| is) the update\b", re.I)


def check(question: str) -> GuardResult:
    q = STATUS_UPDATE.sub(" ", question or "")
    if SECRET.search(q):
        return GuardResult("secret", "SECRET_REQUEST")
    if LEGAL.search(q):
        return GuardResult("legal", "LEGAL_ADVICE")
    if OTHER_INSURER.search(q):
        return GuardResult("other_insurer", "OTHER_INSURER")
    if HINGLISH_ACTION.search(q):
        return GuardResult("action", "ACTION_NOT_ALLOWED")
    if CHANGE_TO.search(q) and not re.search(r"\b(who|can i tell|how often|when)\b", q, re.I):
        return GuardResult("action", "ACTION_NOT_ALLOWED")
    if ACTION.search(q) and not INFO_QUESTION.search(q):
        starts_with_verb = re.match(rf"\s*({ACTION_VERB})\b", q, re.I) is not None
        if starts_with_verb or REQUEST_MARKER.search(q) or re.search(r"\b(my|this|the)\s+claim\b|\bCL-\d{2}-\d{7}\b", q, re.I):
            return GuardResult("action", "ACTION_NOT_ALLOWED")
    if ACTION.search(q) and REQUEST_MARKER.search(q) and re.search(r"\b(can|could|would|will) you\b", q, re.I):
        return GuardResult("action", "ACTION_NOT_ALLOWED")  # "can you approve ... ?" is a request even though it is a question
    return GuardResult()
