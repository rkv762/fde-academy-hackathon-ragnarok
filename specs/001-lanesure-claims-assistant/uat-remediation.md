# Remediation record: independent end-consumer acceptance review (19 December 2026)

Source: `LaneSure_End_Consumer_UAT_Review.md` (revision c9e31b3). Every finding below is closed by a code change and a regression test in
`tests/api/test_uat_review.py` or `tests/api/test_uat_api.py`. Expected figures in the tests come from independent SQL or the cited wording.

| Finding | Cause | Fix |
|---|---|---|
| UAT-01, UAT-02 (P0 privacy) | The free-text fallback searched as a fixed `claims_executive`, so a customer's question could quote approval emails and helpline transcripts of other cases | `answers.py`: retrieval is built from the verified `Authorisation` (`Engine.caller`); the fallback never uses case-record documents (approval emails, transcripts, recordings, chats, letters, field notes) and only claim-specific chunks of a named claim. Claim reasons and payments have their own database handlers (`h_rejection_reason`, `h_claim_payment`) |
| UAT-03 | A rejected claim went through the payable calculator | Rejected claims state their status; only staff who ask for the working get it, labelled hypothetical |
| UAT-04, 05, 14 | Wording version defaulted to v5 | `_wording_case`: version from the start date of the named policy, the claim's policy, the caller's only policy or a stated start date; another customer's policy is refused; a date no wording covers is `not_found` |
| UAT-06, 21 | Deductible band ignored the engine size | Numeric capacity parsed (and read from the policy); no capacity gives both bands |
| UAT-07 | "Without the add-on" still paid the cap | Negation detected; clause C4 cited |
| UAT-08, 09 | Regional circulars missing from the limit question; North-2 not modelled | `tools/authority.py` region rules from manual 1.23 and 1.24 with cause and intimation windows; `h_approval_limit` applies them |
| UAT-10, 16, 17, 20 | `dd/mm/yyyy` not read, one date used, follow-ups lost the garage, an impossible date crashed | Date parser handles Indian format and reports invalid dates; every date gets an answer; garage follow-ups keep the garage; clear invalid-date reply |
| UAT-11, 12, 13 | Counts defaulted to `settled` and one city | Filters are explicit: no status = all, "open" = approved/assessed/intimated/referred/surveyed, several cities summed and listed |
| UAT-15, 22, 23 | Only the first item answered; NCB question answered the forfeiture rule | Each part answered; claim-free NCB returns Schedule C |
| UAT-18, 19, 24, 25, 26 | Pronoun follow-ups, Hinglish phrasing, "statuses", multi-claim and "actual paid" not handled | Router and pipeline extended; a pronoun with no claim in the conversation asks which claim; every claim number gets an answer or an explicit refusal; payments read from the payments table |
| UAT-27, 28 | Product gaps | `h_garage_search` (cashless garages in a city on a date); `h_policy_info` (own policy facts, add-ons) |
| UAT-29 | The page accepted application tokens that always get 403 | The page refuses them with an explanation |
| UAT-30 | A disabled account's issued token kept working | `CredentialStore.is_disabled` checked on every credential check |
| UAT-31 | SIU test enabled by an empty `restricted_chunks.json` | `tests/audit_helpers.protected_index_readable` checks for readable restricted text |
| Findings 1-3 | Vercel routes, voice ids, new-conversation race | `/auth/config` and `/source` rewritten; exactly nine heard digits and spoken digit words; stale responses discarded and the request aborted |
| Finding 4 | Clarifications looked like answers | Machine-readable status in the `X-Answer-Status` header; the JSON body keeps the kit's four fields |
| Finding 5 | Sources not openable | `GET /source?source=<file, locator>`: same credential and role rules as `/ask`, identical 404 for anything not readable; the page opens sources inline |
| Finding 6 | North-2 missing from claim-specific authority | Covered by the region rules above |
| Finding 7 | Collision limits for every cause; date-only gaps called exactly | Survey check uses the claim's cause; `intimation_verdict` returns `unclear` when the dates alone cannot decide |
| Finding 8 | Authorisation matched on a name anywhere in the letter | Letter must name the caller in the granting sentence (whole words), name the claim, not be withdrawn, and its mobile last four must match the caller's record |

Not changed: retrieval benchmark (top-5 84% against the 90% target) and the held-out evaluation set. Both are measurement work, not defects in a
handler, and tuning on the same gold set would repeat the problem the review names.
