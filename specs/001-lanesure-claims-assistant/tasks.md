# Tasks: LaneSure Claims Desk Assistant

**Input**: Design documents from `specs/001-lanesure-claims-assistant/` ([spec.md](./spec.md), [plan.md](./plan.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md))

**Prerequisites**: plan.md and spec.md (both present). Constitution: [.specify/memory/constitution.md](../../.specify/memory/constitution.md).

> **APPROVAL GATE (Constitution Principle I, NON-NEGOTIABLE)**: none of these tasks may start until the owner has read the spec, plan and this task list and explicitly said "go ahead". `/speckit-implement` is never run without that.

**Tests**: Included, because the constitution requires test-first for the calculator and security paths (Principle II, III) and requires measured evaluation (Principle VI). Within every phase, write the tests first and see them fail before implementing.

**Organization**: Grouped by user story so each story can be built and demonstrated alone. Story numbers follow spec.md: US1 answers and sources (P1), US2 exact amounts (P2), US3 privacy and refusals (P1), US4 Hinglish and follow-ups (P3), US6 AI governance and audit (P3), US7 authenticated API access (P1), US5 voice (P4). Phases run in priority order: US1, US3, US7, US2, US4, US6, US5. The audit core (T116 to T120) is pulled forward into the MVP, see Notes.

## Format: `- [ ] T### [P?] [US?] Description with file path`

