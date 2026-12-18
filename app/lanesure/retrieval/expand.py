"""Cross-reference and circular-chain expansion (T041).

A hit is followed to what it points at (a manual clause to its Annexure C endorsement, a circular to the circular it
modifies, a clause to the schedule it names) and to what points at it (endorsements that amend section 7.3). Only
eligible chunks are added. Two eligible sources of the same rank and the same effective date that disagree are never
settled by guessing: both are returned and flagged as a conflict, and the answer states that the sources conflict.
"""
from __future__ import annotations

import re
from datetime import date

from .index import Caller, Hit, Index, apply_authority, similarity

_MONEY = re.compile(r"₹\s*[\d,]+|\b\d+\s*(?:hours|days)\b", re.I)


def _targets(index: Index, chunk: dict) -> list[dict]:
    """Chunks a hit refers to, in the same document or (for circular numbers) any document."""
    out = []
    for ref in chunk.get("refs", []):
        if ref.startswith("circular "):
            num = ref.split(" ", 1)[1]
            out += [c for c in index.chunks if c.get("version") == num and c["doc_type"] == "circular"]
        elif ref.startswith("endorsement "):
            eid = ref.split(" ", 1)[1]
            out += [c for c in index.chunks if c["doc_id"] == chunk["doc_id"] and c["locator"].endswith(f"endorsement {eid}")]
        else:
            out += [c for c in index.chunks if c["doc_id"] == chunk["doc_id"] and c["locator"] == ref]
    return out


def _referrers(index: Index, chunk: dict) -> list[dict]:
    key = chunk["locator"]
    out = [c for c in index.chunks if c["doc_id"] == chunk["doc_id"] and key in c.get("refs", []) and c is not chunk]
    num = chunk.get("version")
    if chunk["doc_type"] == "circular" and num:
        out += [c for c in index.chunks if c["doc_type"] == "circular" and f"circular {num}" in c.get("refs", [])]
    return out


def expand(index: Index, hits: list[Hit], caller: Caller, as_of: date, wording_version: str | None = None,
           limit: int = 6) -> tuple[list[Hit], list[tuple[str, str]]]:
    have = {h.chunk["chunk_id"] for h in hits}
    added: list[Hit] = []
    for h in list(hits):
        for c in _targets(index, h.chunk) + _referrers(index, h.chunk):
            if c["chunk_id"] in have or not index.eligible(c, caller, as_of, wording_version):
                continue
            have.add(c["chunk_id"])
            added.append(Hit(c, 0.0))
            if len(added) >= limit:
                break
    merged = apply_authority(hits + added)
    return merged, conflicts(merged)


def conflicts(hits: list[Hit]) -> list[tuple[str, str]]:
    """Pairs of deciding-eligible chunks with the same rank and effective date on the same subject but different values."""
    pairs = []
    live = [h for h in hits if h.overruled_by is None]
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            ca, cb = a.chunk, b.chunk
            if ca["doc_id"] == cb["doc_id"] or ca["authority_rank"] != cb["authority_rank"]:
                continue
            if (ca.get("effective_from") or "") != (cb.get("effective_from") or ""):
                continue
            if similarity(ca, cb) >= 0.4 and set(_MONEY.findall(ca["text"])) != set(_MONEY.findall(cb["text"])):
                pairs.append((ca["chunk_id"], cb["chunk_id"]))
    return pairs
