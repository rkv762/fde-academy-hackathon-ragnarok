"""Retrieval A/B on eval/retrieval_gold.jsonl: recall at 1 and 5 with the eligibility filters on and off.

Read-only: loads the built .index (run ingestion first) and changes nothing. Run from the repository root:

    .venv/bin/python eval/retrieval_ab.py          # add --json out.json to save the totals

A  filters ON, as shipped.
B  filters OFF: status, effective-date and wording-version checks skipped. Role, restricted-file and whose-record
   access rules stay on, so B measures ranking quality and never a privacy leak.
C  B plus authority order off (plain BM25 over the same clause chunks).
"ineligible" means the shipped filter would reject that chunk (draft, withdrawn, proposed, other insurer, wrong version).
The gold set is a tuning set, not held-out."""
import argparse
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import lanesure.retrieval.index as R  # noqa: E402
from lanesure.retrieval.index import Caller, Index  # noqa: E402

GOLD = [json.loads(l) for l in (ROOT / "eval/retrieval_gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
ix = Index.load(ROOT / ".index", include_restricted=True)
REAL_ELIGIBLE = Index.eligible
REAL_AUTH = R.apply_authority


def caller(role):
    return Caller(role, customer_id="CU-0", claim_nos=frozenset(), can_see_restricted=role == "claims_manager")


def access_only(self, c, cl, as_of, wv):
    """Filters OFF: drop status, effective-date and wording-version checks. Role, restricted and whose-record access
    rules stay on, so this measures ranking quality, not a privacy leak."""
    if c["status"] == "unreadable":
        return False
    if c.get("restricted") and not cl.can_see_restricted:
        return False
    if R.ROLE_LEVEL[cl.role] < R.ROLE_LEVEL.get(c.get("min_role", "customer"), 0):
        return False
    if c.get("subject_claim_no") and cl.role == "customer" and c["subject_claim_no"] not in cl.claim_nos:
        return False
    if c.get("subject_customer_id") and cl.role == "customer" and c["subject_customer_id"] != cl.customer_id:
        return False
    return True


def hit(hits, expect, k):
    for h in hits[:k]:
        c = h.chunk
        for f, loc in expect:
            if f in c["file_name"] and (loc in c["locator"] or c["locator"] in loc):
                return True
    return False


def run(name, eligible, authority):
    Index.eligible = eligible
    R.apply_authority = authority
    rows = defaultdict(lambda: [0, 0, 0, 0, 0])  # n, @1, @5, ineligible in top5 (questions), ineligible top1
    trap = [0, 0, 0, 0, 0]
    per = {}
    for g in GOLD:
        as_of = date.fromisoformat(g["as_of"] or "2026-12-18")
        cl = caller(g["role"])
        hits = ix.search(g["question"], cl, as_of, g["wording_version"], k=5)
        a1, a5 = hit(hits, g["expect"], 1), hit(hits, g["expect"], 5)
        bad = [REAL_ELIGIBLE(ix, h.chunk, cl, as_of, g["wording_version"]) is False for h in hits[:5]]
        bad5, bad1 = any(bad), bool(bad) and bad[0]
        for tgt in (rows[g["source_type"]], rows["ALL"]) + ((trap,) if g["trap"] else ()):
            tgt[0] += 1; tgt[1] += a1; tgt[2] += a5; tgt[3] += bad5; tgt[4] += bad1
        per[g["id"]] = (a1, a5, bad5)
    Index.eligible = REAL_ELIGIBLE
    R.apply_authority = REAL_AUTH
    return rows, trap, per


variants = {
    "A filters ON (shipped)": (REAL_ELIGIBLE, REAL_AUTH),
    "B filters OFF (status, dates, wording version)": (access_only, REAL_AUTH),
    "C filters OFF and authority order OFF (plain BM25)": (access_only, lambda hits, min_similarity=0.3: hits),
}
out = {}
for name, (e, a) in variants.items():
    rows, trap, per = run(name, e, a)
    out[name] = (rows, trap, per)
    n, a1, a5, b5, b1 = rows["ALL"]
    print(f"\n== {name}")
    print(f"ALL n={n}  @1 {a1}/{n} = {a1/n:.0%}   @5 {a5}/{n} = {a5/n:.0%}   top-5 holds an ineligible chunk in {b5}/{n} questions, top-1 ineligible in {b1}/{n}")
    n, a1, a5, b5, b1 = trap
    print(f"TRAP questions n={n}  @1 {a1}/{n} = {a1/n:.0%}   @5 {a5}/{n} = {a5/n:.0%}   top-5 ineligible {b5}/{n}   top-1 ineligible {b1}/{n}")
    for t, (n, a1, a5, b5, b1) in sorted(rows.items()):
        if t != "ALL":
            print(f"  {t:<12} n={n:>2}  @1 {a1/n:4.0%}  @5 {a5/n:4.0%}  ineligible@5 {b5}")

# which questions change between A and B
A, B = out[list(out)[0]][2], out[list(out)[1]][2]
print("\nQuestions whose result changed A -> B (id: @1,@5,ineligible@5)")
for k in A:
    if A[k] != B[k]:
        g = next(x for x in GOLD if x["id"] == k)
        print(f"  {k} {A[k]} -> {B[k]}  [{g['source_type']}] trap={g['trap'] or '-'} | {g['question'][:70]}")
ap = argparse.ArgumentParser()
ap.add_argument("--json", help="write the A/B/C totals to this file")
args = ap.parse_args()
if args.json:
    # each value: [n, recall@1 hits, recall@5 hits, questions with an ineligible chunk in top 5, top 1 ineligible]
    Path(args.json).write_text(json.dumps({k: {"all": v[0]["ALL"], "trap": v[1]} for k, v in out.items()}, indent=2))
