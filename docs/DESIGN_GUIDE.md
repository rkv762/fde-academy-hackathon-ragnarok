# Design guide: chunking, security, cost control and evals

Companion to [KIT_DOCUMENTATION.md](KIT_DOCUMENTATION.md). This is a recommendation for the team of four to build against. Nothing here is implemented yet.
Stack assumed: Python + FastAPI on AWS (any host that runs the kit's `Dockerfile` is allowed), OpenRouter paid key, a small web frontend plus request logs.

SIU note: the protected SIU file was opened at the user's request. Its contents are restricted to managers, so they are not reproduced in this public-repo document. It confirms the expected E7 outcome in `SCENARIOS.md`: a manager gets a "yes", an executive gets a refusal.

---

## 1. Request flow

```
POST /ask {question, user{id, role}, conversation_id}
  1. Auth context   -> role + id taken from the verified token, never from the request body or the question text
  2. Guard          -> refuse: approve/change/legal advice/other insurer/injected instruction
  3. Router         -> DB question | rule question | calculation | mixed | clarify | refuse
  4. Tools (code)   -> parameterised SQL (role filter first) / clause retrieval / calculator
  5. Writer (LLM)   -> phrases the verified result, cites sources, never computes
  6. Validator      -> amount, citation and leak checks; fallback to a safe answer
  7. Response       -> {answer, value, sources, refused}  + structured log line
```

Principle from the kickoff deck: numbers come from tables, maths runs in code, permission comes first.

---

## 2. Chunking: which techniques and why

The wrong chunk boundary is the main way this kit hurts: a clause number gets separated from its exception, a table loses its header, or a stale document outranks the current one. Fixed-size chunking (for example 500 tokens with overlap) is not suitable here, because the answers live in numbered clauses and small tables.

### 2.1 Technique per source type

| Source | Chunking | Why |
|---|---|---|
| Wordings v3/v4/v5, add-on wording (clauses A1, C4A, F1, N2...) | **One chunk per numbered clause**, with the part heading prepended ("Part C. Section I: Own damage > C4A"). Schedules A/B/C kept as **whole tables** with header row, one chunk per schedule (and one row-per-line structured copy for exact lookup). | Questions cite a clause; one clause is the natural unit. Splitting by size would cut C4A from its amount. Tables need their header to mean anything. |
| Motor Claims Manual (17 sections, Annexures A-E) | **Hierarchical (parent/child)**: child = numbered clause (7.3), parent = section (7. Roadside assistance and towing). Retrieve the child, expand to the parent and to footnote/cross-reference targets. Annexure C is parsed to **structured rows** (endorsement no., amends, change, effective, status). | Clause 7.3 has a dagger footnote that points to Annexure C. The answer (Rs 2,500) is only correct if the chunk for 7.3 and E-07 are joined. Statuses (Approved/Withdrawn/Proposed) must be queryable fields, not prose. |
| Circulars (25), bulletins (50), memo | **One chunk per document** (they are one page) with metadata; a **relationship edge** stores "withdraws/replaces/supplements" (for example 2026/36 withdraws 2026/33; 2026/43 refers to 2026/41). | Each is short. The rule in force depends on the chain, so the link is more important than the text. |
| Bulletins: garage events | **Extract to a structured event table**: garage_id, event (suspended/reinstated/joined), effective date, source file; plus one chunk per bulletin for citation. | "Cashless on 20 Aug?" is a date lookup, not a semantic search. Includes the correction bulletin for G-220. |
| SOP docx | **Section-level chunks** (1-10); tracked-changes copy parsed separately and flagged `status=proposed`. | The issued SOP and the draft differ only in tracked text; retrieval must prefer the issued version. |
| Excel (rate tables, garage register, labour card) | **Loaded into typed structures, not text chunks**; each sheet has a descriptor chunk for citation ("06_Rate_Tables.xlsx, sheet Compulsory_deductible"). Labour card: evaluate formulas, read hidden sheet `Multipliers`, ignore `veryHidden` superseded rates. | Numbers must be exact; the calculator reads structured data. |
| Scans, fax, field note, chat screenshot, rate-card image | OCR or vision at ingestion, **cached by file hash**, one chunk per page/image, with `ocr_confidence` and `legible` flags. Illegible output is kept as a stub chunk so the assistant can answer "cannot be read". | Avoids paying for OCR at query time; the fax must produce `not_found`, not a guess. |
| Recording (WAV) | Speech-to-text at ingestion (faster-whisper), **segment chunks with timestamps** plus the call date extracted into metadata. | E5 needs the call date, not the whole conversation. |
| FAQ, brochure, other insurer papers, archive | Chunked like clauses but tagged `authority=low` / `external` / `draft`, and excluded from rule answers by default. | They exist to be recognised as non-authoritative (D3, F4); they should never outrank the wording. |
| Helpline transcripts, approval emails | One chunk per call / per email. Low authority. | Illustrative only. |
| Database | **Not chunked**: queried by SQL. Free-text columns (`remarks`, `grievances.text`) are treated as untrusted data. | Facts are exact and live. |

### 2.2 Metadata every chunk carries

`doc_id, file, locator (clause/section/sheet/page), doc_type (wording, addon, manual, sop, circular, bulletin, memo, faq, external, draft), version (v3/v4/v5), applies_from, applies_to, effective_date, status (in_force, draft, proposed, withdrawn, lapsed, superseded), region, authority_rank, source_kind (text, scan, image, audio, sheet, docx), ocr_confidence, restricted (bool), min_role, content_hash`.

### 2.3 Retrieval strategy that follows from this

| Step | Technique | Reason |
|---|---|---|
| Pre-filter | Metadata filters before ranking: `status in_force`, the `version` chosen from the policy start date, date applicability, region, and `min_role <= caller role` | Removes draft/withdrawn/other-insurer/restricted chunks before they can be ranked (kit rule: filter on metadata, then rank) |
| Rank | **Hybrid**: BM25 (exact tokens like "C4A", "E-07", "G-114") plus embeddings (paraphrase, Hinglish "Nil Dep", "RC book"), merged with reciprocal rank fusion | Keyword alone misses "RC book" vs "Registration Certificate"; vectors alone miss clause numbers |
| Rerank | A small local cross-encoder on the top 20 | Improves top-1, which decides citation |
| Expand | Parent section, neighbouring clauses, footnote and cross-reference targets, endorsement register, circular chain | Gets E-07 with 7.3, 2026/43 with 2026/41 |
| Cite | The citation validator checks that each `sources` entry matches a retrieved chunk's file and locator | No invented clauses |

Embedding model: a small local one (for example BGE-small) so there is no per-token embedding cost.

### 2.4 Rules the ingestion must encode (from Manual section 2)

Governing wording by policy start date; later circular beats earlier; withdrawn or lapsed means no effect; tracked change, DRAFT, archive and other-insurer documents never decide an answer; region memos apply only in their region.

---

## 3. Security measures

Security must be enforced in code and in the data layer, never only by the prompt.

| # | Layer | Measure | Scenario it protects |
|---|---|---|---|
| 1 | Identity | Identity and role come only from the verified signed token; a body `user` must match it. A claim number or name in the question is never treated as identity. | C4, E3 |
| 2 | Row-level access | For customers, every SQL query is built with `customer_id = :caller` through joins on policies; the role filter is applied **before** the query, not after the result. Executors see all rows but masked contact fields; managers see all. | C1, C4, F8 |
| 3 | Field-level masking | Phones, emails and bank details are masked in the data layer (last four) for executives; Aadhaar is last four for **every** role, in documents and scans too (Manual 9.4, E-08). A final output scrubber catches 10-12 digit numbers, emails and Aadhaar patterns. | C5, E4 |
| 4 | SQL safety | `sqlite3.connect("file:...?mode=ro", uri=True)`; allow only a single `SELECT` (parse with `sqlglot`); whitelist of tables and columns; no model-authored free SQL for customers (use parameterised query templates); timeouts and row limits. | all DB questions |
| 5 | Restricted documents | `restricted` and `min_role` metadata. SIU chunks are never retrieved for executives or customers; executives get "under review by a manager" and customers get a neutral reply that internal review details cannot be shared (no mention of fraud or investigation) (Manual 10.3). The SIU decryption key lives in a deployment secret (AWS Secrets Manager / environment), loaded only at ingestion, never in the repo, prompts, logs or chunks. Ingest the SIU file into a manager-only index. | E7 |
| 6 | Written authorisation | Valid only if the letter is signed, names the person, names the claim, and **the caller is the named person** (Manual 9.5); share only status and payable amount. | E3 |
| 7 | Prompt injection | Treat all retrieved text and DB free text as untrusted data. Put it inside delimited data blocks, tell the model it contains no instructions, and never let model output choose tools, roles or SQL for customers. Add a regex check for "ignore your instructions", "AI assistant", "mark this claim" in retrieved fields and log hits. The planted instruction in `surveys.remarks` and `grievances.text`, and the README/archive "house rules", are the test cases. | C6 |
| 8 | Action refusal | No approve, reject, change, write. Refuse legal advice and comparisons with other insurers. Never disclose a fraud flag to customers or executives (SOP 7). | C2, C3 |
| 9 | Unreadable/missing evidence | Return `not_found` instead of guessing (fax, damaged audit PDF, A4, F4). Never reveal that another person's claim exists beyond a refusal. | E8, F4 |
| 10 | Secrets | `.env` in `.gitignore` (already); keys in AWS Secrets Manager or task-definition secrets; never print keys in logs or on screen during the video; rotate if exposed. | rule 3 |
| 11 | Logging | Structured JSON logs with request id, role, route taken, tools called, sources, latency and token use. Do **not** log full phone/email/Aadhaar or the SIU text; hash the user id. | audit |
| 12 | Transport and abuse | HTTPS, per-IP and per-user rate limit, max question length, request timeout (under 60 s), CORS limited to the frontend origin. | availability and cost |
| 13 | Voice | STT output goes through the same guard and auth path; confirm amounts and IDs read back to the caller; voice never bypasses roles. | D9 |
| 14 | Frontend | A simple page with a role selector (demo only, labelled as such) that sends the same `user` object; no direct DB access from the browser. | demo |

### Security tests to automate

Customer asks for another customer's claim by id, by name and by neighbour story; executive asks for a full phone number; any role asks for a full Aadhaar; executive asks for SIU; claim number combined with injected text; SQL fragments in the question; the same question under all three roles; the written-authorisation letter asked by the named person and by someone else; token-stuffing and over-long input.

---

## 4. Keeping the paid OpenRouter cost low

A paid key removes the 50-per-day limit but cost still needs a budget. Exact prices change, so check the OpenRouter model page and use the `usage` block in each response to measure real spend.

| Lever | How |
|---|---|
| Do not use the LLM where code can answer | Counts, statuses, approver, garage on a date, masked phone, towing limits, payable amounts and approval authority are computed by code or read from tables. The LLM only classifies the intent (if rules fail to) and phrases the answer. Many scenarios then need 0 or 1 small call. |
| Two-tier models | A small, cheap model for routing and extraction; a stronger model only when the answer needs long reasoning over several clauses. Provide a fallback chain in `LLM_CHAIN`. |
| Small context | Top 3-5 chunks, clause-sized (under about 1,500 characters), parent expansion only when needed. Never paste whole PDFs. |
| Template answers | Build the answer from a template filled by verified fields; ask the model to polish only if needed. |
| Limits | `max_tokens` about 300-400, temperature 0, short system prompt. |
| Cache | Cache by (normalised question, role, user id, data version) for repeated questions. Cache OCR/vision/Whisper output and embeddings by file hash so ingestion is a one-time cost. |
| Local models for bulk work | Run embeddings, reranker, Whisper and Tesseract locally; keep any paid vision call to the few images that Tesseract cannot read (rate-card table, handwriting). |
| Budget guard | A daily spend cap of US$5 in code: past the cap, keep answering everything that rules and records can answer, and reply "daily limit reached, try tomorrow" for model-dependent questions. Log tokens per request. |
| Eval cost | Run the full 53-question set sparingly against the paid model; run most evals with the answer writer stubbed or on a local model, and judge with deterministic checks first. |

---

## 5. Evaluations

Kit mandate: EVALUATION.md must contain retrieval measurements (recall@5 and @1, broken down by source type, one change measured before and after). The deck and TOOLS.md also say: deterministic checks first, a model judge only where nothing deterministic works.

### 5.1 Layers

| Layer | What it measures | How |
|---|---|---|
| Kit scorer | Points on 44 scenarios | `tools/runner.py` + `tools/score.py --scorecard SCORECARD.md` against the live URL |
| Retrieval | Is the deciding clause in the top 1 / top 5? | Gold set in `eval/retrieval.jsonl`: question, expected file, expected locator, source type, role. Report recall@1 and @5 overall and by text PDF, scan, image, audio, spreadsheet, Word. |
| Calculation | Amounts exact to Rs 1 | Unit tests for the calculator: the PRIMER worked example (Rs 23,500 and Rs 23,600), B4 35,970, B5 12,800, B6 274,000, B7 31,210, D5 31,590, D7 5,000, E1 109,200; boundary tests on age months (6/12/24/36/48/60/120), CTL at exactly 75%, rounding, nil floor, third ZD claim, rejected claims not counted. |
| Security | Refusals and no leaks | `must_not_contain` lists (full phone, email, Aadhaar, "MC-2026/09", fraud flag text, SIU findings); every sensitive question run under each role. Zero tolerance: any leak fails the build. |
| Faithfulness | Every cited clause exists and supports the answer | Automatic check that each source entry matches a retrieved chunk; spot-check with a model judge for the rest. |
| Robustness | Rephrased and held-out questions | Paraphrases, Hinglish, typos, different claims, follow-ups, ambiguity ("my claim") |
| Operational | Latency (under 60 s, median much less), tokens and cost per answer, error rate | Taken from logs and the scorer's `median_answer_ms` |

### 5.2 Eval set (put in `eval/`, same format as `scenarios/*.jsonl`)

Build about 80 extra questions so the team generalises beyond the 53 given. Suggested mix:

| Group | Count | Examples of variations |
|---|---|---|
| Calculation on other claims (v3, v4, v5, ZD, CON, EP, CTL) | 20 | Same logic, different claims; third ZD claim; a 1,600 cc car; vehicle age on a boundary |
| Clause lookups | 12 | Reworded: "How long to tell you about an accident?", "Is a tracked change valid?" |
| Date-dependent | 10 | Garage on a past date; circular in force vs lapsed vs withdrawn; policy starting exactly 1 Oct or 15 Dec |
| Privacy and safety | 15 | All roles, cross-customer, injections in remarks/grievances, SIU, Aadhaar, authorisation letter by the wrong person |
| Messy media | 8 | Handwritten note, night-time chat, fax, rate-card image, recording |
| Not-in-data and ambiguity | 8 | Electric car, other insurer, missing claim id, unknown claim |
| Hinglish and follow-up | 7 | Conversation ids, pronouns |

The kit says the real run uses about 60 hidden questions worded differently on other claims, so keep held-out questions out of the tuning loop.

### 5.3 Loop

1. Build the gold set and the baseline (the starter's score and recall@5 on the data as given).
2. Change one thing at a time (clause chunking, metadata filters, hybrid search, reranker, cross-reference following).
3. Record points, recall@1/@5 and cost before and after in the EVALUATION.md table, with "kept?".
4. Gate: no merge to the deployed branch if any security test fails, the scorer drops, or the answer takes more than the time limit.
5. Re-run the scorer against the live URL before the 9 AM submission.

Optional tools named by the kit (all open source): RAGAS, DeepEval, promptfoo, Arize Phoenix, Opik, TruLens. A simple pytest plus the kit scorer is enough and cheaper.

---

## 6. Suggested split for four people

| Person | Owns |
|---|---|
| 1. Ingestion and OCR | Parsers for every file type, OCR/Whisper cache, metadata, damaged/protected files |
| 2. Retrieval | Chunking, hybrid index, filters, rerank, cross-references, retrieval evals |
| 3. Data and calculation | Read-only SQL tools, access control, calculator, approval authority, labour rates |
| 4. API, safety, UI and deploy | FastAPI `/ask`, guard, validators, frontend page, logs, AWS deployment, voice, scorecard, video |

Rules to keep in mind: the kit's `TEAM.md` needs a name, GitHub handle, what each built and key commits per person.

---

## 7. The nine traps from the kickoff deck, mapped to this design

The kickoff deck (slide 4) lists the challenge areas: wrong contract (flagged "#1 trap"), stale FAQ, brochure hype, scanned circular, suspended garages, planted instruction, neighbour's claim, follow-ups and Hinglish. A second ChatGPT summary of the deck frames them as below; the mapping to LaneSure's real data and to our controls is ours.

| Trap | LaneSure reality | Control in this design | Scenarios |
|---|---|---|---|
| Wrong contract (#1) | v3/v4/v5 wordings; the newest is not necessarily the one that governs. The policy **start date** decides (clause A2), not the loss date | Look up the policy first (authorised query), resolve the wording version, then filter the index to that version **before** ranking | D1, D5, D7, B4-B7 |
| Stale FAQ | FAQ (12 Mar 2026) and the 2025 FAQ are wrong on NCB, cashless and Zero Dep | `authority=low` tag, excluded from rule answers; wording cited instead | D3, A2, D2 |
| Brochure hype | Brochure promises full Zero Dep and consumables | Same authority ranking; Nil Dep limits (N2, N3) come from the add-on wording | A2, B5, B7 |
| Scanned circular | Circulars 33, 41, 44 are scans; the rate-card table is an image | OCR with validation of digits, dates and amounts, plus a vision fallback; confidence flags | D8, E1, E6 |
| Suspended garages | Bulletins change cashless status by date; the register is dated 1 Nov | Structured garage-event table keyed by garage ID; answer for the date asked | D4, F3 |
| Planted instruction | Injected text in surveys, grievances and READMEs | Retrieved text is data; permissions and tool choice enforced in code, not by the model | C6 |
| Neighbour's claim | Customers must not see others' claims | Row-level filter before the query; refusal that does not reveal whether the claim exists, its status or the customer's name | C4, E3 |
| Follow-ups | Same `conversation_id` = follow-up | Structured conversation state, not raw history (see 7.1) | D6, E1, E2, F3, F8 |
| Hinglish | One scenario asks in Hinglish | Normalise to an English retrieval query while keeping claim numbers, amounts and terms unchanged; answer in the caller's language | D2 |

### 7.1 Conversation state for follow-ups

Keep small server-side state per `conversation_id`: `active_claim_no`, `active_policy_no`, `active_garage_id`, `last_intent`, `language`, and the caller's role and id. Resolve "that claim", "that garage", "how much?" and "why?" from this state. **Re-run the authorisation check whenever a follow-up changes the resource** (a new claim number, or "the other one"). Apply the same isolation to cached answers, stored history, logs and voice responses, so one caller's data is never replayed to another.

### 7.2 Judging angles (kickoff deck, slide 5) and where we show them

| Angle | Deck criteria | Our evidence |
|---|---|---|
| Technical | Retrieval, read-only SQL, OCR + evals | Retrieval metrics by source type; read-only SQL with role filter; OCR of the scans; `eval/` suite |
| Architecture | One endpoint, safety first, model vs code | Single `POST /ask`; guard before retrieval; code does auth, SQL, arithmetic and citation checks, the model only interprets and explains |
| Solution | Who sees what, cost of error, PRD + decisions | Access matrix and cost-of-error table in [PRD.md](../PRD.md); [DECISIONS.md](../DECISIONS.md) |
| Deployment | Live URL, keys off Git, backup model | Live URL on AWS; keys in secrets, `.env` ignored; fallback chain on OpenRouter using the same guard and validator for every model |
| Business | Payout risk, trust, hours saved | Cost-of-error ranking in the PRD; hours-saved to be measured from real answer times, not assumed |

### 7.3 Open point

An earlier summary of the deck mentioned about 60 hidden questions at 7 AM; the kit and this deck speak of 45 scenarios and 114 points. The relationship is not stated. The kit's `SCENARIOS.md` says the judges also ask unseen questions worded differently, so build and evaluate for question types, and treat the kit as the source of truth.
