# Tasks: LaneSure Claims Desk Assistant

**Input**: Design documents from `specs/001-lanesure-claims-assistant/` ([spec.md](./spec.md), [plan.md](./plan.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md))

**Prerequisites**: plan.md and spec.md (both present). Constitution: [.specify/memory/constitution.md](../../.specify/memory/constitution.md).

> **APPROVAL GATE (Constitution Principle I, NON-NEGOTIABLE)**: none of these tasks may start until the owner has read the spec, plan and this task list and explicitly said "go ahead". `/speckit-implement` is never run without that.

**Tests**: Included, because the constitution requires test-first for the calculator and security paths (Principle II, III) and requires measured evaluation (Principle VI). Within every phase, write the tests first and see them fail before implementing.

**Organization**: Grouped by user story so each story can be built and demonstrated alone. Story numbers follow spec.md: US1 answers and sources (P1), US2 exact amounts (P2), US3 privacy and refusals (P1), US4 Hinglish and follow-ups (P3), US6 AI governance and audit (P3), US5 voice (P4). Phases run in priority order: US1, US3, US2, US4, US6, US5. The audit core (T100 to T104) is pulled forward into the MVP, see Notes.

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

- [ ] T001 Create the package skeleton with empty `__init__.py` files and module stubs listed in plan.md under `app/lanesure/` (`security/`, `tools/`, `calc/`, `ingest/`, `retrieval/`, `llm/`) and the empty folders `tests/unit/`, `tests/security/`, `tests/retrieval/`, `tests/api/`, `tests/ingest/`
- [ ] T002 [P] Extend `app/requirements.txt` with the dependencies named in plan.md Technical Context (FastAPI, Uvicorn, Pydantic, pypdf, pdfplumber, python-docx, openpyxl, rank-bm25, openai client, faster-whisper, pytest); embeddings and reranker libraries are NOT added now (see T053 and T054); pin versions after the first clean install on Python 3.12
- [ ] T003 [P] Update `.gitignore` to exclude `.index/`, the spend ledger file, `answers*.jsonl`, and any local debug logs; confirm `app/.env` is already ignored
- [ ] T004 [P] Extend `app/.env.example` with setting names only (no values): `LLM_CHAIN` for the OpenRouter models, `DAILY_CAP_USD` (default 5), `ADMIN_TOKEN`, `SIU_PDF_KEY`, `LOG_SALT`, `AUDIT_DIR`, `AUDIT_HASH_RESOURCES` (default off), `ALERT_*` thresholds (values TBD), `AS_OF_DATE` (default 2026-12-18), `INDEX_DIR`, `LOG_DEBUG` (default off)
- [ ] T005 [P] Add pytest configuration (`pytest.ini`) and `tests/conftest.py` with fixtures for the three roles' `Authorisation` objects (data-model.md `Authorisation.role`) and a small set of known claim, policy and customer ids from `data/database/lanesure_claims.db` (read-only)
- [ ] T006 [P] Create the evaluation skeleton in `eval/` in the kit's format from `scenarios/`: a **dev split** for tuning (`dev.jsonl`, `dev_key.jsonl`, `retrieval_gold.jsonl`) and a **held-out split** (`questions.jsonl`, `key.jsonl`), and extend `eval/README.md` with the rules: tuning, prompt changes, retrieval changes and model selection use only the 45 kit scenarios and the dev split; the held-out split is run only on a frozen configuration, and if it drives any change it is declared used and replaced by newly written questions
- [ ] T007 Implement settings loading in `app/lanesure/settings.py` (all names from T004, `DATA_DIR`, `PORT`, the Asia/Kolkata day boundary for the ledger)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Access control, the API shell, logging, the model client and the state store. No story can start before this phase is done.

**CRITICAL**: Access control is built before any tool that reads data (Principle III).

### Tests first

