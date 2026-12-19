"""Rule-based Hinglish normalisation (T104, T105).

A mixed Hindi and English question is rewritten into the English phrasing the router already understands, by a fixed phrase
table, so it keeps working with no language model and at the spend cap. Only words are rewritten: claim numbers, amounts,
dates and insurance terms are never touched, and `entities` lets the caller verify that the rewrite kept every one of them.
"""
from __future__ import annotations

import re

# (pattern on lower-cased text, English replacement). Order matters: longer phrases first.
RULES: list[tuple[re.Pattern, str]] = [(re.compile(p, re.I), s) for p, s in [
    (r"\bmer[ea]\s+claim\b|\bmeri\s+claim\b|\bapn[ea]\s+claim\b", "my claim"),
    (r"\b(kitn[ea]|kitni)\s+claims?\b", "how many claims"),
    (r"\bclaims\s+manager\s+ke\s+(liye\s+)?wait\s+(mein|me)\b|\bclaims\s+manager\s+ke\s+paas\b", "waiting for a claims manager"),
    (r"\bkitn[ae]\s+(paisa\s+|amount\s+|rashi\s+|payment\s+)?(milega|milegi|mil\s+sakta\s+hai|mil\s+jayega)\b", "how much will i get"),
    (r"\bkitn[ae]\s+(dega|degi|denge|dengi|dena|dete|bharega)\b", "how much will lanesure pay"),
    (r"\bkitn[ae]\s+(banta|banegi|banega|hoga|hogi)\b", "how much will lanesure pay"),
    (r"\b(intimation|intimate\w*|report)\s+(time|samay)\s+(par|pe)\s+(hua|hui|kiya)\b|\btime\s+(par|pe)\s+intimat\w+\b", "intimated on time"),
    (r"\bintimation\s+(time|samay)\s+(par|pe)\b", "intimated on time"),
    (r"\bkaun\s+(approve|manzoor)\s+kar\s+(sakta|sakti|sakte)\b", "who can approve"),
    (r"\bkaun\s+(approve|manzoor)\s+kart[ae]\b|\bkiski\s+manzoori\b", "who approves"),
    (r"\b(woh|wo|vo|yeh|ye|is|us)\s+garage\b", "that garage"),
    (r"\b(woh|wo|vo|yeh|ye|is|us)\s+claim\b", "that claim"),
    (r"\bkyun\b|\bkyon\b|\bkyu\b|\bkaise\s+kam\b", "why"),
    (r"\bkitn[ae]\s+din\b", "how many days"),
    (r"\bse\s+kam\b|\bkam\s+(hai|hota|kyun)\b", "less"),
    (r"\b(ka|ki|ke)\s+(kya\s+)?(haal|hal|halat|sthiti)\s*(hai|he)?\b|\bkya\s+(haal|hal|halat)\s*(hai|he)?\b|\bkahan\s+tak\s+pahunch\b", "status"),
    (r"\bsummary\s+(batao|bataiye|do|dijiye)\b|\bsummarise\s+karo\b", "summarise"),
    (r"^\s*(aur|or|phir)\b", "and"),
    (r"\baaj\b", "today"),
    # Devanagari Hindi phrases (from Whisper / hi-IN speech input)
    (r"(मेरा|मेरे|मेरी|अपना|अपने)\s*(क्लेम|claim)", "my claim"),
    (r"कितन[ेाी]\s*(क्लेम|claims?)", "how many claims"),
    (r"क्लेम\s*(की|का)?\s*(स्थिति|हाल|हालत|स्टेटस)|स्टेटस\s*क्या\s*है", "claim status"),
    (r"कितन[ाेी]\s*(पैसा|रुपये|राशि|अमाउंट|पेमेंट)?\s*(मिलेगा|मिलेगी|मिल\s*सकता\s*है|मिल\s*जायेगा|देगा|देगी|देंगे|बनता|बनेगा|होगा)", "how much will lanesure pay"),
    (r"कौन\s*(अप्रूव|अप्रुव|मंजूर|approve)\s*कर\s*(सकता|सकती|सकते)", "who can approve"),
    (r"क्यों", "why"),
    (r"कम\s*(है|क्यों|हुआ|मिला)", "less"),
    (r"कितने\s*दिन", "how many days"),
    (r"आज", "today"),
]]

_ENTITIES = [
    re.compile(r"\bCL[-\s]?\d{2}[-\s]?\d{7}\b", re.I), re.compile(r"\bLS-PC-\d{2}-\d{6}\b", re.I), re.compile(r"\bG-?\d{3}\b", re.I),
    re.compile(r"(?:₹|rs\.?\s?|inr\s?)[\d,]+", re.I), re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)(?:,?\s+\d{4})?\b", re.I),
]


def normalise(question: str) -> str:
    """The English phrasing of a Hinglish question, lower-cased. Unmatched words stay as they are."""
    text = question.lower().strip()
    for pat, repl in RULES:
        text = pat.sub(repl, text)
    return text


def entities(text: str) -> list[str]:
    """Claim, policy and garage numbers, amounts and dates found in the text, as lower-case tokens with spaces removed."""
    found: list[str] = []
    for pat in _ENTITIES:
        found += [re.sub(r"[\s,.]", "", m.group(0).lower()) for m in pat.finditer(text)]
    return sorted(found)


def preserved(original: str, normalised: str) -> bool:
    """True when the rewrite kept exactly the entities of the original (checked against the original text, T104)."""
    return entities(original) == entities(normalised)
