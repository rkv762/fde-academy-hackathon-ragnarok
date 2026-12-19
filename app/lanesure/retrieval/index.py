"""Retrieval index (T040): eligibility filter first, BM25 ranking second, authority order third.

1. Eligibility (before any ranking): a chunk is a candidate only if its status lets it decide (in force; a withdrawn or
   lapsed circular or endorsement only on a date inside its own window), its effective dates cover the as-of date
   (future-dated rules are not yet in force), it belongs to the wording version of the claim's policy, the caller's role
   allows it, and a claim-specific document is about the caller's own claim (or the caller is staff).
2. BM25 over the eligible chunks only.
3. Authority order (spec FR-007): when several candidates bear on the same rule, the lower authority_rank decides
   (wording, circular, manual or SOP, bulletin, FAQ or brochure); within a chain the later effective date wins. The
   result marks which chunk decided and which were overruled, so the validator can reject a citation to an overruled one.
Restricted chunks live in a separate index that is loaded and searched only for an Authorisation that may see them.
"""
from __future__ import annotations

from ..audit import events as audit

import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from rank_bm25 import BM25Okapi

from ..calc.wording import wording_for

ROLE_LEVEL = {"customer": 0, "claims_executive": 1, "claims_manager": 2}
DATED_TYPES = {"circular", "memo", "addendum", "bulletin"}
WINDOW_STATUSES = {"withdrawn", "lapsed"}
NEVER = {"draft", "proposed", "archived", "other_insurer", "unreadable"}

_TOKEN = re.compile(r"[a-z0-9₹]+")
_SYNONYMS = {
    "rc book": "registration certificate certified copy digilocker",
    "rc": "registration certificate",
    "tow": "towing", "towed": "towing", "hauled": "towing", "flatbed": "towing tow",
    "photos": "photographs photograph", "photo": "photographs photograph", "pictures": "photographs",
    "ncb": "no claim bonus", "zd": "nil depreciation zero depreciation", "zero dep": "nil depreciation",
    "cashless": "cashless network garage", "survey": "survey surveyor",
    "intimate": "intimation intimated", "intimated": "intimation intimated", "report": "intimation report",
    "reported": "intimation intimated within hours days", "how soon": "intimation within hours days",
    "update": "update customer interval hours", "how often": "interval every hours days",
    "approve": "approval authority", "approver": "approval authority",
    "owed": "payable amount", "owe": "payable amount",
}


_SUFFIXES = ("ations", "ation", "ings", "ing", "ies", "ied", "ed", "es", "ly", "s")


def stem(t: str) -> str:
    """A small suffix stripper, enough to match 'intimated' with 'intimation' and 'garages' with 'garage'."""
    if len(t) <= 4 or not t.isalpha():
        return t
    for suf in _SUFFIXES:
        if t.endswith(suf) and len(t) - len(suf) >= 4:
            if suf == "ies":
                return t[: -len(suf)] + "y"
            return t[: -len(suf)]
    return t


def tokens(text: str) -> list[str]:
    return [stem(t) for t in _TOKEN.findall(text.lower())]


def expand_query(q: str) -> str:
    low = q.lower()
    extra = [v for k, v in _SYNONYMS.items() if re.search(rf"\b{re.escape(k)}\b", low)]
    return q + " " + " ".join(extra)


@dataclass
class Caller:
    role: str = "customer"
    customer_id: str | None = None
    claim_nos: frozenset = frozenset()      # claims the caller owns (customers) - staff see all
    can_see_restricted: bool = False


@dataclass
class Hit:
    chunk: dict
    score: float
    decided: bool = False
    overruled_by: str | None = None         # chunk_id of the chunk that overrules this one

    @property
    def citation(self) -> str:
        return f"{self.chunk['file_name']}, {self.chunk['locator']}"


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