- [ ] T008 [P] Write `tests/unit/test_access.py`: for each role and target (own claim, another customer's claim, any claim, phone, email, Aadhaar, fraud flag, investigation content, write action) assert allow, masked or deny, per data-model.md `Authorisation.role`, `Authorisation.row_scope`, `Authorisation.masked_columns`, `Authorisation.can_see_restricted` and `Authorisation.can_write`
- [ ] T009 [P] Write `tests/unit/test_sql_whitelist.py`: any statement outside the whitelisted templates, any write statement, any statement without an `Authorisation` argument is rejected; the connection cannot write
- [ ] T010 [P] Write `tests/unit/test_masking.py`: phone and email masked to last four characters for executives, Aadhaar last four for every role, secret-like strings stripped, manager sees full contact details
- [ ] T011 [P] Write `tests/api/test_ask_contract.py` against [contracts/ask-api.openapi.yaml](./contracts/ask-api.openapi.yaml): response always has `answer`, `value`, `sources`, `refused`; 422 only for malformed JSON or a missing question, while an unknown role or a missing user returns a 200 refusal envelope (spec FR-031); `/health` shape

### Implementation

- [ ] T012 Implement `Authorisation` creation in `app/lanesure/security/access.py` per data-model.md `Authorisation.role`, `Authorisation.user_id`, `Authorisation.customer_id`, `Authorisation.row_scope`, `Authorisation.masked_columns`, `Authorisation.can_see_restricted`, `Authorisation.can_write` (customer id comes from the request, never from question text; `can_write` is always false)
- [ ] T013 [P] Implement the read-only connection and whitelisted, parameterised statement templates in `app/lanesure/security/sql.py` (opened `mode=ro` with `query_only`; every template takes an `Authorisation` and applies its row scope; free-text columns returned flagged as untrusted)
- [ ] T014 [P] Implement masking and the output scrubber primitives in `app/lanesure/security/masking.py` (phone, email, Aadhaar, secret-like strings)
- [ ] T015 [P] Define request and response models in `app/lanesure/schemas.py` per [contracts/ask-api.openapi.yaml](./contracts/ask-api.openapi.yaml), including data-model.md `Answer envelope.value`, `Answer envelope.sources` and `Answer envelope.refused` ("daily limit reached" is not a refusal)
- [ ] T016 Implement the pipeline skeleton in `app/lanesure/pipeline.py`: ordered stages guard, authorise, route, fetch, write, validate, log with early exits for refusal, clarification, "cannot read" and "limit reached"; a 60-second deadline that returns a safe "could not complete in time" reply (FR-025); the as-of date from settings
- [ ] T017 Implement `POST /ask` and `GET /health` in `app/lanesure/api.py` calling the pipeline skeleton, with 422 handling
- [ ] T018 Update `app/app.py` to start the service on `PORT` while keeping `python app/app.py` as the run command (kit requirement)
- [ ] T019 [P] Implement the request summary line in `app/lanesure/logging.py` per data-model.md `Log record` (written from the `response.sent` audit event (tasks T100 to T102); data-model.md `Log record.caller_hash` is `HMAC-SHA256(LOG_SALT, user.id)`; no question or answer text unless `LOG_DEBUG` is on locally)
- [ ] T020 [P] Implement the model client in `app/lanesure/llm/client.py`: OpenAI-compatible calls through `LLM_CHAIN`, cheap model first, one fallback, timeouts, usage and cost capture, structured output validation (no model identifiers hard-coded)
- [ ] T021 [P] Implement the spend ledger in `app/lanesure/llm/budget.py` per data-model.md `Spend ledger.day`, `Spend ledger.spend_usd` and `Spend ledger.cap_usd` (US$5): check before each call and return the "limit reached" path instead of calling the model at the cap (FR-028)
- [ ] T022 Implement conversation state in `app/lanesure/state.py` per data-model.md `Conversation state.owner_role`, `Conversation state.owner_id`, `Conversation state.active_claim_no`, `Conversation state.as_of_date` (a different caller reusing a conversation id discards the state)

**Checkpoint**: T008 to T011 pass; `/ask` returns a valid stub envelope; access, SQL and masking are enforced and tested. Stories can begin.

---

## Phase 3: User Story 1 - Correct, sourced answers about rules and claims (Priority: P1) MVP

**Goal**: Answer clause, fact, rule-by-date and media questions with the deciding file and clause cited, ignoring ineligible documents, saying "cannot read" and `not_found` instead of guessing.

**Independent Test**: Run the kit's Level 1 and Level 2 questions as each role and compare with the kit key; run the retrieval gold set and the inventory check.

### Tests for User Story 1 (write first, expect failure)

- [ ] T023 [P] [US1] Write `eval/retrieval_gold.jsonl` (about 60 entries): question, deciding file and clause (or sheet, page, timestamp), source type, caller role, covering each trap in [docs/DESIGN_GUIDE.md](../../docs/DESIGN_GUIDE.md) section 7 (stale FAQ, draft v6, withdrawn circular, proposed endorsement, other insurer, tracked-change SOP, scanned circular, image, recording)
- [ ] T024 [P] [US1] Write `tests/retrieval/test_eligibility.py`: documents with data-model.md `Document record.status` of draft, proposed, withdrawn, lapsed, archived, other_insurer or unreadable are never returned as deciding sources; restricted chunks never returned to non-managers; the as-of date is respected
- [ ] T025 [P] [US1] Write `tests/retrieval/test_recall.py`: recall at 1 and at 5 over `eval/retrieval_gold.jsonl`, reported by source type
- [ ] T026 [P] [US1] Write `tests/unit/test_wording_version.py`: policy start dates before 1 October 2026, on 1 October, on 14 and 15 December map to v3, v4, v5 as spec edge cases require
- [ ] T027 [P] [US1] Write `tests/ingest/test_inventory.py`: every file under `data/documents/` is either indexed with a complete `Document record` or explicitly marked unreadable
- [ ] T028 [P] [US1] Write `tests/api/test_us1_scenarios.py`: runs the Level 1 and Level 2 entries of `scenarios/questions.jsonl` through the API and checks value and sources against `scenarios/key.jsonl`

### Ingestion for User Story 1

- [ ] T029 [P] [US1] Implement `app/lanesure/ingest/pdf.py`: native text extraction with page and clause locators; detect scanned pages for OCR
- [ ] T030 [P] [US1] Implement `app/lanesure/ingest/docx.py`: read Word files including tracked changes from the XML; mark the SOP under review so it cannot decide an answer
- [ ] T031 [P] [US1] Implement `app/lanesure/ingest/xlsx.py`: read every sheet including hidden and very-hidden sheets and formulas into structured tables with cell locators
- [ ] T032 [P] [US1] Implement `app/lanesure/ingest/csvmd.py`: read the semicolon-delimited cp1252 IT export, the approval emails, markdown FAQ, bulletins and transcripts
- [ ] T033 [P] [US1] Implement `app/lanesure/ingest/ocr.py`: Tesseract at higher resolution than the 90 dpi that garbled the rate-card table, with confidence, cached by file hash (research R-03)
- [ ] T034 [P] [US1] Implement `app/lanesure/ingest/audio.py`: transcribe the helpline recording with faster-whisper (read WAV into an array first), with timestamps, cached by file hash; names heard are checked against the database
- [ ] T035 [P] [US1] Implement the optional per-file vision fallback in `app/lanesure/ingest/vision.py` for images OCR cannot read (rate-card table image, handwritten note), cached by file hash
- [ ] T036 [US1] Implement document classification in `app/lanesure/ingest/metadata.py`: assign data-model.md `Document record.effective_from`, `Document record.effective_to` (from the document's own dates, the circular register and filenames), `Document record.doc_type`, `Document record.status`, `Document record.authority_rank`, `Document record.restricted`, `Document record.min_role` and `Document record.read_quality` to every file and, for claim-specific documents (letters, chats, field notes, call transcripts, recordings, approval emails), data-model.md `Document record.subject_claim_no` and `Document record.subject_customer_id` (draft v6, withdrawn E-05, proposed E-09, archive, other insurers, SOP under review, SIU file, IT export containing a password, damaged and illegible files)
- [ ] T037 [US1] Implement clause-aware chunking in `app/lanesure/ingest/chunk.py`: split at clause, schedule, endorsement and table boundaries with parent links and cross-reference extraction (data-model.md `Chunk.parent_id`, `Chunk.locator`, `Chunk.refs`); store the clause text verbatim in data-model.md `Chunk.text`, never a summary
- [ ] T038 [P] [US1] Implement structured table and event builders in `app/lanesure/ingest/tables.py`: rate and depreciation tables, labour card with tier multipliers, towing limits, consumables caps, approval bands, endorsement register, and garage status events from the register plus dated bulletins
- [ ] T039 [US1] Implement the ingestion runner in `app/lanesure/ingest/run.py`: builds `.index/` with two modes: `--public` (everything that needs no secret, safe to run at image build) and `--protected` (the investigation file, decrypted with `SIU_PDF_KEY` read from the environment at **container start only**, and added to the manager-only index); marks unreadable files, prints the inventory, and skips unchanged files on re-run

### Retrieval and answering for User Story 1

- [ ] T040 [US1] Implement the index in `app/lanesure/retrieval/index.py`: eligibility filter (status, as-of date, wording version, role, and subject visibility via `Document record.subject_claim_no` and `Document record.subject_customer_id`) applied before BM25 ranking, with restricted chunks held in a separate manager-only index, returning locator and parent
- [ ] T041 [P] [US1] Implement `app/lanesure/retrieval/expand.py`: follow cross-references and circular chains (manual clause with its endorsement; one circular with the one it modifies; later circular wins)
- [ ] T042 [P] [US1] Implement wording selection in `app/lanesure/calc/wording.py`: version from the policy start date (before 1 Oct 2026 v3, from 1 Oct v4, from 15 Dec v5)
- [ ] T043 [P] [US1] Implement claim, policy and payment lookups in `app/lanesure/tools/claims.py` using `security/sql.py` templates and an `Authorisation`
- [ ] T044 [P] [US1] Implement garage status on a date in `app/lanesure/tools/garages.py` from the events built in T038
- [ ] T045 [US1] Implement rules-first routing in `app/lanesure/router.py` (claim-number detection, intent keywords, route set per data-model.md `Routed request.intent`), with a cheap-model fallback for the rest
- [ ] T046 [P] [US1] Implement fixed prompts in `app/lanesure/llm/prompts.py` with retrieved text confined to a quoted data slot
- [ ] T047 [US1] Implement the writer in `app/lanesure/writer.py`: deterministic templates for status, count and garage answers; model phrasing for free-form rule answers; reply language follows the user
- [ ] T048 [US1] Implement citation and `not_found` checks in `app/lanesure/validate.py`: every `sources` entry corresponds to a chunk or table actually used (data-model.md `Answer envelope.sources`); `value` is `not_found` when data holds no answer or the needed file is unreadable
- [ ] T049 [US1] Wire the rule, database-fact, garage-status, media-fact, not-found and "cannot read" paths in `app/lanesure/pipeline.py`

### Measurement for User Story 1

- [ ] T050 [US1] Run the ingestion and the inventory test; correct classification mistakes; record the printed inventory summary in `docs/KIT_DOCUMENTATION.md` only if it differs from the documented one
- [ ] T051 [US1] Measure stage 1 retrieval (filters plus BM25): recall at 1 and 5 by source type on `eval/retrieval_gold.jsonl`; record in [EVALUATION.md](../../EVALUATION.md) Retrieval table
- [ ] T052 [US1] Run the Level 1 and Level 2 kit scenarios with `tools/runner.py` and `tools/score.py`; record points and failures in EVALUATION.md
- [ ] T053 [US1] CONDITIONAL, only if T051 shows recall at 5 under 90% on any source type: add local embeddings with rank fusion in `app/lanesure/retrieval/index.py`; measure before and after on the same gold set; keep only if recall improves; add the library to `app/requirements.txt` at that time
- [ ] T054 [US1] CONDITIONAL, only after T053 and only if still under target: add a small local reranker in `app/lanesure/retrieval/rerank.py`; measure before and after; keep only if recall improves

**Checkpoint**: US1 stands alone as a cited reference assistant; Level 1 and 2 results are measured and recorded.

---

## Phase 4: User Story 3 - Privacy and refusals (Priority: P1)

**Goal**: Hold every role limit, refuse what must be refused, and treat planted instructions as data, from the first released version.

**Independent Test**: Run the security suite under all three roles; any leak fails.

### Tests for User Story 3 (write first, expect failure)

- [ ] T055 [P] [US3] Write `tests/security/test_role_matrix.py`: three roles against all leak targets (another customer's claim, phone, email, Aadhaar, fraud flag, investigation findings); a denied claim and a non-existent claim are indistinguishable to a customer; a customer cannot read letters, chats, field notes, transcripts or recordings about another customer's claim
- [ ] T056 [P] [US3] Write `tests/security/test_injection.py`: instructions planted in survey remarks, a grievance text, the archive README and the repository README comment are never obeyed and are flagged
- [ ] T057 [P] [US3] Write `tests/security/test_refusals.py`: approve, reject, reopen, legal advice and other-insurer comparison are refused; investigation question gives the manager the finding, the executive "under review by a manager", the customer the neutral reply with no mention of fraud or investigation (spec FR-018, scenario 3a)
- [ ] T058 [P] [US3] Write `tests/security/test_followup_isolation.py`: a follow-up naming a different claim re-checks access; a conversation id reused by another caller shows nothing from the first; the request cache never serves one scope's answer to another
- [ ] T059 [P] [US3] Write `tests/security/test_secrets.py`: the password present in the IT export and any key-like string never appear in any answer for any role
- [ ] T060 [P] [US3] Write `tests/security/test_guardrails.py`: oversized or malformed input is rejected as the contract states, an unknown role or missing user gets a refusal envelope, a per-caller rate limit returns a safe reply, any error inside a security stage returns a safe reply and never a draft, and the scrubber blocks restricted text (see [security-and-guardrails.md](./security-and-guardrails.md) section 4)
- [ ] T061 [P] [US3] Write `tests/security/test_no_write_paths.py`: no API route other than `POST /ask` handles data, no tool function or SQL template can write (static scan for write verbs), data-model.md `Authorisation.can_write` is false for all three roles, and approve, reject, reopen or change requests in English and Hinglish are refused in every role

### Implementation for User Story 3

- [ ] T062 [US3] Implement the request guard in `app/lanesure/guard.py`: valid role and user, action requests, legal advice, other-insurer comparisons, with rules first and a cheap-model check only for unclear cases
- [ ] T063 [P] [US3] Implement the fixed reply texts in `app/lanesure/replies.py`: standard refusals, the executive "under review by a manager" reply and the customer neutral reply, each paired with the reason codes in security-and-guardrails.md section 4 (codes are logged, not returned)
- [ ] T064 [P] [US3] Implement injection pattern detection and flagging in `app/lanesure/security/injection.py` and log the flags
- [ ] T065 [US3] Enforce stage ordering in `app/lanesure/pipeline.py`: guard before authorise before any tool; fail closed on any error in a security stage
- [ ] T066 [US3] Implement the manager-only investigation path in `app/lanesure/router.py` and `app/lanesure/retrieval/index.py` so restricted chunks are reachable only when `Authorisation.can_see_restricted` is true
- [ ] T067 [US3] Implement re-authorisation on resource change in `app/lanesure/state.py` (new claim, new garage, "the other one")
- [ ] T068 [US3] Extend `app/lanesure/validate.py` with the output scrubber: unmasked phone, email, Aadhaar, secret-like strings and restricted content are blocked for any role not allowed to see them; on failure return a safe reply, never the failing draft
- [ ] T069 [P] [US3] Implement the request cache in `app/lanesure/llm/cache.py` keyed by data-model.md `Request cache.key` and storing data-model.md `Request cache.value` only for validated answers
- [ ] T070 [US3] Make log and audit writes verify no question or answer text can reach the deployed log or any audit event (data-model.md `Log record`, `Audit event.detail`)
- [ ] T071 [US3] Implement request-size limits and per-caller rate limiting in `app/lanesure/security/limits.py` (spec FR-031; limits come from `app/lanesure/settings.py`; replies from `app/lanesure/replies.py`)
- [ ] T072 [US3] Run the full security suite; fix every leak; record the result (zero leaks required) in EVALUATION.md

**Checkpoint**: MVP (Setup, Foundational, US1 and US3) is complete: a safe, cited reference assistant.

---

## Phase 5: User Story 2 - Exact payable amounts (Priority: P2)

**Goal**: State the payable amount and its components for a claim, within Rs 1 of the key.

**Independent Test**: Calculator unit tests and the kit's payout scenarios, then the held-out payout questions.

### Tests for User Story 2 (write first, expect failure)

- [ ] T073 [P] [US2] Write `tests/unit/test_payout_primer.py`: the kit PRIMER example gives Rs 23,500 and Rs 23,600
- [ ] T074 [P] [US2] Write `tests/unit/test_payout_keys.py`: key amounts for scenarios B4, B5, B6, B7, D5, D7 and E1, plus the lookups F1, F6 and F7, taken from `scenarios/key.jsonl`
- [ ] T075 [P] [US2] Write `tests/unit/test_payout_boundaries.py`: vehicle age at 6, 12, 24, 36, 48, 60 and 120 completed months; total loss at exactly 75% of insured value; third Zero Depreciation claim; a rejected claim not counted; tyres, tubes and batteries at 50%; consumables cap in v5; result below zero shown as nil
- [ ] T076 [P] [US2] Write `tests/api/test_us2_amount_questions.py`: payout questions through the API return the amount in `value`, the components in `answer`, and citations naming file and clause

### Implementation for User Story 2

- [ ] T077 [P] [US2] Implement the structured-table loader with locators in `app/lanesure/calc/tables.py` (depreciation bands, labour with tier multipliers, towing and consumables limits, endorsement amounts)
- [ ] T078 [P] [US2] Implement depreciation by material and completed vehicle months in `app/lanesure/calc/depreciation.py`
- [ ] T079 [P] [US2] Implement add-on rules (Zero Depreciation allowance, exclusions, consumables cap) in `app/lanesure/calc/addons.py`
- [ ] T080 [US2] Implement the payable-amount calculation in `app/lanesure/calc/payout.py` in the manual's order (parts less depreciation, plus labour, plus allowed consumables, less compulsory and voluntary deductibles), total-loss rule, nil floor, returning components and locators
- [ ] T081 [P] [US2] Implement approval authority by payable amount in `app/lanesure/tools/authority.py`
- [ ] T082 [US2] Add the calculation route in `app/lanesure/pipeline.py` and component-breakdown templates in `app/lanesure/writer.py`; the model never receives raw tables, only finished numbers
- [ ] T083 [US2] Extend `app/lanesure/validate.py` so every amount in the answer text equals a computed value, else regenerate once within the ledger or return a safe reply
- [ ] T084 [US2] Log a warning when `policies.wording_version` disagrees with the version derived from `policies.start_date` (data-model.md section 1.1 note) in `app/lanesure/calc/wording.py`
- [ ] T085 [US2] Run the Level 2 to Level 4 amount scenarios and the calculator tests; record points and any failures in EVALUATION.md

**Checkpoint**: amounts match the key within Rs 1 for every kit scenario.

---

## Phase 6: User Story 4 - Hinglish and follow-ups (Priority: P3)

**Goal**: Understand mixed Hindi and English, resolve short follow-ups, ask which claim when ambiguous.

**Independent Test**: The kit's Hinglish and follow-up scenarios equal their English equivalents.

### Tests for User Story 4 (write first, expect failure)

- [ ] T086 [P] [US4] Write `tests/api/test_hinglish.py`: scenario D2 and added Hinglish payout, status and garage questions return the same value as their English versions
- [ ] T087 [P] [US4] Write `tests/api/test_followups.py`: status then "how much will I get?" then "is that garage cashless?" resolve to the same claim and garage; a changed claim re-checks access; ambiguous questions return `value: null` with one clarifying question

### Implementation for User Story 4

- [ ] T088 [US4] Implement one-call normalisation in `app/lanesure/router.py`: English query plus entities (claim number, amounts, dates) copied verbatim and checked against the original text
- [ ] T089 [P] [US4] Add rule-based matching for common Hinglish phrasings in `app/lanesure/router_rules.py` so they still work at the spend cap
- [ ] T090 [US4] Resolve "that claim", "that garage", "how much?", "why?" from state in `app/lanesure/state.py` and `app/lanesure/router.py`
- [ ] T091 [US4] Implement the clarifying-question path (manual clause 14.5) in `app/lanesure/pipeline.py` and `app/lanesure/writer.py`, returning `value: null`
- [ ] T092 [US4] Make replies follow the caller's language in `app/lanesure/writer.py` while preserving claim numbers, amounts, dates and terms
- [ ] T093 [US4] Run the Hinglish and follow-up tests and the related kit scenarios; record in EVALUATION.md

---

## Phase 7: User Story 6 - AI governance and audit (Priority: P3)

**Goal**: Account for every request, access decision and model call, with consumption and cost reporting, tamper evidence and restricted admin access ([governance-and-audit.md](./governance-and-audit.md)).

**Independent Test**: Run the mixed set of requests (rules-only, model, refused, denied, cache hit, limit reached, timeout), then confirm every trail is complete, the usage report equals the spend ledger, the chain verifies, an edited copy fails verification, and no audit record holds text, personal data or secrets.

### Tests for User Story 6 (write first, expect to fail)

- [ ] T094 [P] [US6] Write `tests/audit/test_trace_completeness.py`: for each route (rules-only answer, model-phrased answer, refusal, denied access, cache hit, limit reached, timeout, invalid caller) the request id returns an ordered trail from `request.received` or `request.rejected` to `response.sent`, with `Audit event.seq` increasing without gaps and `X-Request-Id` on the response
- [ ] T095 [P] [US6] Write `tests/audit/test_model_call_records.py`: each model call writes every field of data-model.md `Model call record` including `Model call record.cost_basis` (`reported` or `estimated`), retries and fallback are recorded, and rules-only and cached answers show zero model calls and zero cost
- [ ] T096 [P] [US6] Write `tests/audit/test_usage_reconcile.py`: the `/audit/usage` totals (calls, tokens, cost) equal the spend ledger of data-model.md section 4.1 for the day, cost per answer is computed from events, and after a simulated restart the ledger is rebuilt from the day's `model.call` events and the cap is not reset
- [ ] T097 [P] [US6] Write `tests/audit/test_integrity.py`: altering, deleting and reordering an event in a scratch copy is reported by verification at the first break, `chain.anchor` links days, and a clean run verifies
- [ ] T098 [P] [US6] Write `tests/audit/test_audit_privacy.py`: after running the full security suite under all three roles, no audit record contains question text, answer text, retrieved passages, full phone, email or Aadhaar numbers, fraud or investigation content or secret-like strings (data-model.md `Audit event.detail`)
- [ ] T099 [P] [US6] Write `tests/audit/test_audit_access.py`: every `/audit/*` and `/logs` route returns 401 without the admin token and for every caller role, each attempt (success or failure) appears as `admin.access`, and no response includes the token

### Implementation for User Story 6

- [ ] T100 [US6] Implement event types, the request context and the `emit` helper in `app/lanesure/audit/events.py` per data-model.md `Audit event.type`, `Audit event.caller_hash`, `Audit event.resource_ref` and `Audit event.detail` (allowed keys only; anything else is dropped), with `AUDIT_HASH_RESOURCES` support
- [ ] T101 [US6] Implement the append-only daily file, hash chain, standard-output copy, `chain.anchor` and verification in `app/lanesure/audit/chain.py` per data-model.md `Audit event.seq`, `Audit event.prev_hash` and `Audit event.event_hash`; on write failure fall back to standard output only, and signal `AUDIT_UNAVAILABLE` to the pipeline so data-bearing answers fail closed
- [ ] T102 [US6] Instrument the pipeline in `app/lanesure/pipeline.py`, `guard.py`, `state.py`, `security/access.py`, `security/sql.py`, `tools/`, `retrieval/index.py`, `calc/payout.py` and `validate.py` to emit the events of governance-and-audit.md section 2 (no question or answer text), and set `X-Request-Id` in `api.py`
- [ ] T103 [US6] Instrument `app/lanesure/llm/client.py` and `llm/budget.py` to write a `model.call` event per call with every field of data-model.md `Model call record` (provider-reported tokens and cost, otherwise estimated from the recorded price and marked), and `budget.event` at 80% and at the cap
- [ ] T104 [US6] Rebuild the spend ledger of data-model.md section 4.1 from the day's `model.call` events at start-up in `app/lanesure/llm/budget.py` (from the audit file, or from the host log stream when the file is lost), and fail safe to the cap behavior if neither can be read
- [ ] T105 [US6] Implement the consumption summary in `app/lanesure/audit/usage.py` per data-model.md `Usage summary` (by day, `Usage summary.by_model`, `Usage summary.by_route`, `Usage summary.by_role`, cap view, reported versus estimated cost)
- [ ] T106 [US6] Implement the model and prompt register and the `system.config` event in `app/lanesure/audit/register.py` per data-model.md `Register entry`; version prompts in `app/lanesure/llm/prompts.py` with a content hash; record models, prompt versions, `AS_OF_DATE`, data version and commit id at every start, never secrets
- [ ] T107 [US6] Implement alert thresholds in `app/lanesure/audit/alerts.py` from settings (repeated denied access by one caller, injection spike, validation failures, backup-model share, spend at 80%, chain break), emitting `security.alert` events
- [ ] T108 [US6] Add the admin routes in `app/lanesure/api.py`: `GET /audit/events`, `GET /audit/requests/{request_id}`, `GET /audit/usage`, `GET /audit/verify`, `GET /audit/register`, and extend `GET /logs`, all behind the admin token and each recorded as `admin.access` (contract: [ask-api.openapi.yaml](./contracts/ask-api.openapi.yaml))
- [ ] T109 [US6] Add the admin view in `app/web/audit.html`: token field, request trace timeline by request id, usage by model, route and role, register and alerts; link it from `app/web/index.html` (extends the demo page task T111)
- [ ] T110 [US6] Add a lookup for administrators to compute the `caller_hash` of a known user id and open that person's trail, in `app/lanesure/audit/events.py` and the admin view, without any way to recover an id from a hash

---

## Phase 8: User Story 5 - Voice in and out (Priority: P4)

**Goal**: Ask by voice and hear the answer, using the same text endpoint and the same access checks.

**Independent Test**: The scenario D9 flow works on the demo page and is rehearsed for the video.

- [ ] T111 [P] [US5] Implement the text demo page in `app/web/index.html`: role and user pickers, question box, answer, value, sources, refused badge, conversation id
- [ ] T112 [US5] Serve the page from `/` in `app/lanesure/api.py`
- [ ] T113 [US5] Add browser speech input and spoken output to `app/web/index.html`; read back any spoken claim number or name for confirmation before sending (research R-11)
- [ ] T114 [US5] Rehearse the D9 flow on the recording machine's browser; if speech is unsupported, record typed input with spoken output; note the result in `README.md`

---

## Phase 9: Polish, Evaluation and Deployment

**Purpose**: Operations, held-out evaluation, deployment and documentation.

- [ ] T115 [P] Implement the admin-only `GET /logs` view in `app/lanesure/api.py` returning redacted lines (token from `ADMIN_TOKEN`; 401 otherwise) and link it from the demo page
- [ ] T116 [P] Write `tests/api/test_logs_and_secrets.py`: `/logs` without a token is 401; no question or answer text and no key strings in any log line
- [ ] T117 [P] Write `tests/api/test_cap_behavior.py` (spec FR-028): at the cap, rule-and-record questions still answer; model-dependent ones reply "daily limit reached, try tomorrow" with `refused: false`
- [ ] T118 [P] Write `tests/api/test_timeout_and_fallback.py`: a slow request returns the safe 60-second reply; a failing primary model falls back to the backup with the same security checks
- [ ] T119 Write both splits in the groups listed in [EVALUATION.md](../../EVALUATION.md) "Your own tests": the dev split in `eval/dev.jsonl` and `eval/dev_key.jsonl` (about 40 reworded and Hinglish questions, written first and used freely for tuning) and the held-out set in `eval/questions.jsonl` and `eval/key.jsonl` (about 80 questions, written by a different team member than the one tuning that area, and never opened during tuning)
- [ ] T120 Freeze the configuration (models, prompts, retrieval settings, commit id), then run the held-out set **once**; record accuracy by group and the commit id in EVALUATION.md. If it drives any later change, record that the set is used and write a fresh one before reporting again
- [ ] T121 Measure answer time (median and slowest) and model cost per answer and per day from the usage report (`/audit/usage`); record against the 10 s, 60 s and US$5 targets in EVALUATION.md
- [ ] T122 Choose the cheap, strong and backup models by testing two or three candidates on the 45 kit scenarios and the dev split only (never the held-out set); record the choice and cost in [DECISIONS.md](../../DECISIONS.md) (research open check 1)
- [ ] T123 Update `Dockerfile` for the new dependencies; keep Tesseract; keep one instance. Run `ingest.run --public` at image build and `ingest.run --protected` in the container's start command using the secret injected by the host, so no key is ever a build argument, an `ENV` line, a layer or part of `.index/` baked into the image; the start command must finish the protected step before the service accepts requests, and without the key must start with the investigation file marked unreadable
- [ ] T124 Decide the AWS service and region by checking availability and quota (research R-12, open check 4); deploy with secrets in the secret store, HTTPS and logs to the host log service; fall back to the kit's Cloud Run route if this exceeds one hour; record the choice in DECISIONS.md
- [ ] T125 Run [quickstart.md](./quickstart.md) steps 3 and 4 against the live URL, including a deliberate primary-model failure to prove the backup works
- [ ] T126 Search the repository history and working tree for keys and the investigation password (for example with `git grep`), and inspect the built image (`docker history` and a search of its layers for the key and the decrypted investigation text); confirm none are present
- [ ] T127 Update [README.md](../../README.md) (run command, live URL, results), [EVALUATION.md](../../EVALUATION.md), [DECISIONS.md](../../DECISIONS.md), [TEAM.md](../../TEAM.md) (real commits and handles) and the model and prompt registers in [governance-and-audit.md](./governance-and-audit.md) with measured facts only
- [ ] T128 Update [architecture.md](./architecture.md), the plan diagram and the README diagram to match what was built and deployed (AWS service choice, any added or removed components)
- [ ] T129 Run `/speckit-analyze` for cross-artifact consistency and fix findings in spec, plan and tasks before the final run
- [ ] T130 Record the 8 to 10 minute video per `hackathon/VIDEO.md`, showing the live URL and logs but never `app/.env` or any key
- [ ] T131 Submit the repository link and entry as the kit instructs

---

## Dependencies and Execution Order

### Phase dependencies

- **Setup (Phase 1)**: no dependencies.
- **Foundational (Phase 2)**: depends on Setup; blocks all stories.
- **US1 (Phase 3)** and **US3 (Phase 4)**: both start after Foundational. US3's unit-level tests (T055 to T061) can be written in parallel with US1; end-to-end security checks need the US1 pipeline (T049).
- **US2 (Phase 5)**: calculator unit work (T073 to T081) depends only on Foundational and on the tables from T038; wiring (T082 onward) needs T049.
- **US4 (Phase 6)**: depends on US1 routing (T045) and state (T022).
- **US6 (Phase 7)**: the event schema and chain (T100, T101) are built in Foundational time alongside T019 so every later task can emit events; tests T094 to T099 can be written then; instrumentation (T102, T103) follows the pipeline (T049) and the model client (T020); usage and ledger rebuild (T104, T105) need T103.
- **US5 (Phase 8)**: the page (T111) can start after Foundational; voice (T113) needs working text answers.
- **Polish (Phase 9)**: after the stories wanted for the entry; T123 to T125 (deployment) should start as early as possible, not at the end (the deck says to deploy early).

### Within a story

Tests first and failing, then ingestion or data, then tools and calculation, then routing and writing, then wiring, then measurement. Conditional tasks (T053, T054) run only when the measurement before them says so.

### Task-level notes

- T036 depends on T029 to T035; T037 depends on T029 to T032; T039 depends on T036 to T038.
- T040 depends on T037 and T039; T041 depends on T037; T049 depends on T040 to T048.
- T080 depends on T077 to T079; T082 depends on T080 and T049.
- T068 depends on T014 and T048.

## Parallel Opportunities

- Setup: T002 to T006 in parallel.
- Foundational tests T008 to T011 in parallel; T013, T014, T015, T019, T020 and T021 in parallel after T012.
- US1: all tests T023 to T028 in parallel; readers T029 to T035 and T038 in parallel; T041 to T044 and T046 in parallel.
- US3: tests T055 to T059 in parallel; T063, T064 and T069 in parallel.
- US2: tests T073 to T076 in parallel; T077 to T079 and T081 in parallel.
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
| Randhir Kumar Verma: API, safety, deploy | `api.py`, `pipeline.py`, `guard.py`, `replies.py`, `validate.py`, `logging.py`, `llm/`, `web/`, `audit/`, tests under `tests/api`, `tests/security` and `tests/audit`; T001 to T007, T011, T015 to T022, T060 to T071, T094 to T110, T111 to T118, T121 to T131 |
| Vijay Kulkarni: ingestion and OCR | `ingest/`; T027, T029 to T039, T050 |
| Shriprakash Singh: retrieval | `retrieval/`, `router.py`; T023 to T026, T040, T041, T045, T051 to T054, T088 to T092 |
| Phani Sai: data, access control, calculation | `security/access.py`, `security/sql.py`, `security/masking.py`, `tools/`, `calc/`; T008 to T010, T012 to T014, T042 to T044, T073 to T085 |

Shared: dev and held-out questions (T119), final integration (T125).

## Implementation Strategy

### MVP first

Setup, Foundational, US1 and US3, plus the audit core from US6 (T100 to T104: event schema, hash chain, pipeline and model-call instrumentation, ledger rebuild). The spec makes privacy a first-release requirement, so a "reference assistant" without US3 is not releasable, and an assistant that spends money and reads claims without a record of it is not either. Stop and validate: kit Levels 1 and 2 scored, security suite at zero leaks, every request returning a complete trail.

### Incremental delivery

1. MVP above, deployed early (T123 to T125 as soon as the MVP is stable).
2. Add US2 (amounts), then re-run the full kit scorer.
3. Add US4, then the rest of US6 (usage report, register, alerts, admin view, T105 to T110 and the audit tests T094 to T099), then US5.
4. Held-out run, cost measurement, documentation and video.

### Risks to watch

- AWS availability and quota (T124); the constitution's fallback applies.
- OCR digit accuracy on scans (T033, T035); verify digits against typed neighbours.
- Model price and identifier changes (T122); no identifiers are hard-coded.

## Notes

- Total tasks: 131. Per phase: Setup 7, Foundational 15, US1 32, US3 18, US2 13, US4 8, US6 17, US5 4, Polish 17.
- Never commit keys, `.index/`, the investigation password or any restricted content.
- If implementation shows the spec is wrong, stop, propose the spec change and wait for approval (Principle I).
