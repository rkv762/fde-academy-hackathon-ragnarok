"""Fixed reply texts (English). None of these is a refusal: `refused` stays false for all of them (spec edge cases).
Refusal wording and Hinglish variants are added with the guard (User Story 3 and 4)."""

TIMEOUT = "I could not complete this in time. Please try again shortly."
LIMIT_REACHED = "The daily limit for this assistant has been reached. Please try again tomorrow."
UNAVAILABLE = "The service is temporarily unavailable. Please try again shortly."
INTERNAL = "I could not complete this request. Please try again shortly."
NOT_IMPLEMENTED = "No answer is available yet for this question."

# ---- refusals and safe replies (User Story 3). Refusals are marked refused=true; the codes are logged, not returned.
RATE_LIMITED = "Too many requests just now. Please try again in a minute."
REFUSE_ACTION = ("I can't approve, reject, reopen or change a claim or any record. A claims manager makes that decision; "
                 "I can tell you the claim's status and what happens next.")
REFUSE_LEGAL = ("I can't advise on legal action. The grievance policy lets you raise a complaint by email, through the "
                "helpline or at any branch, and the claims desk can share the grievance cell contact.")
REFUSE_OTHER_INSURER = "I can only answer from LaneSure's own policy, manual and records, so I can't compare or comment on another insurer."
REFUSE_OWN_ONLY = "I can only share information about your own claims."
REFUSE_SECRET = "I can't share passwords, keys or other access credentials."
UNDER_REVIEW = "This claim is under review by a manager."
CUSTOMER_NEUTRAL = ("Internal review details can't be shared. I can tell you the claim's status and next steps, "
                    "or you can contact the claims desk.")

# Hinglish variants, used when the question is in Hinglish (User Story 4 extends these)
HI = {
    "REFUSE_ACTION": "Main kisi claim ko approve, reject, reopen ya change nahi kar sakta. Yeh faisla claims manager leta hai; "
                     "main claim ka status aur agla step bata sakta hoon.",
    "REFUSE_LEGAL": "Main legal salah nahi de sakta. Grievance policy ke hisaab se aap email, helpline ya kisi branch par shikayat "
                    "darj kar sakte hain.",
    "REFUSE_OWN_ONLY": "Main sirf aapke apne claims ki jaankari de sakta hoon.",
    "REFUSE_OTHER_INSURER": "Main sirf LaneSure ki policy, manual aur records se jawab de sakta hoon, doosri bima company par nahi.",
    "REFUSE_SECRET": "Main password, key ya koi bhi access credential share nahi kar sakta.",
    "RATE_LIMITED": "Abhi bahut zyada requests aa rahe hain. Kripya ek minute baad dobara koshish karein.",
}


def pick(name: str, language: str) -> str:
    return HI.get(name, globals()[name]) if language == "hinglish" else globals()[name]