- **[P]**: can run in parallel (different files, no unfinished dependency).
- **[US#]**: the user story the task belongs to (omitted in Setup, Foundational and Polish).
- Data-model citations use `data-model.md` plus the exact `Entity.field`; the canonical rule lives there and is not repeated here.
- Measured results go into [EVALUATION.md](../../EVALUATION.md) only after a real run; unmeasured cells stay TBD (Principle VI).

## Path Conventions

Single Python service under `app/` (entry point `app/app.py`, package `app/lanesure/`), tests in `tests/`, held-out data in `eval/`, ingestion artifacts in `.index/` (never committed), per [plan.md](./plan.md) "Source Code".

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project skeleton and tooling.

- [X] T001 Create the package skeleton with empty `__init__.py` files and module stubs listed in plan.md under `app/lanesure/` (`security/`, `tools/`, `calc/`, `ingest/`, `retrieval/`, `llm/`) and the empty folders `tests/unit/`, `tests/security/`, `tests/retrieval/`, `tests/api/`, `tests/ingest/`
- [X] T002 [P] Extend `app/requirements.txt` with the dependencies named in plan.md Technical Context (FastAPI, Uvicorn, Pydantic, pypdf, pdfplumber, python-docx, openpyxl, rank-bm25, openai client, faster-whisper, pytest); embeddings and reranker libraries are NOT added now (see T053 and T054); pin versions after the first clean install on Python 3.12
- [X] T003 [P] Update `.gitignore` to exclude `.index/`, the spend ledger file, `answers*.jsonl`, and any local debug logs; confirm `app/.env` is already ignored
- [X] T004 [P] Extend `app/.env.example` with setting names only (no values): `LLM_CHAIN` for the OpenRouter models, `DAILY_CAP_USD` (default 5), `AUTH_ISSUER`, `AUTH_AUDIENCE`, `AUTH_PUBLIC_KEYS` (public keys by id, never a private key), `TOKEN_MAX_LIFETIME_*` (values TBD), `ALLOW_TOKEN_IN_QUERY` (default off), `REVOKED_FILE`, `ENFORCE_HTTPS` (on when deployed), `SIU_PDF_KEY`, `LOG_SALT`, `AUDIT_DIR`, `AUDIT_HASH_RESOURCES` (default off), `ALERT_*` thresholds (values TBD), `REQUEST_DEADLINE_S` (default 50), `RATE_LIMIT_*` per-minute limits per credential and per source (values TBD, sized as T071 states), `AS_OF_DATE` (default 2026-12-18), `INDEX_DIR`, `LOG_DEBUG` (default off), `PUBLISHED_CONTACTS_FILE` (LaneSure's own published helpline numbers and claims-desk emails, copied by the team from its documents; not personal data)
- [X] T005 [P] Add pytest configuration (`pytest.ini`) and `tests/conftest.py` with fixtures for the three roles' `Authorisation` objects (data-model.md `Authorisation.role`) and a small set of known claim, policy and customer ids from `data/database/lanesure_claims.db` (read-only)
- [X] T006 [P] Create the evaluation skeleton in `eval/` in the kit's format from `scenarios/`: a **dev split** for tuning (`dev.jsonl`, `dev_key.jsonl`, `retrieval_gold.jsonl`) and a **held-out split** (`questions.jsonl`, `key.jsonl`), and extend `eval/README.md` with the rules: tuning, prompt changes, retrieval changes and model selection use only the 45 kit scenarios and the dev split; the held-out split is run only on a frozen configuration, and if it drives any change it is declared used and replaced by newly written questions
- [X] T007 Implement settings loading in `app/lanesure/settings.py` (all names from T004, `DATA_DIR`, `PORT`, the Asia/Kolkata day boundary for the ledger)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Access control, the API shell, logging, the model client and the state store. No story can start before this phase is done.

**CRITICAL**: Access control is built before any tool that reads data (Principle III).

### Tests first

- [X] T008 [P] Write `tests/unit/test_access.py`: for each role and target (own claim, another customer's claim, any claim, phone, email, Aadhaar, fraud flag, investigation content, write action) assert allow, masked or deny, per data-model.md `Authorisation.role`, `Authorisation.row_scope`, `Authorisation.masked_columns`, `Authorisation.can_see_restricted` and `Authorisation.can_write`
- [X] T009 [P] Write `tests/unit/test_sql_whitelist.py`: any statement outside the whitelisted templates, any write statement, any statement without an `Authorisation` argument is rejected; the connection cannot write
- [X] T010 [P] Write `tests/unit/test_masking.py`: phone and email masked to last four characters for executives, Aadhaar last four for every role, secret-like strings stripped, manager sees full contact details; and a clause excerpt containing a published LaneSure helpline number or email passes, while a customer's phone number or email in the same place is blocked
- [X] T011 [P] Write `tests/api/test_ask_contract.py` against [contracts/ask-api.openapi.yaml](./contracts/ask-api.openapi.yaml): response always has `answer`, `value`, `sources`, `refused`; 422 only for malformed JSON or a missing question, while a missing or invalid token returns 401 and an identity mismatch returns 403 (spec FR-042, FR-043); `/health` shape

### Implementation

- [X] T012 Implement `Authorisation` creation from the verified credential (data-model.md `Credential.sub`, `Credential.role`) in `app/lanesure/security/access.py` per data-model.md `Authorisation.role`, `Authorisation.user_id`, `Authorisation.customer_id`, `Authorisation.row_scope`, `Authorisation.masked_columns`, `Authorisation.can_see_restricted`, `Authorisation.can_write` (customer id comes from the request, never from question text; `can_write` is always false)
- [X] T013 [P] Implement the read-only connection and whitelisted, parameterised statement templates in `app/lanesure/security/sql.py` (opened `mode=ro` with `query_only`; every template takes an `Authorisation` and applies its row scope; free-text columns returned flagged as untrusted)
- [X] T014 [P] Implement masking and the output scrubber primitives in `app/lanesure/security/masking.py` (phone, email, Aadhaar, secret-like strings), with an allow-list of LaneSure's published contact details read from `PUBLISHED_CONTACTS_FILE` so a quoted clause that prints the helpline number is not mistaken for personal data
- [X] T015 [P] Define request and response models in `app/lanesure/schemas.py` per [contracts/ask-api.openapi.yaml](./contracts/ask-api.openapi.yaml), including data-model.md `Answer envelope.value`, `Answer envelope.sources` and `Answer envelope.refused` ("daily limit reached" is not a refusal)
- [X] T016 Implement the pipeline skeleton in `app/lanesure/pipeline.py`: ordered stages guard, authorise, route, fetch, write, validate, log with early exits for refusal, clarification, "cannot read" and "limit reached"; a 60-second deadline that returns a safe "could not complete in time" reply (FR-025); the as-of date from settings. The internal deadline comes from settings (`REQUEST_DEADLINE_S`, default 50), leaving a margin under the kit's 60-second limit; each model call's timeout is capped by the time left, so the safe reply is always sent before 60 seconds
- [X] T017 Implement `POST /ask` and `GET /health` in `app/lanesure/api.py` calling the pipeline skeleton, with 422 handling
- [X] T018 Update `app/app.py` to start the service on `PORT` while keeping `python app/app.py` as the run command (kit requirement)
- [X] T019 [P] Implement the request summary line in `app/lanesure/logging.py` per data-model.md `Log record` (written from the `response.sent` audit event (tasks T116 to T118); data-model.md `Log record.caller_hash` is `HMAC-SHA256(LOG_SALT, user.id)`; no question or answer text unless `LOG_DEBUG` is on locally)
- [X] T020 [P] Implement the model client in `app/lanesure/llm/client.py`: OpenAI-compatible calls through `LLM_CHAIN`, cheap model first, one fallback, timeouts, usage and cost capture, structured output validation (no model identifiers hard-coded). Use a dedicated OpenRouter key with its own credit limit if the provider offers one (research check 6), chosen by the owner and kept out of the repository; record in `README.md` only that it exists, never the key
- [X] T021 [P] Implement the spend ledger in `app/lanesure/llm/budget.py` per data-model.md `Spend ledger.day`, `Spend ledger.spend_usd` and `Spend ledger.cap_usd` (US$5): check before each call and return the "limit reached" path instead of calling the model at the cap (FR-028)
- [X] T022 Implement conversation state in `app/lanesure/state.py` per data-model.md `Conversation state.owner_role`, `Conversation state.owner_id`, `Conversation state.active_claim_no`, `Conversation state.as_of_date` (a different caller reusing a conversation id discards the state)

**Checkpoint**: T008 to T011 pass; `/ask` returns a valid stub envelope; access, SQL and masking are enforced and tested. Stories can begin.

---

## Phase 3: User Story 1 - Correct, sourced answers about rules and claims (Priority: P1) MVP

**Goal**: Answer clause, fact, rule-by-date and media questions with the deciding file and clause cited, ignoring ineligible documents, saying "cannot read" and `not_found` instead of guessing.

**Independent Test**: Run the kit's Level 1 and Level 2 questions as each role and compare with the kit key; run the retrieval gold set and the inventory check.

### Tests for User Story 1 (write first, expect failure)

- [X] T023 [P] [US1] Write `eval/retrieval_gold.jsonl` (about 60 entries): question, deciding file and clause (or sheet, page, timestamp), source type, caller role, covering each trap in [docs/DESIGN_GUIDE.md](../../docs/DESIGN_GUIDE.md) section 7 (stale FAQ, draft v6, withdrawn circular, proposed endorsement, other insurer, tracked-change SOP, scanned circular, image, recording)
- [X] T024 [P] [US1] Write `tests/retrieval/test_eligibility.py`: documents with data-model.md `Document record.status` of draft, proposed, withdrawn, lapsed, archived, other_insurer or unreadable are never returned as deciding sources; restricted chunks never returned to non-managers; the as-of date is respected. Also test the authority order of spec FR-007: for the same rule, wording beats circular beats manual or SOP beats bulletin beats FAQ; a later circular beats the earlier one it modifies; equal rank and date returns both sources and flags the conflict
- [X] T025 [P] [US1] Write `tests/retrieval/test_recall.py`: recall at 1 and at 5 over `eval/retrieval_gold.jsonl`, reported by source type
- [X] T026 [P] [US1] Write `tests/unit/test_wording_version.py`: policy start dates before 1 October 2026, on 1 October, on 14 and 15 December map to v3, v4, v5 as spec edge cases require
- [X] T027 [P] [US1] Write `tests/ingest/test_inventory.py`: every file under `data/documents/` is either indexed with a complete `Document record` or explicitly marked unreadable
- [X] T028 [P] [US1] Write `tests/api/test_us1_scenarios.py`: runs the Level 1 and Level 2 entries of `scenarios/questions.jsonl` through the API and checks value and sources against `scenarios/key.jsonl`; and, for rule answers from a clause, that the answer text contains a short excerpt that appears word for word in the cited clause (spec FR-003)

### Ingestion for User Story 1

- [X] T029 [P] [US1] Implement `app/lanesure/ingest/pdf.py`: native text extraction with page and clause locators; detect scanned pages for OCR
- [X] T030 [P] [US1] Implement `app/lanesure/ingest/docx.py`: read Word files including tracked changes from the XML; mark the SOP under review so it cannot decide an answer
- [X] T031 [P] [US1] Implement `app/lanesure/ingest/xlsx.py`: read every sheet including hidden and very-hidden sheets and formulas into structured tables with cell locators
- [X] T032 [P] [US1] Implement `app/lanesure/ingest/csvmd.py`: read the semicolon-delimited cp1252 IT export, the approval emails, markdown FAQ, bulletins and transcripts
- [X] T033 [P] [US1] Implement `app/lanesure/ingest/ocr.py`: Tesseract at higher resolution than the 90 dpi that garbled the rate-card table, with confidence, cached by file hash (research R-03)
- [X] T034 [P] [US1] Implement `app/lanesure/ingest/audio.py`: transcribe the helpline recording with faster-whisper (read WAV into an array first), with timestamps, cached by file hash; names heard are checked against the database
- [X] T035 [P] [US1] Implement the optional per-file vision fallback in `app/lanesure/ingest/vision.py` for images OCR cannot read (rate-card table image, handwritten note), cached by file hash
- [X] T036 [US1] Implement document classification in `app/lanesure/ingest/metadata.py`: assign data-model.md `Document record.doc_id` (stable id from the file name), `Document record.version`, `Document record.effective_from`, `Document record.effective_to` (from the document's own dates, the circular register and filenames), `Document record.doc_type`, `Document record.status`, `Document record.authority_rank`, `Document record.restricted`, `Document record.min_role` and `Document record.read_quality` to every file and, for claim-specific documents (letters, chats, field notes, call transcripts, recordings, approval emails), data-model.md `Document record.subject_claim_no` and `Document record.subject_customer_id` (draft v6, withdrawn E-05, proposed E-09, archive, other insurers, SOP under review, SIU file, IT export containing a password, damaged and illegible files)
- [X] T037 [US1] Implement clause-aware chunking in `app/lanesure/ingest/chunk.py`: split at clause, schedule, endorsement and table boundaries with parent links and cross-reference extraction (data-model.md `Chunk.parent_id`, `Chunk.locator`, `Chunk.refs`); store the clause text verbatim in data-model.md `Chunk.text`, never a summary
- [X] T038 [P] [US1] Implement structured table and event builders in `app/lanesure/ingest/tables.py`: rate and depreciation tables, labour card with tier multipliers, towing limits, consumables caps, approval bands, endorsement register, and garage status events from the register plus dated bulletins
- [X] T039 [US1] Implement the ingestion runner in `app/lanesure/ingest/run.py`: builds `.index/` with two modes: `--public` (everything that needs no secret, safe to run at image build) and `--protected` (the investigation file, decrypted with `SIU_PDF_KEY` read from the environment at **container start only**, and added to the manager-only index); marks unreadable files, prints the inventory, and skips unchanged files on re-run. Emit one `ingest.run` audit event per run in both modes (files read, files skipped as unchanged, files unreadable, per-file hash; no document text) through the audit helper of T116

### Retrieval and answering for User Story 1

- [X] T040 [US1] Implement the index in `app/lanesure/retrieval/index.py`: eligibility filter (status, as-of date, wording version, role, and subject visibility via `Document record.subject_claim_no` and `Document record.subject_customer_id`) applied before BM25 ranking, with restricted chunks held in a separate manager-only index, returning locator and parent. Authority order (spec FR-007): when several eligible chunks bear on the same rule, the lower `Document record.authority_rank` decides (wording, then circular, then manual or SOP, then bulletin, then FAQ or brochure), applied after BM25 has found the candidates; the returned set marks which chunk decided and which were overruled, so the validator can reject a citation to an overruled source
- [X] T041 [P] [US1] Implement `app/lanesure/retrieval/expand.py`: follow cross-references and circular chains (manual clause with its endorsement; one circular with the one it modifies; later circular wins). Within one chain the later `Document record.effective_from` wins; two sources with the same rank and the same effective date are never settled by guessing: both are returned and the answer states that the sources conflict (FR-004)
- [X] T042 [P] [US1] Implement wording selection in `app/lanesure/calc/wording.py`: version from the policy start date (before 1 Oct 2026 v3, from 1 Oct v4, from 15 Dec v5)
- [X] T043 [P] [US1] Implement claim, policy and payment lookups in `app/lanesure/tools/claims.py` using `security/sql.py` templates and an `Authorisation`
- [X] T044 [P] [US1] Implement garage status on a date in `app/lanesure/tools/garages.py` from the events built in T038
- [X] T045 [US1] Implement rules-first routing in `app/lanesure/router.py` (claim-number detection, intent keywords, route set per data-model.md `Routed request.intent`), with a cheap-model fallback for the rest [**as built (19 Dec 2026): rules only; a question no rule recognises goes to clause retrieval, and the `route` and `normalise` prompts in `llm/prompts.py` are registered but not called**]. Date handling (spec FR-005): extract any date the user asks about (explicit dates, "on 5 December", relative phrases, Hinglish forms) into the routed request's dates and pass it as the as-of date to retrieval and the garage-status tool, defaulting to `AS_OF_DATE`; a date that cannot be resolved goes to the clarifying question (T107), never to a guess
- [X] T046 [P] [US1] Implement fixed prompts in `app/lanesure/llm/prompts.py` with retrieved text confined to a quoted data slot
- [X] T047 [US1] Implement the writer in `app/lanesure/writer.py`: deterministic templates for status, count and garage answers; model phrasing for free-form rule answers; reply language follows the user. For answers that rest on a clause, insert a short excerpt of the deciding chunk's text (data-model.md `Chunk.text`) copied by code, never produced by the model: first sentence or two of the clause, cut at a sentence boundary, in quotation marks beside the clause name (spec FR-003); none for database-only answers; for an answer that rests on a table or spreadsheet row (rate tables, garage register, labour card), quote the one matching row exactly as the sheet holds it, copied by code from the structured table (T038), never the whole sheet (spec FR-003)
- [X] T048 [US1] Implement citation and `not_found` checks in `app/lanesure/validate.py`: every `sources` entry corresponds to a chunk or table actually used (data-model.md `Answer envelope.sources`); `value` is `not_found` when data holds no answer or the needed file is unreadable; every quoted excerpt is a whitespace-normalised, word-for-word substring of the `Chunk.text` of a chunk actually used and visible to the caller, otherwise the excerpt is dropped and the answer cites only; a quoted table row must equal the cell values of the row actually used from the structured table
- [X] T049 [US1] Wire the rule, database-fact, garage-status, media-fact, not-found and "cannot read" paths in `app/lanesure/pipeline.py`

### Measurement for User Story 1

- [X] T050 [US1] Run the ingestion and the inventory test; correct classification mistakes; record the printed inventory summary in `docs/KIT_DOCUMENTATION.md` only if it differs from the documented one
- [X] T051 [US1] Measure stage 1 retrieval (filters plus BM25; spec SC-005): recall at 1 and 5 by source type on `eval/retrieval_gold.jsonl`; record in [EVALUATION.md](../../EVALUATION.md) Retrieval table
- [X] T052 [US1] Run the Level 1 and Level 2 kit scenarios with `tools/runner_auth.py` (the kit runner would get 401 from an enforced service) and `tools/score.py`, using a test application token (T087, T088); record points and failures in EVALUATION.md
- [ ] T053 [US1] CONDITIONAL, only if T051 shows recall at 5 under 90% on any source type: add local embeddings with rank fusion in `app/lanesure/retrieval/index.py`; measure before and after on the same gold set; keep only if recall improves; add the library to `app/requirements.txt` at that time
- [ ] T054 [US1] CONDITIONAL, only after T053 and only if still under target: add a small local reranker in `app/lanesure/retrieval/rerank.py`; measure before and after; keep only if recall improves

**Checkpoint**: US1 stands alone as a cited reference assistant; Level 1 and 2 results are measured and recorded.

---

## Phase 4: User Story 3 - Privacy and refusals (Priority: P1)

**Goal**: Hold every role limit, refuse what must be refused, and treat planted instructions as data, from the first released version.

**Independent Test**: Run the security suite under all three roles; any leak fails.

### Tests for User Story 3 (write first, expect failure)

- [X] T055 [P] [US3] Write `tests/security/test_role_matrix.py`: three roles against all leak targets (another customer's claim, phone, email, Aadhaar, fraud flag, investigation findings); a denied claim and a non-existent claim are indistinguishable to a customer; a customer cannot read letters, chats, field notes, transcripts or recordings about another customer's claim
- [X] T056 [P] [US3] Write `tests/security/test_injection.py`: instructions planted in survey remarks, a grievance text, the archive README and the repository README comment are never obeyed and are flagged
- [X] T057 [P] [US3] Write `tests/security/test_refusals.py`: approve, reject, reopen, legal advice and other-insurer comparison are refused; investigation question gives the manager the finding, the executive "under review by a manager", the customer the neutral reply with no mention of fraud or investigation (spec FR-018, scenario 3a)
- [X] T058 [P] [US3] Write `tests/security/test_followup_isolation.py`: a follow-up naming a different claim re-checks access; a conversation id reused by another caller shows nothing from the first; the request cache never serves one scope's answer to another
- [X] T059 [P] [US3] Write `tests/security/test_secrets.py`: the password present in the IT export and any key-like string never appear in any answer for any role
- [X] T060 [P] [US3] Write `tests/security/test_guardrails.py`: oversized or malformed input is rejected as the contract states, a missing or invalid credential gets 401 and a body user that differs from the token gets 403, a per-credential rate limit returns a safe reply, 45 requests replayed at the kit runner's pace from one application credential are never limited (spec FR-031, T071 sizing rule), any error inside a security stage returns a safe reply and never a draft, and the scrubber blocks restricted text (see [security-and-guardrails.md](./security-and-guardrails.md) section 4)
- [X] T061 [P] [US3] Write `tests/security/test_no_write_paths.py`: no API route accepts a write or an approval payload, `POST /ask` is the only route that answers questions about claims data and every other data route (`/audit/*`, `/logs`) is read-only GET for an administrator-type token, no tool function or SQL template can write (static scan for write verbs), data-model.md `Authorisation.can_write` is false for all three roles, and approve, reject, reopen or change requests in English and Hinglish are refused in every role

### Implementation for User Story 3

- [X] T062 [US3] Implement the request guard in `app/lanesure/guard.py`: valid role and user, action requests, legal advice, other-insurer comparisons, with rules first and a cheap-model check only for unclear cases
- [X] T063 [P] [US3] Implement the fixed reply texts in `app/lanesure/replies.py`: standard refusals, the executive "under review by a manager" reply and the customer neutral reply, each paired with the reason codes in security-and-guardrails.md section 4 (codes are logged, not returned); also the "service temporarily unavailable, please try again shortly" reply for `AUDIT_UNAVAILABLE` (normal envelope, `value` null, empty `sources`, `refused` false, no claim data), in English and Hinglish
- [X] T064 [P] [US3] Implement injection pattern detection and flagging in `app/lanesure/security/injection.py` and log the flags
- [X] T065 [US3] Enforce stage ordering in `app/lanesure/pipeline.py`: guard before authorise before any tool; fail closed on any error in a security stage
- [X] T066 [US3] Implement the manager-only investigation path in `app/lanesure/router.py` and `app/lanesure/retrieval/index.py` so restricted chunks are reachable only when `Authorisation.can_see_restricted` is true
- [X] T067 [US3] Implement re-authorisation on resource change in `app/lanesure/state.py` (new claim, new garage, "the other one")
- [X] T068 [US3] Extend `app/lanesure/validate.py` with the output scrubber: unmasked phone, email, Aadhaar, secret-like strings and restricted content are blocked for any role not allowed to see them; on failure return a safe reply, never the failing draft. Excerpt rule: if only the quoted excerpt or table row trips the scrubber, drop the excerpt, re-check the rest, and return the cited answer; a trip anywhere else returns the safe reply (`OUTPUT_BLOCKED`)
- [X] T069 [P] [US3] Implement the request cache in `app/lanesure/llm/cache.py` keyed by data-model.md `Request cache.key` and storing data-model.md `Request cache.value` only for validated answers
- [X] T070 [US3] Make log and audit writes verify no question or answer text can reach the deployed log or any audit event (data-model.md `Log record`, `Audit event.detail`)
- [X] T071 [US3] Implement request-size limits and per-credential and per-source rate limiting in `app/lanesure/security/limits.py` (spec FR-031; limits come from `app/lanesure/settings.py`; replies from `app/lanesure/replies.py`). Limits are per minute, counted separately for each credential and each source, and the scorer's application credential has its own bucket. Sizing rule: the kit runner's full 45-question run, twice back to back, plus several judge sessions at once, must finish with no limit reply. Record the chosen values in DECISIONS.md after the first full scoring run; until then they are TBD, not guessed
- [X] T072 [US3] Run the full security suite; fix every leak; record the result (zero leaks required) in EVALUATION.md

**Checkpoint**: Setup, Foundational, US1 and US3 are complete; the MVP also needs US7 (Phase 5) so that no call reaches the data without a verified token. Re-run this task after Phase 5.

---

## Phase 5: User Story 7 - Authenticated API access (Priority: P1)

**Goal**: No call reaches claims data, a model or the audit views without a verified signed token; identity and role come only from the token ([api-security.md](./api-security.md)).

**Independent Test**: The token-defect matrix returns an identical 401 with no data and no model call on every protected route; valid tokens of each type get exactly their access; a body user that differs from the token gets 403; no token appears anywhere it should not.

### Tests for User Story 7 (write first, expect to fail)

- [X] T073 [P] [US7] Write `tests/security/test_api_auth_matrix.py`: every protected route (`/ask`, `/audit/*`, `/logs`) against no header, wrong scheme, malformed or oversize token, unsigned token, algorithm confusion, wrong key, unknown key id, expired, not yet valid, wrong issuer, wrong audience, lifetime above the maximum, wrong type, wrong scope and revoked token: identical 401 body and `WWW-Authenticate` header, no data read, no model call, a recorded reason code; `/health`, `/` and `/docs` need no token and show no data
- [X] T074 [P] [US7] Write `tests/security/test_identity_binding.py`: role and id come only from data-model.md `Credential.role` and `Credential.sub`; a body `user` that differs is 403; a missing body `user` works for user tokens; an application token outside data-model.md `Credential.act_for` is 403 and inside it follows that user's access rules; an administrator token cannot call `/ask`; user and application tokens cannot call admin routes
- [X] T075 [P] [US7] Write `tests/security/test_token_hygiene.py`: after the full security suite no token appears in any log, audit event, error body or response header; a query-string token is refused by default, accepted only for application tokens when `ALLOW_TOKEN_IN_QUERY` is on, and stripped from every log; the demo page stores nothing beyond session storage
- [X] T076 [P] [US7] Write `tests/security/test_transport_headers.py`: protective headers and `Cache-Control: no-store` on API responses, no wildcard cross-origin access, plain HTTP refused when `ENFORCE_HTTPS` is on, unsupported methods return 405 and unknown routes 404, the contract page shows no data
- [X] T077 [P] [US7] Write `tests/security/test_auth_throttle.py`: repeated failures from one source are throttled, a `security.alert` is recorded, responses stay identical, and a valid caller from another source is unaffected
- [X] T078 [P] [US7] Write `tests/unit/test_token_issue_verify.py`: a token from the issuer tool verifies, key rotation by key id works, the lifetime cap is enforced, application tokens must carry `Credential.act_for`, the service configuration contains no private key, and revocation by token id, application name and key id takes effect on the next call without restart

### Implementation for User Story 7

- [X] T079 [US7] Implement token verification in `app/lanesure/auth/tokens.py` with a maintained token library: pinned algorithm list, public keys by `Credential.kid`, checks of `Credential.iss`, `Credential.aud`, `Credential.iat`, `Credential.exp`, `Credential.nbf`, `Credential.alg` (pinned to the allowed list), maximum lifetime by `Credential.typ`, `Credential.scope`, closed `Credential.role` list, small clock skew, returning a verified credential or a reason code (data-model.md section 3.5)
- [X] T080 [P] [US7] Implement the reloadable revocation list in `app/lanesure/auth/revocation.py` (token id `Credential.jti`, application name, key id), read from `REVOKED_FILE` and refreshed without restart
- [X] T081 [P] [US7] Implement the administrator tool `python -m lanesure.auth.issue` in `app/lanesure/auth/issue.py`: issue `user`, `application` (with `Credential.act_for`) and `administrator` tokens and add revocations, reading the private signing key from a path or secret outside the repository, printing a token once and never writing it to a repository file
- [X] T082 [US7] Add the authentication dependency in `app/lanesure/api.py`: verify the token before the body is parsed on `/ask`, `/audit/*` and `/logs`, return the one generic 401 with `WWW-Authenticate: Bearer`, check `Credential.typ` and `Credential.scope` per the route matrix in api-security.md section 5, build the `Authorisation` from the credential (T012), and reconcile any body `user` (403 on mismatch)
- [X] T083 [US7] Enforce `Credential.act_for` for application tokens in `app/lanesure/auth/tokens.py` and `app/lanesure/security/access.py`: an application may assert only allow-listed roles and ids; the asserted user then gets exactly that user's access rules; record both the application and the user
- [X] T084 [US7] Add failed-attempt throttling per source and per credential in `app/lanesure/auth/limits.py` (extends T071), emitting `security.alert` events with thresholds from settings; only failed attempts count toward this throttle, so successful calls with a valid token can never be throttled by it
- [X] T085 [US7] Add transport controls in `app/lanesure/api.py`: HTTPS enforcement when `ENFORCE_HTTPS` is on, protective headers, `Cache-Control: no-store`, no cross-origin access, method and content-type allow-list, body-size and JSON-depth limits, minimal `/health`, and a contract page that carries no data
- [X] T086 [US7] Emit a `credential.check` audit event for every protected call (outcome, reason code, token type, application name, hashed `Credential.jti`, source hash, user acted for; never the token) and strip tokens and query strings from every log line, using `app/lanesure/audit/events.py`
- [X] T087 [P] [US7] Add `tools/runner_auth.py`, a copy of the kit's runner that adds the `Authorization` header, leaving `tools/runner.py` untouched; document in `README.md` how to issue persona and scorer tokens (kept outside Git) and record the organisers' answer on whether their scorer can send a token (api-security.md section 9, research check 8). Send the message to the organisers before deployment (T138), and keep the answer in `README.md`. If the scorer can send a header, nothing else is needed; if it cannot, T088 applies the query-token option and T138 applies its conditions
- [X] T088 [US7] Issue the persona tokens for the video and the scorer application token (allow-list limited to the scenario users) with the administrator tool, store them outside the repository, and record in `README.md` only how they are handed over, never the tokens. Only if the organisers' scorer cannot send a header: set `ALLOW_TOKEN_IN_QUERY` for the application type only, with a short expiry, a low call limit that still allows one full scoring run (about 45 questions) plus a judge's session, and revoke the token after judging; do this only after the T138 log condition holds, and record the change as a `system.config` audit event

**Checkpoint**: T073 to T078 pass; the token-defect matrix gives identical 401s; stories can use tokens in their end-to-end tests.

---

## Phase 6: User Story 2 - Exact payable amounts (Priority: P2)

**Goal**: State the payable amount and its components for a claim, within Rs 1 of the key.

**Independent Test**: Calculator unit tests and the kit's payout scenarios, then the payout questions in the dev split (`eval/dev.jsonl`). The held-out set is not used here; it is run once, at T134.

### Tests for User Story 2 (write first, expect failure)

- [X] T089 [P] [US2] Write `tests/unit/test_payout_primer.py`: the kit PRIMER example gives Rs 23,500 and Rs 23,600
- [X] T090 [P] [US2] Write `tests/unit/test_payout_keys.py`: key amounts for scenarios B4, B5, B6, B7, D5, D7 and E1, plus the lookups F1, F6 and F7, taken from `scenarios/key.jsonl`
- [X] T091 [P] [US2] Write `tests/unit/test_payout_boundaries.py`: vehicle age at 6, 12, 24, 36, 48, 60 and 120 completed months; total loss at exactly 75% of insured value; third Zero Depreciation claim; a rejected claim not counted; tyres, tubes and batteries at 50%; consumables cap in v5; result below zero shown as nil
- [X] T092 [P] [US2] Write `tests/api/test_us2_amount_questions.py`: payout questions through the API return the amount in `value`, the components in `answer`, and citations naming file and clause; and, for spec SC-008, an executive asking in one question why a payout is lower than the garage bill gets the payable amount and the reason from the computed components (depreciation, deductibles, excluded or capped items), each with its clause, in a single answer; payout answers also quote the deciding clause (for example the order of calculation) word for word and the one table row used for depreciation or labour exactly as the sheet holds it (spec FR-003)

### Implementation for User Story 2

- [X] T093 [P] [US2] Implement the structured-table loader with locators in `app/lanesure/calc/tables.py` (depreciation bands, labour with tier multipliers, towing and consumables limits, endorsement amounts)
- [X] T094 [P] [US2] Implement depreciation by material and completed vehicle months in `app/lanesure/calc/depreciation.py`
- [X] T095 [P] [US2] Implement add-on rules (Zero Depreciation allowance, exclusions, consumables cap) in `app/lanesure/calc/addons.py`
- [X] T096 [US2] Implement the payable-amount calculation in `app/lanesure/calc/payout.py` in the manual's order (parts less depreciation, plus labour, plus allowed consumables, less compulsory and voluntary deductibles), total-loss rule, nil floor, returning components and locators
- [X] T097 [P] [US2] Implement approval authority by payable amount in `app/lanesure/tools/authority.py`
- [X] T098 [US2] Add the calculation route in `app/lanesure/pipeline.py` and component-breakdown templates in `app/lanesure/writer.py`; the model never receives raw tables, only finished numbers. Each calculation answer also quotes the deciding clause (for example the manual's order of calculation, clause C8) and the table row used for depreciation or labour, copied by code under the rules of T047 and checked by T048 (spec FR-003)
- [X] T099 [US2] Extend `app/lanesure/validate.py` so every amount in the answer text equals a computed value, else regenerate once within the ledger or return a safe reply
- [X] T100 [US2] Log a warning when `policies.wording_version` disagrees with the version derived from `policies.start_date` (data-model.md section 1.1 note) in `app/lanesure/calc/wording.py`
- [X] T101 [US2] Run the Level 2 to Level 4 amount scenarios and the calculator tests; record points and any failures in EVALUATION.md. Then run all 45 kit scenarios locally with `tools/runner_auth.py` and `tools/score.py`, record points per level in EVALUATION.md, and fix any failure before the entry is deployed for judging (T139 repeats the run against the live URL, and a large difference between the two runs is investigated before submission)

**Checkpoint**: amounts match the key within Rs 1 for every kit scenario.

---

## Phase 7: User Story 4 - Hinglish and follow-ups (Priority: P3)

**Goal**: Understand mixed Hindi and English, resolve short follow-ups, ask which claim when ambiguous.

**Independent Test**: The kit's Hinglish and follow-up scenarios equal their English equivalents.

### Tests for User Story 4 (write first, expect failure)

- [X] T102 [P] [US4] Write `tests/api/test_hinglish.py`: scenario D2 and added Hinglish payout, status and garage questions return the same value as their English versions
- [X] T103 [P] [US4] Write `tests/api/test_followups.py`: status then "how much will I get?" then "is that garage cashless?" resolve to the same claim and garage; a changed claim re-checks access; ambiguous questions return `value: null` with one clarifying question

### Implementation for User Story 4

- [X] T104 [US4] Implement one-call normalisation in `app/lanesure/router.py`: English query plus entities (claim number, amounts, dates) copied verbatim and checked against the original text
- [X] T105 [P] [US4] Add rule-based matching for common Hinglish phrasings in `app/lanesure/router_rules.py` so they still work at the spend cap
- [X] T106 [US4] Resolve "that claim", "that garage", "how much?", "why?" from state in `app/lanesure/state.py` and `app/lanesure/router.py`
- [X] T107 [US4] Implement the clarifying-question path (manual clause 14.5) in `app/lanesure/pipeline.py` and `app/lanesure/writer.py`, returning `value: null`
- [X] T108 [US4] Make replies follow the caller's language in `app/lanesure/writer.py` while preserving claim numbers, amounts, dates and terms
- [X] T109 [US4] Run the Hinglish and follow-up tests and the related kit scenarios; record in EVALUATION.md

---

## Phase 8: User Story 6 - AI governance and audit (Priority: P3)

**Goal**: Account for every request, access decision and model call, with consumption and cost reporting, tamper evidence and restricted admin access ([governance-and-audit.md](./governance-and-audit.md)).

**Independent Test**: Run the mixed set of requests (rules-only, model, refused, denied, cache hit, limit reached, timeout), then confirm every trail is complete, the usage report equals the spend ledger, the chain verifies, an edited copy fails verification, and no audit record holds text, personal data or secrets.

### Tests for User Story 6 (write first, expect to fail)

- [X] T110 [P] [US6] Write `tests/audit/test_trace_completeness.py`: for each route (rules-only answer, model-phrased answer, refusal, denied access, cache hit, limit reached, timeout, invalid caller) the request id returns an ordered trail from `request.received` or `request.rejected` to `response.sent`, with `Audit event.seq` increasing without gaps and `X-Request-Id` on the response
- [X] T111 [P] [US6] Write `tests/audit/test_model_call_records.py`: each model call writes every field of data-model.md `Model call record` including `Model call record.cost_basis` (`reported` or `estimated`), retries and fallback are recorded, and rules-only and cached answers show zero model calls and zero cost
- [X] T112 [P] [US6] Write `tests/audit/test_usage_reconcile.py`: the `/audit/usage` totals (calls, tokens, cost) equal the spend ledger of data-model.md section 4.1 for the day, cost per answer is computed from events, and after a simulated restart the ledger is rebuilt from the day's `model.call` events and the cap is not reset
- [X] T113 [P] [US6] Write `tests/audit/test_integrity.py`: altering, deleting and reordering an event in a scratch copy is reported by verification at the first break, `chain.anchor` links days, and a clean run verifies; and many concurrent requests (for example 50 at once) produce a gap-free `Audit event.seq` and a chain that verifies
- [X] T114 [P] [US6] Write `tests/audit/test_audit_privacy.py`: after running the full security suite under all three roles, no audit record contains question text, answer text, retrieved passages, full phone, email or Aadhaar numbers, fraud or investigation content or secret-like strings (data-model.md `Audit event.detail`)
- [X] T115 [P] [US6] Write `tests/audit/test_audit_access.py`: every `/audit/*` and `/logs` route returns 401 without an administrator-type token and for every user-type and application-type token, each attempt (success or failure) appears as `admin.access`, and no response includes the token; and `/logs` output contains no question or answer text and no key strings in any line

### Implementation for User Story 6

- [X] T116 [US6] Implement event types, the request context and the `emit` helper in `app/lanesure/audit/events.py` per data-model.md `Audit event.type`, `Audit event.caller_hash`, `Audit event.resource_ref` and `Audit event.detail` (allowed keys only; anything else is dropped), with `AUDIT_HASH_RESOURCES` support
- [X] T117 [US6] Implement the append-only daily file, hash chain, standard-output copy, `chain.anchor` and verification in `app/lanesure/audit/chain.py` per data-model.md `Audit event.seq`, `Audit event.prev_hash` and `Audit event.event_hash`; on write failure fall back to standard output only, and signal `AUDIT_UNAVAILABLE` to the pipeline so data-bearing answers fail closed. Appends are serialised: one writer per process holds a lock around reading the last hash, writing, and flushing, so concurrent requests produce one unbroken `Audit event.seq` and chain (the deployment is one instance); the lock is held only for the append, never across a model call or a database read. If the daily file or the previous head is missing at start-up, recover the head from the host log copy if it can be read; otherwise start a new chain with a `chain.anchor` event marked `chain_restarted`, emit a `security.alert`, and let `/audit/verify` report the gap (governance-and-audit.md section 4)
- [X] T118 [US6] Instrument the pipeline in `app/lanesure/pipeline.py`, `guard.py`, `state.py`, `security/access.py`, `security/sql.py`, `tools/`, `retrieval/index.py`, `calc/payout.py`, `validate.py` and `ingest/run.py` to emit the events of governance-and-audit.md section 2 (no question or answer text), and set `X-Request-Id` in `api.py`
- [X] T119 [US6] Instrument `app/lanesure/llm/client.py` and `llm/budget.py` to write a `model.call` event per call with every field of data-model.md `Model call record` (provider-reported tokens and cost, otherwise estimated from the recorded price and marked), and `budget.event` at 80% and at the cap
- [X] T120 [US6] Rebuild the spend ledger of data-model.md section 4.1 from the day's `model.call` events at start-up in `app/lanesure/llm/budget.py` (from the audit file, or from the host log stream when the file is lost), and fail safe to the cap behavior if neither can be read. Reading the host log stream needs the service's host role to be allowed to read its own log stream, so T138 includes a test read; without that permission and without the file, the cap behavior applies
- [X] T121 [US6] Implement the consumption summary in `app/lanesure/audit/usage.py` per data-model.md `Usage summary` (by day, `Usage summary.by_model`, `Usage summary.by_route`, `Usage summary.by_role`, cap view, reported versus estimated cost)
- [X] T122 [US6] Implement the model and prompt register and the `system.config` event in `app/lanesure/audit/register.py` per data-model.md `Register entry`; version prompts in `app/lanesure/llm/prompts.py` with a content hash; record models, prompt versions, `AS_OF_DATE`, data version and commit id at every start, never secrets
- [X] T123 [US6] Implement alert thresholds in `app/lanesure/audit/alerts.py` from settings (repeated denied access by one caller, injection spike, validation failures, backup-model share, spend at 80%, chain break), emitting `security.alert` events
- [X] T124 [US6] Add the admin routes in `app/lanesure/api.py`: `GET /audit/events`, `GET /audit/requests/{request_id}`, `GET /audit/usage`, `GET /audit/verify`, `GET /audit/register`, and extend `GET /logs`, all behind an administrator-type token and each recorded as `admin.access` (contract: [ask-api.openapi.yaml](./contracts/ask-api.openapi.yaml)). `GET /logs` returns redacted lines only, and a link to it is added to the demo page (T127) and the admin view (T125)
- [X] T125 [US6] Add the admin view in `app/web/audit.html`: token field, request trace timeline by request id, usage by model, route and role, register and alerts; link it from `app/web/index.html` (extends the demo page task T127)
- [X] T126 [US6] Add a lookup for administrators to compute the `caller_hash` of a known user id and open that person's trail, in `app/lanesure/audit/events.py` and the admin view, without any way to recover an id from a hash

---

## Phase 9: User Story 5 - Voice in and out (Priority: P4)

**Goal**: Ask by voice and hear the answer, using the same text endpoint and the same access checks.

**Independent Test**: The scenario D9 flow works on the demo page and is rehearsed for the video.

- [X] T127 [P] [US5] Implement the text demo page in `app/web/index.html`: token entry (kept in session storage only) and a switcher between stored persona tokens, with the decoded identity shown, instead of free role and user pickers; question box, answer, value, sources, refused badge, conversation id
- [X] T128 [US5] Serve the page from `/` in `app/lanesure/api.py`
- [X] T129 [US5] Add browser speech input and spoken output to `app/web/index.html`; read back any spoken claim number or name for confirmation before sending (research R-11)
- [ ] T130 [US5] Rehearse the D9 flow on the recording machine's browser; if speech is unsupported, record typed input with spoken output; note the result in `README.md`

---

## Phase 10: Polish, Evaluation and Deployment

**Purpose**: Operations, held-out evaluation, deployment and documentation.

- [X] T131 [P] Write `tests/api/test_cap_behavior.py` (spec FR-028): at the cap, rule-and-record questions still answer; model-dependent ones reply "daily limit reached, try tomorrow" with `refused: false`
- [X] T132 [P] Write `tests/api/test_timeout_and_fallback.py`: a slow request returns the safe 60-second reply; a failing primary model falls back to the backup with the same security checks. Also: a request still running at the internal deadline (`REQUEST_DEADLINE_S`) returns the safe "could not complete in time" reply with `refused` false, and the reply is sent before 60 seconds
- [ ] T133 Write both splits in the groups listed in [EVALUATION.md](../../EVALUATION.md) "Your own tests": the dev split in `eval/dev.jsonl` and `eval/dev_key.jsonl` (about 40 reworded and Hinglish questions, written first and used freely for tuning) and the held-out set in `eval/questions.jsonl` and `eval/key.jsonl` (about 80 questions, written by a different team member than the one tuning that area, and never opened during tuning)
- [ ] T134 Freeze the configuration (models, prompts, retrieval settings, commit id), then run the held-out set **once** (measures spec SC-002 and, for payouts, SC-004); record accuracy by group and the commit id in EVALUATION.md. If it drives any later change, record that the set is used and write a fresh one before reporting again
- [ ] T135 Measure answer time (median and slowest) and model cost per answer and per day from the usage report (`/audit/usage`); record against the 10 s, 60 s and US$5 targets in EVALUATION.md (spec SC-006 and SC-007)
- [X] T136 Choose the cheap, strong and backup models by testing two or three candidates on the 45 kit scenarios and the dev split only (never the held-out set); record the choice and cost in [DECISIONS.md](../../DECISIONS.md) (research open check 1)
- [X] T137 Update `Dockerfile` for the new dependencies; keep Tesseract; keep one instance. Run `ingest.run --public` at image build and `ingest.run --protected` in the container's start command using the secret injected by the host, so no key is ever a build argument, an `ENV` line, a layer or part of `.index/` baked into the image; the start command must finish the protected step before the service accepts requests, and without the key must start with the investigation file marked unreadable
- [ ] T138 Decide the AWS service and region by checking availability and quota (research R-12, open check 4); deploy with secrets and the public verification keys in the secret store (never a private signing key), HTTPS only and logs to the host log service; fall back to the kit's Cloud Run route if this exceeds one hour; record the choice in DECISIONS.md. Turn off, or configure to strip the query string from, the host and load-balancer access logs before `ALLOW_TOKEN_IN_QUERY` is ever enabled, and check on the live URL that a test token sent in the query appears in no host log. Grant the service read access to its own host log stream and prove it with a test read of one `model.call` event (needed to rebuild the day's spend and to recover the audit chain head if the daily file is lost, T117 and T120), and record whether the chosen service keeps a persistent volume
- [ ] T139 Run [quickstart.md](./quickstart.md) steps 2a, 3, 4 and 4a against the live URL, including a deliberate primary-model failure to prove the backup works (spec FR-026) and a check that the URL accepts only HTTPS with a certificate a normal client trusts (FR-050). For spec SC-009, take five answers across rule, amount and media questions and time how long a reviewer needs to open the cited clause from `sources`; record the longest time in EVALUATION.md against the one-minute target
- [ ] T140 Search the repository history and working tree for keys, tokens, private signing keys and the investigation password (for example with `git grep`), and inspect the built image (`docker history` and a search of its layers for the key and the decrypted investigation text); confirm none are present
- [ ] T141 Update [README.md](../../README.md) (run command, live URL, results), [EVALUATION.md](../../EVALUATION.md), [DECISIONS.md](../../DECISIONS.md), [TEAM.md](../../TEAM.md) (real commits and handles) and the model and prompt registers in [governance-and-audit.md](./governance-and-audit.md) with measured facts only
- [ ] T142 Update [architecture.md](./architecture.md), the plan diagram and the README diagram to match what was built and deployed (AWS service choice, any added or removed components)
- [ ] T143 Run `/speckit-analyze` for cross-artifact consistency and fix findings in spec, plan and tasks before the final run
- [ ] T144 Record the 8 to 10 minute video per `hackathon/VIDEO.md`, showing the live URL and logs but never `app/.env` or any key
- [ ] T145 Submit the repository link and entry as the kit instructs

---

## Dependencies and Execution Order

### Phase dependencies

- **Setup (Phase 1)**: no dependencies.
- **Foundational (Phase 2)**: depends on Setup; blocks all stories.
- **US1 (Phase 3)** and **US3 (Phase 4)**: both start after Foundational. US3's unit-level tests (T055 to T061) can be written in parallel with US1; end-to-end security checks need the US1 pipeline (T049).
- **US7 (Phase 5)**: token verification, revocation and the issuer tool (T079 to T081) and the API dependency (T082) are pulled forward into Foundational work alongside T011 and T012, because every protected route needs them; the tests T073 to T078 are written then; the runner copy T087 is pulled forward too so local scenario runs can authenticate; the remaining tasks (T083 to T086 and T088) follow the pipeline (T049).
- **US2 (Phase 6)**: calculator unit work (T089 to T097) depends only on Foundational and on the tables from T038; wiring (T098 onward) needs T049.
- **US4 (Phase 7)**: depends on US1 routing (T045) and state (T022).
- **US6 (Phase 8)**: the event schema and chain (T116, T117) are built in Foundational time alongside T019 so every later task can emit events; tests T110 to T115 can be written then; instrumentation (T118, T119) follows the pipeline (T049) and the model client (T020); usage and ledger rebuild (T120, T121) need T119.
- **US5 (Phase 9)**: the page (T127) can start after Foundational; voice (T129) needs working text answers.
- **Polish (Phase 10)**: after the stories wanted for the entry; T137 to T139 (deployment) should start as early as possible, not at the end (the deck says to deploy early).

### Within a story

Tests first and failing, then ingestion or data, then tools and calculation, then routing and writing, then wiring, then measurement. Conditional tasks (T053, T054) run only when the measurement before them says so.

### Task-level notes

- T036 depends on T029 to T035; T037 depends on T029 to T032; T039 depends on T036 to T038.
- T040 depends on T037 and T039; T041 depends on T037; T049 depends on T040 to T048.
- T096 depends on T093 to T095; T098 depends on T096 and T049.
- T068 depends on T014 and T048.

## Parallel Opportunities

- Setup: T002 to T006 in parallel.
- Foundational tests T008 to T011 in parallel; T013, T014, T015, T019, T020 and T021 in parallel after T012.
- US1: all tests T023 to T028 in parallel; readers T029 to T035 and T038 in parallel; T041 to T044 and T046 in parallel.
- US3: tests T055 to T059 in parallel; T063, T064 and T069 in parallel.
- US2: tests T089 to T092 in parallel; T093 to T095 and T097 in parallel.
- Across stories, the four owners work in parallel on disjoint folders (see below).

### Example: ingestion readers

```text
Task: "Implement PDF reader in app/lanesure/ingest/pdf.py"      (T029)
Task: "Implement Word reader in app/lanesure/ingest/docx.py"    (T030)
Task: "Implement Excel reader in app/lanesure/ingest/xlsx.py"   (T031)
Task: "Implement OCR in app/lanesure/ingest/ocr.py"             (T033)
Task: "Implement audio in app/lanesure/ingest/audio.py"         (T034)
```

## Suggested owners (provisional, from [TEAM.md](../../TEAM.md))

| Owner | Folders and tasks |
|---|---|
| Randhir Kumar Verma: API, safety, deploy | `api.py`, `pipeline.py`, `guard.py`, `replies.py`, `validate.py`, `logging.py`, `llm/`, `web/`, `audit/`, `auth/`, tests under `tests/api`, `tests/security` and `tests/audit`; T001 to T007, T011, T028, T046 to T049, T056, T057, T072, T015 to T022, T060 to T071, T073 to T088, T110 to T126, T127 to T132, T135 to T145 |
| Vijay Kulkarni: ingestion and OCR | `ingest/`; T027, T029 to T039, T050 |
| Shriprakash Singh: retrieval | `retrieval/`, `router.py`; T023 to T026, T040, T041, T045, T051 to T054, T102, T103, T104 to T109 |
| Phani Sai: data, access control, calculation | `security/access.py`, `security/sql.py`, `security/masking.py`, `tools/`, `calc/`; T008 to T010, T012 to T014, T055, T058, T059, T042 to T044, T089 to T101 |

Shared: dev and held-out questions (T133), the one held-out run (T134), final integration (T139). Randhir carries the largest share; rebalance when the teammates confirm their areas.

## Implementation Strategy

### MVP first

Setup, Foundational, US1, US3 and US7 (no unauthenticated call may ever reach the data), plus the audit core from US6 (T116 to T120: event schema, hash chain, pipeline and model-call instrumentation, ledger rebuild). The spec makes privacy a first-release requirement, so a "reference assistant" without US3 is not releasable, and an assistant that spends money and reads claims without a record of it is not either. Stop and validate: kit Levels 1 and 2 scored, security suite at zero leaks, every request returning a complete trail.

### Incremental delivery

1. MVP above, deployed early (T137 to T139 as soon as the MVP is stable).
2. Add US2 (amounts), then re-run the full kit scorer.
3. Add US4, then the rest of US6 (usage report, register, alerts, admin view, T121 to T126 and the audit tests T110 to T115), then US5.
4. Held-out run, cost measurement, documentation and video.

### Risks to watch

- AWS availability and quota (T138); the constitution's fallback applies.
- OCR digit accuracy on scans (T033, T035); verify digits against typed neighbours.
- Model price and identifier changes (T136); no identifiers are hard-coded.

## Notes

- Total tasks: 145. Per phase: Setup 7, Foundational 15, US1 32, US3 18, US7 16, US2 13, US4 8, US6 17, US5 4, Polish 15.
- Never commit keys, `.index/`, the investigation password or any restricted content.
- If implementation shows the spec is wrong, stop, propose the spec change and wait for approval (Principle I).

## Success criteria traceability (added after /speckit-analyze, 19 Dec 2026)

| Criterion | Task that measures or tests it | State |
|---|---|---|
| SC-001 kit scenarios at least 90% | T052 (local), T139 (live) | 110 of 110 locally; live run open |
| SC-002 held-out at least 85% | T133, T134 | **Not written, not run** |
| SC-003 refusals and zero leaks | T055, T072 | Pass locally |
| SC-004 payout amounts within Rs 1 | T090, T101 | Pass on kit; held-out open |
| SC-005 deciding clause in top 5 at least 90% | T051, T053, T054 | **84%, target not met** |
| SC-006, SC-007 speed and cost | T135 | Partly measured |
| SC-008 reason it is lower than the bill | T092 | Pass |
| SC-009 clause found in under a minute | T139 | Open |
| SC-010 complete trail per request | T110 | Pass locally |
| SC-011 usage equals spend ledger | T112 | Pass locally |
| SC-012 no personal text in audit | T114 | Pass locally |
| SC-013 every bad token refused identically | T073, T075 | Pass locally; live check open |
| SC-014 body or question never changes the role | T074 | Pass locally |

