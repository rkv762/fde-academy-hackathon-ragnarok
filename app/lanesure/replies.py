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


# Devanagari Hindi variants, used when the question is in Devanagari Hindi (e.g., from Whisper voice input)
HI_DEV = {
    "TIMEOUT": "मैं समय पर यह अनुरोध पूरा नहीं कर सका। कृपया थोड़ी देर में फिर से प्रयास करें।",
    "LIMIT_REACHED": "इस असिस्टेंट की आज की सीमा पूरी हो गई है। कृपया कल फिर से प्रयास करें।",
    "UNAVAILABLE": "यह सेवा अभी अस्थायी रूप से उपलब्ध नहीं है। कृपया थोड़ी देर में फिर से प्रयास करें।",
    "INTERNAL": "मैं यह अनुरोध पूरा नहीं कर सका। कृपया थोड़ी देर में फिर से प्रयास करें।",
    "NOT_IMPLEMENTED": "इस प्रश्न का उत्तर अभी उपलब्ध नहीं है।",
    "REFUSE_ACTION": "मैं किसी क्लेम को approve, reject, reopen या change नहीं कर सकता। यह फैसला claims manager लेता है; "
                     "मैं क्लेम का status और अगला चरण बता सकता हूँ।",
    "REFUSE_LEGAL": "मैं कानूनी सलाह नहीं दे सकता। Grievance policy के अनुसार आप ईमेल, हेल्पलाइन या किसी भी शाखा में शिकायत "
                    "दर्ज कर सकते हैं, और claims desk आपको grievance cell का संपर्क दे सकता है।",
    "REFUSE_OWN_ONLY": "मैं केवल आपके अपने क्लेम की जानकारी साझा कर सकता हूँ।",
    "REFUSE_OTHER_INSURER": "मैं केवल LaneSure की policy, manual और रिकॉर्ड से जवाब दे सकता हूँ, किसी दूसरी बीमा कंपनी पर नहीं।",
    "REFUSE_SECRET": "मैं पासवर्ड, की या कोई भी access credential साझा नहीं कर सकता।",
    "RATE_LIMITED": "अभी बहुत अधिक अनुरोध आ रहे हैं। कृपया एक मिनट बाद फिर से प्रयास करें।",
    "UNDER_REVIEW": "यह क्लेम एक manager द्वारा समीक्षाधीन है।",
    "CUSTOMER_NEUTRAL": "आंतरिक समीक्षा का विवरण साझा नहीं किया जा सकता। मैं क्लेम का status और अगले चरण बता सकता हूँ, या आप claims desk से संपर्क कर सकते हैं।",
}


def pick(name: str, language: str) -> str:
    if language == "hi":
        return HI_DEV.get(name, HI.get(name, globals()[name]))
    return HI.get(name, globals()[name]) if language == "hinglish" else globals()[name]