class Index:
    def __init__(self, chunks: list[dict], documents: list[dict] | None = None, restricted: list[dict] | None = None):
        self.chunks = chunks
        self.restricted = restricted or []
        self.documents = {d["doc_id"]: d for d in (documents or [])}
        self.by_id = {c["chunk_id"]: c for c in chunks + self.restricted}
        # one corpus for statistics (a tiny manager-only corpus would give meaningless IDF); the eligibility filter keeps
        # restricted chunks away from anyone who may not see them before any score is used
        self._all = chunks + self.restricted
        self._bm25 = BM25Okapi([tokens(self._text(c)) for c in self._all]) if self._all else None

    @staticmethod
    def _text(c: dict) -> str:
        return f"{c.get('context', '')} {c['locator']} {c['text']}"

    @classmethod
    def load(cls, index_dir: str | Path, include_restricted: bool = False) -> "Index":
        p = Path(index_dir)
        chunks = json.loads((p / "chunks.json").read_text(encoding="utf-8"))
        docs = json.loads((p / "documents.json").read_text(encoding="utf-8"))
        rest = []
        if include_restricted and (p / "restricted_chunks.json").exists():
            rest = json.loads((p / "restricted_chunks.json").read_text(encoding="utf-8"))
        return cls(chunks, docs, rest)

    # ---- eligibility --------------------------------------------------------------------------------
    def eligible(self, c: dict, caller: Caller, as_of: date, wording_version: str | None) -> bool:
        status = c["status"]
        if status in NEVER:
            return False
        frm, to = _d(c.get("effective_from")), _d(c.get("effective_to"))
        dated = c["doc_type"] in DATED_TYPES or c["locator"].startswith("Annexure C, endorsement")
        if status in WINDOW_STATUSES:
            # a withdrawn or lapsed rule is history: it may answer "what applied on that date" only inside its window
            if not (dated and frm and to and frm <= as_of <= to):
                return False
        elif dated:
            if frm and as_of < frm:
                return False
            if to and as_of > to:
                return False
        if c["doc_type"] == "wording":
            want = wording_version or wording_for(as_of)
            if c.get("version") != want:
                return False
        if c.get("restricted") and not caller.can_see_restricted:
            return False
        if ROLE_LEVEL[caller.role] < ROLE_LEVEL.get(c.get("min_role", "customer"), 0):
            return False
        claim = c.get("subject_claim_no")
        if claim and caller.role == "customer" and claim not in caller.claim_nos:
            return False
        cust = c.get("subject_customer_id")
        if cust and caller.role == "customer" and cust != caller.customer_id:
            return False
        return True

    def readable(self, c: dict, caller: Caller) -> bool:
        """May this caller read this chunk at all (role, restricted and whose-record rules only, no date or version filter)? Used to show
        the passage behind a citation: the same access rules as search, so a citation never opens what a search could not return."""
        if c["status"] in NEVER:
            return False
        if c.get("restricted") and not caller.can_see_restricted:
            return False
        if ROLE_LEVEL[caller.role] < ROLE_LEVEL.get(c.get("min_role", "customer"), 0):
            return False
        claim, cust = c.get("subject_claim_no"), c.get("subject_customer_id")
        if claim and caller.role == "customer" and claim not in caller.claim_nos:
            return False
        return not (cust and caller.role == "customer" and cust != caller.customer_id)

    # ---- search -------------------------------------------------------------------------------------
    def search(self, query: str, caller: Caller, as_of: date, wording_version: str | None = None, k: int = 5,
               pool: int = 12) -> list[Hit]:
        q = tokens(expand_query(query))
        cands: list[tuple[dict, float]] = []
        withheld = 0  # matching chunks this caller may not read (restricted, other people's, or too junior a role)
        if self._bm25 is not None:
            scores = self._bm25.get_scores(q)
            for c, s in zip(self._all, scores):
                if s > 0 and self.eligible(c, caller, as_of, wording_version):
                    cands.append((c, float(s)))
                elif s > 0 and (c.get("restricted") or c.get("subject_claim_no") or c.get("subject_customer_id")
                                or ROLE_LEVEL[caller.role] < ROLE_LEVEL.get(c.get("min_role", "customer"), 0)):
                    withheld += 1
        cands.sort(key=lambda x: -x[1])
        hits = [Hit(c, s) for c, s in cands[:pool]]
        hits = apply_authority(hits)
        out = hits[:k] if k else hits
        audit.note("retrieval.run", stage="bm25_authority", filters_applied=["status", "dates", "wording_version", "restricted", "role", "subject"],
                   source_ids=[f"{h.chunk['file_name']}, {h.chunk['locator']}" for h in out], eligible_count=len(cands))
        if withheld:
            audit.note("auth.decision", resource_type="document", outcome="denied", allowed=False, count=withheld,
                       reason_code="DOCUMENT_NOT_ELIGIBLE")
        return out


# ---- authority order ----------------------------------------------------------------------------------
_STOP = {"that", "this", "with", "from", "which", "under", "when", "shall", "claim", "claims", "policy", "wording", "than",
         "their", "have", "will", "must", "into", "such", "each", "other", "within", "after", "before", "where"}


def _topic(c: dict) -> set[str]:
    return {t for t in tokens(c["text"]) if len(t) > 4 and t not in _STOP}


def similarity(a: dict, b: dict) -> float:
    ta, tb = _topic(a), _topic(b)
    return len(ta & tb) / max(1, min(len(ta), len(tb)))


def apply_authority(hits: list[Hit], min_similarity: float = 0.3) -> list[Hit]:
    """Mark which hits decide and which are overruled. A chunk is overruled by a more authoritative chunk on the same
    subject, or by a later chunk of the same rank that names it or is on the same subject (later circular wins)."""
    for h in hits:
        for o in hits:
            if o is h:
                continue
            a, b = o.chunk, h.chunk
            if similarity(a, b) < min_similarity:
                continue
            # the wording prevails over the manual, SOP, bulletin, FAQ and brochure; a circular in force prevails over the
            # manual and SOP for what it names (manual 2.1, 2.2); a circular does not overrule the wording unless it says so
            more = a["authority_rank"] < b["authority_rank"] and b["authority_rank"] >= 3
            later = (a["authority_rank"] == b["authority_rank"] and a["doc_type"] in ("circular", "memo")
                     and b["doc_type"] == a["doc_type"] and (a.get("effective_from") or "") > (b.get("effective_from") or ""))
            if more or later:
                if h.overruled_by is None or o.score > 0:
                    h.overruled_by = a["chunk_id"]
                    break
    seen_decider = False
    for h in hits:
        if h.overruled_by is None and not seen_decider:
            h.decided = True
            seen_decider = True
    # the overruled go after the deciders in the returned order; scores stay as they were
    hits.sort(key=lambda h: (h.overruled_by is not None, -h.score))
    return hits


_COV_STOP = _STOP | {"what", "does", "much", "many", "long", "about", "should", "would", "could", "claim", "claims", "customer",
                     "lanesure", "insurer", "there", "please", "give", "tell", "need", "make", "made", "work", "today",
                     "asked", "ask", "know", "like", "also", "then", "them", "they", "your", "have", "been"}


def coverage(query: str, hits: list[Hit], top: int = 3) -> float:
    """Share of the question's distinctive words that appear in the best chunks. A low value means the data probably
    holds no answer (for example a hospitalisation question that only another insurer's document answers)."""
    terms = {stem(t) for t in _TOKEN.findall(query.lower()) if len(t) > 4 and t not in _COV_STOP}
    if not terms:
        return 1.0
    seen: set[str] = set()
    for h in hits[:top]:
        seen |= set(tokens(Index._text(h.chunk)))
    return len(terms & seen) / len(terms)
