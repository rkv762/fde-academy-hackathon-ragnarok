# Implementation Plan: LaneSure Claims Desk Assistant

**Branch**: `spec-kit-setup` (spec directory `001-lanesure-claims-assistant`) | **Date**: 2026-12-18 | **Spec**: [spec.md](./spec.md)

**Status**: Draft for owner review. Per the constitution (Principle I) no application code, tests or infrastructure is written until the owner has reviewed spec, plan and tasks and says "go ahead".

## Summary

Build the single question-answering endpoint described in the spec as a **deterministic pipeline with a thin language-model layer**:

1. **Guard** the request (role, injection, actions, legal advice, other insurers) in code.
2. **Route** the question to one of a few paths: database facts, payout calculation, document rules, garage status, media facts, clarify, refuse.
3. **Authorise at record level** before anything is fetched (customer: own records; executive: masked contact; manager: all).
4. **Fetch** with code: read-only parameterised SQL, a unit-tested calculator fed by structured rate tables and the wording version chosen from the policy start date, and a clause index built at ingestion (clause-level chunks, metadata filters applied before ranking, optional rerank, cross-reference following).
5. **Write** the reply with a cheap model (or a template, when no model is needed) from verified facts only; amounts in the text must equal the computed value.
6. **Validate** (amount, citation exists in the retrieved set, masking, no leaked secrets) and **log** one redacted line per request.

Roles, security measures, architecture diagrams and guardrails are set out in their own sections below and in [architecture.md](./architecture.md) and [security-and-guardrails.md](./security-and-guardrails.md).

Voice (scenario D9) is handled **in the browser** (speech in and out on the demo page) over the same text endpoint, so it adds no server speech cost and cannot bypass any access check. Everything the spec requires of OCR and audio is done **once, at ingestion**, with results cached by file hash.

Retrieval is built **in measured stages** (Principle VI): BM25 plus metadata filters first, then embeddings, then a reranker; each stage is kept only if recall on the gold set improves. **Status (19 Dec 2026):** only stage 1 is built. Recall at 5 on the gold set is 84%, under the 90% target (SOP 60%, bulletins 50%), so the embeddings stage (T053) is warranted but not done; the kit scenarios pass because structured handlers, not retrieval, answer them.

## Technical Context

**Language/Version**: Python 3.12 (matches the kit's container image; the laptop has 3.13, tests must also pass on 3.12)

**Primary Dependencies**:
- API and page: FastAPI, Uvicorn, Pydantic.
- Reading files: `pypdf` (and `pdfplumber` for tables), `python-docx` (tracked changes read from the XML), `openpyxl` (hidden sheets, formulas), Tesseract (already in the kit image), `faster-whisper` for the recording, a vision-capable model only as a fallback for images OCR cannot read.
- Retrieval: `rank-bm25`; a small local embedding model and a small local reranker run through an ONNX runtime library (no GPU, no heavy framework) **only if** the staged evaluation shows they help (not built yet; see T053 and T054).
- Models: OpenAI-compatible client against OpenRouter (paid key), configured through `LLM_CHAIN`; no model IDs are hard-coded.
- Authentication: one maintained signed-token library (asymmetric algorithms, pinned algorithm list); its choice is recorded in research.md before use. The service holds public verification keys only.

**Storage**: Claims database opened read-only (SQLite, `mode=ro` and `query_only`). Ingestion artifacts (chunks, metadata, BM25 and embedding indexes, structured tables, OCR and speech cache) in an `.index/` folder that is **not committed** (it holds restricted text). A separate small writable file for the daily spend ledger and request cache, never the claims database.

**Testing**: `pytest` for calculator, security, retrieval and API tests; the kit's `tools/runner.py` and `tools/score.py` for scenarios; held-out questions in `eval/`.

**Target Platform**: Linux container (the kit `Dockerfile`) on AWS, one instance, plus a local run command for the judges. Cloud Run is the constitution's fallback.

**Project Type**: web-service (one JSON endpoint, a static demo page, an admin log view)

**Performance Goals**: median answer under 10 s, hard maximum 60 s per question (spec SC-006, FR-025). At most two model calls per request; a deterministic path with no model call for status, amount, count and garage questions.

**Constraints**: US$5 per day model spend with the behavior at the cap fixed in the spec (FR-028); keys never in Git; no raw personal data in logs; read-only data access; scenario date 18 December 2026; startup must not re-run OCR or speech (index is built ahead of time).

**Scale/Scope**: 30 document groups (about 15 MB), 1,150 claims, 90 grievances, 45 kit scenarios, about 80 held-out questions, a handful of concurrent judges. No horizontal scaling.

## Constitution Check

*GATE: passes before Phase 0 research and re-checked after Phase 1 design.*

| Principle | Gate | Result | How this plan satisfies it |
|---|---|---|---|
| I. Spec before code (NON-NEGOTIABLE) | Spec, plan and tasks reviewed and approved before code | **Pass (pending owner approval)** | Plan stops after design artifacts; `/speckit-tasks` and owner review come next; no code written. |
| II. Amounts and counts in code | Calculator and tables, unit-tested, wording version from start date | **Pass** | `calc/` is pure functions fed by structured tables; tests cover the PRIMER example, key amounts and boundaries before wiring. The model only receives finished numbers. |
| III. Access control in the data layer, fail closed | Role filter before retrieval and SQL; masking; restricted index; scrubber; read-only DB | **Pass** | Authorisation object is built before any tool runs; SQL templates take it as a mandatory argument; restricted chunks are excluded by metadata filter for non-managers; final scrubber re-checks output. |
| IV. Authoritative, current sources, clause-level citations | Metadata status filter, clause chunks, cross-reference following, citation check, `not_found` | **Pass** | Ingestion assigns type, version, dates, status, authority, restricted, min role; the retriever filters before ranking; the validator rejects any source not in the retrieved set. |
| V. Retrieved text is untrusted | Instructions in data ignored; refusals as specified | **Pass** | Retrieved text is passed to the model as quoted data in a fixed slot; tools and permissions are chosen by code, never by retrieved text; injection patterns are logged. |
| VI. Measured, not assumed | Figures only from real runs; staged retrieval changes; held-out set not used for tuning | **Pass** | Staged retrieval with per-stage recall; tuning and model selection use only the 45 kit scenarios and a separate dev split (`eval/dev.jsonl`); the held-out set is run once on a frozen configuration and replaced if it ever drives a change; all unmeasured numbers stay TBD. |
| VII. Cheap, bounded, observable | Cheap-first chain, spend cap, cache, local OCR and speech, a full audit trail with per-call model cost | **Pass** | Budget guard, request cache, deterministic paths, local ingestion, hash-chained redacted audit trail with model-call and cost records, ledger derived from it (see research R-06, R-07, R-14). |
| VIII. Simplicity and scope discipline | Smallest thing that passes; no GraphRAG, fine-tuning, multi-agent | **Pass with tracked complexity** | One process, one endpoint, no vector database, no agent framework. Items that add weight are listed in Complexity Tracking and are conditional on measurement. |

**Post-design re-check (after Phase 1 and the audit and API-security additions)**: all eight still pass. The contracts add no write path and no new external service. The extra routes are read-only and administrator-only (`/audit/*`, `/logs`); `/health`, the demo page and `/docs` are public and show no data; there is no login route. Principle III is met by token verification before any body parsing (api-security.md), and Principle VII by the redacted, hash-chained audit trail (governance-and-audit.md). The added weight is listed in Complexity Tracking below.

## Roles and Permissions

Three roles, taken from the verified authorisation token (see API Security below), never from the request body. Full matrix, fixed reply texts and the six-layer reason why **no role can approve or change anything** are in [security-and-guardrails.md](./security-and-guardrails.md) section 1.

| Capability | Customer | Claims executive | Claims manager |
|---|---|---|---|
| Public rules, circulars, procedures | Yes | Yes | Yes |
| Claims and policies | Own only | All | All |
| Phone and email | Own, last four characters | Masked to last four | Full |
| Aadhaar | Last four digits | Last four digits | Last four digits |
| Fraud flag and investigation findings | No | No ("under review by a manager") | Yes |
| Restricted documents | No | No | Yes (secrets still scrubbed) |
| **Approve, reject, reopen, change anything** | **No** | **No** | **No** |
| **Write to the database** | **No** | **No** | **No** |

"No write" is enforced by six independent layers: read-only database connection, whitelisted `SELECT` templates, no write tool in the tool set, no write route in the API, a guard that refuses action intents in every role, and `can_write` fixed to false in the authorisation object.

## Security Measures

The full list of twelve isolation measures and the seventeen-item threat model (with the test that proves each) is in [security-and-guardrails.md](./security-and-guardrails.md) sections 2 and 3. Headlines:

- **One user cannot see another's data**: identity comes from the verified token, never from the request body or text; an object-level ownership check runs before any fetch; every SQL template requires the authorisation object and adds the owner predicate; claim-specific documents (letters, chats, notes, transcripts, recordings) carry a subject and are hidden from other customers; "not yours" and "not found" produce the same reply; executive contact data is masked at the data layer; conversation state is owner-bound and re-checked when the claim changes; the request cache is scoped; logs hold no text.
- **Prompt injection**: instructions found in documents, remarks or grievances are data in a quoted slot; permissions and tools are chosen by code; attempts are flagged and logged.
- **Secrets**: keys only in the host's secret store; the investigation file key and the password in the IT export never reach any answer; a scrubber runs for every role.
- **Cost and abuse**: input size limit, per-caller rate limit, internal deadline of 50 s inside the 60-second limit, US$5 daily ledger.
- **Residual risk, stated openly**: tokens are issued by an administrator-run tool standing in for LaneSure's sign-in service; the kit's scorer sends no token, which is an open item (api-security.md section 9).

## Architecture

Diagrams in [architecture.md](./architecture.md): system context, the enterprise claims intelligence component view, request and refusal sequences, the access-decision flow, ingestion, retrieval eligibility, model-gateway states and deployment. The component view in brief:

```mermaid
flowchart TB
    U(["Customer, executive, manager"]) --> E["Edge: token check, schema, size, rate limit, 50 s internal deadline"]
    E --> G["Input guardrails: injection screen, action, legal and other-insurer intents"]
    G --> Z["Authorisation object from the verified token + owner-bound conversation state"]
    Z --> R["Router: rules first, cheap model only if needed"]
    R --> T["Capabilities in code: read-only SQL, calculator, retriever, garage status"]
    T --> W["Writer: template or cheap model from verified facts"]
    W --> V["Output guardrails: citation, amount, scrubber"]
    V --> U
    T --- D[("Claims DB read-only, index, structured tables")]
    W --- M["Model gateway: ledger, cache, cheap, strong, backup"]
```

**Final architectural takeaway**: trustworthy enterprise AI = right identity + right contract + right evidence + right numbers + right calculation + right explanation + right refusal. Each ingredient is mapped to a module in [architecture.md](./architecture.md) section 11. The model is never the security boundary, the calculator or the source of truth about a customer.

## Guardrails

Layered and **fail closed** (a check that cannot run ends the request with a safe reply, never an unchecked draft). The table is in [security-and-guardrails.md](./security-and-guardrails.md) section 4:

| Layer | Guardrails |
|---|---|
| Edge | Token verification before the body is parsed, role from the token, schema and size limit, per-credential and per-source rate limits (sized so a full scoring run and several judges are never limited), internal deadline of 50 s inside the 60-second limit |
| Input | Injection screen, approve-or-change, legal-advice and other-insurer screens |
| Identity | Authorisation object built from the verified token before any tool; body identity must match the token; object-level ownership check |
| Retrieval | Eligibility filter before ranking (status, as-of date, wording version, role, subject visibility); authority order; cross-references |
| Tool | Read-only connection; whitelisted parameterised statements; untrusted free text quoted |
| Generation | Fixed prompts; at most two calls; structured output |
| Validation | Amounts equal computed values; every source was used; the quoted clause excerpt or table row is word for word in a chunk or table actually used and visible to the caller; scrubber for phone, email, Aadhaar, secrets, restricted content, with LaneSure's published contact details allowed |
| Operations | US$5 daily ledger with the clarified behavior at the cap, scoped cache, model fallback, redacted logs |

## API Security

Full design in [api-security.md](./api-security.md); claims in data-model 3.5; routes and 401/403/429 in the OpenAPI contract.

| Question | Answer |
|---|---|
| Who may call? | Only callers with a signed authorisation token. No token or a bad token gets the same generic 401 before the body is read, with no data read and no model call |
| Where does identity come from? | The verified token (id, role, type). A body `user` must match; a mismatch is 403 |
| Token kinds | `user` (own identity), `application` (acts only for an allow-listed set of roles or users, used by the demo page and scorer runner), `administrator` (audit and log routes only). None can stand in for another |
| How are tokens made? | Offline by `python -m lanesure.auth.issue`, signed with a private key held outside the repository and the service. The service holds public keys only. No login route exists |
| Revocation and rotation | A revocation file (token id, application, key id) reloaded without restart; keys rotate by key id |
| Transport | HTTPS only, no wildcard cross-origin access, protective headers, size and method limits, rate limits, failed-attempt throttling |
| Audit link | Every check writes a `credential.check` event with the token type, application name, hashed token id and the user acted for; never the token |
| Library | A maintained token library with the algorithm pinned; no custom cryptography |
| Open item | The kit's `tools/runner.py` sends no token; reconciliation options are in api-security.md section 9 |

## AI Governance and Audit

Full design in [governance-and-audit.md](./governance-and-audit.md); data in data-model sections 4.4 to 4.7; routes in the OpenAPI contract. Summary:

| Question | Answer |
|---|---|
| What is recorded? | An ordered audit trail per request under one request id: receipt, rejection, injection flags, every access decision with the claim or document touched, refusals, routing, read-only tool calls, retrievals, calculations, saved-answer lookups, every model call, spend-limit events, validation outcome, response, administrator access, configuration at start, ingestion runs and alerts |
| Who is recorded? | Callers as an HMAC of their id plus the claimed role; administrators as a token fingerprint. No raw question or answer text, no personal data, no secrets |
| Model calls and consumption | One record per call: model, purpose, prompt version, tokens in and out, cost (reported or estimated), latency, status, retry and fallback. A usage report by day, model, route and role, with cost per answer, rules-only and cache-hit share, fallback use and spend against the US$5 cap |
| Can it be trusted? | Each event is hash-chained to the previous one and written to a file and to the host log stream; `/audit/verify` finds the first break. Tamper-evident, not tamper-proof (stated openly) |
| Who may see it? | The administrator only, behind an administrator-type token; every view is itself recorded; callers get only an `X-Request-Id` header |
| Cost control link | The spend ledger is derived from the `model.call` events and rebuilt after a restart, so the cap is not reset |
| Governance | AI system inventory, model and prompt register with hashes, change control, risk register (scores TBD), alert thresholds (TBD), incident steps |

## Project Structure

### Documentation (this feature)

```text
specs/001-lanesure-claims-assistant/
├── spec.md
├── plan.md              # this file
├── research.md          # Phase 0: decisions, rationale, alternatives, open checks
├── api-security.md      # token types and claims, verification order, route matrix, transport controls, kit-scorer compatibility
├── governance-and-audit.md  # AI inventory, audit events, model-call and cost records, integrity, risk register, change control
├── data-model.md        # Phase 1: entities, metadata schema, state, ledger, log record
├── architecture.md      # diagrams: context, components, sequences, access flow, ingestion, deployment
├── security-and-guardrails.md  # roles, isolation measures, threat model, guardrails, test map
├── quickstart.md        # Phase 1: run and validate end to end
├── contracts/
│   ├── ask-api.openapi.yaml   # the public HTTP contract
│   └── internal-interfaces.md # module boundaries the four owners code against
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks), not created here
```

### Source Code (repository root)

The kit requires `python app/app.py` to start the service, so the code lives under `app/` and the kit's `tools/` and `scenarios/` stay untouched.

```text
app/
├── app.py                    # kit entry point: starts the server
├── requirements.txt          # kit file, extended
├── .env.example              # kit file, extended (no secrets)
├── lanesure/
│   ├── settings.py           # settings from environment; limits, dates, paths
│   ├── schemas.py            # request and response models per the OpenAPI contract
│   ├── replies.py            # fixed refusal and notice texts (English and Hinglish)
│   ├── api.py                # POST /ask (X-Request-Id), GET /health, GET /logs and GET /audit/* (admin), serves the page
│   ├── pipeline.py           # token check -> guard -> authorise -> route -> fetch -> write -> validate -> log
│   ├── guard.py              # request validation, injection and intent screens, refusal replies
│   ├── router.py             # rules first, cheap model for the rest; Hinglish normalisation
│   ├── router_rules.py       # rule-based Hinglish and intent phrasings (work at the spend cap)
│   ├── writer.py             # templates and model phrasing from verified facts
│   ├── state.py              # conversation state, access re-check on resource change
│   ├── auth/
│   │   ├── tokens.py         # verification: pinned algorithm, keys by id, issuer, audience, expiry, type, scope
│   │   ├── issue.py          # administrator CLI that issues and revokes tokens (private key never on the service)
│   │   ├── revocation.py     # reloadable revocation list
│   │   └── limits.py         # failed-attempt throttle per source and credential
│   ├── security/
│   │   ├── injection.py      # injection pattern detection and flagging
│   │   ├── limits.py         # request-size limits and per-credential, per-source rate limits
│   │   ├── access.py         # role policy, Authorisation object, record predicates
│   │   ├── masking.py        # phone, email, Aadhaar masking; output scrubber; secret patterns
│   │   └── sql.py            # read-only connection, whitelisted templates only
│   ├── tools/
│   │   ├── claims.py         # claim, policy, payments, grievances lookups
│   │   ├── garages.py        # garage status by date from register plus bulletins
│   │   └── authority.py      # approval authority by payable amount
│   ├── calc/
│   │   ├── wording.py        # wording version from policy start date
│   │   ├── depreciation.py   # depreciation by material and completed vehicle months
│   │   ├── addons.py         # Zero Depreciation allowance, exclusions, consumables cap
│   │   ├── payout.py         # payable amount, total loss, add-ons, consumables cap
│   │   └── tables.py         # structured rate, depreciation, labour, towing tables
│   ├── ingest/
│   │   ├── run.py            # builds .index/ from data/documents
│   │   ├── pdf.py  docx.py  xlsx.py  csvmd.py  ocr.py  audio.py
│   │   ├── vision.py         # optional per-file vision fallback for images OCR cannot read
│   │   ├── tables.py         # structured table and garage-event builders
│   │   ├── chunk.py          # clause-aware chunks with parent links
│   │   └── metadata.py       # type, version, dates, status, authority, restricted, min_role
│   ├── retrieval/
│   │   ├── index.py          # BM25, optional embeddings, metadata filter before ranking
│   │   ├── rerank.py         # optional, added only if measured better
│   │   └── expand.py         # cross-reference and circular-chain following
│   ├── llm/
│   │   ├── client.py         # chain with fallback, timeouts, usage capture
│   │   ├── budget.py         # US$5/day ledger and cap behavior
│   │   ├── cache.py          # request cache (key and value per data-model.md)
│   │   └── prompts.py        # fixed prompts; retrieved text only in a quoted data slot
│   ├── validate.py           # amount, citation and leak checks
│   ├── logging.py            # request summary line derived from response.sent
│   └── audit/
│       ├── events.py         # event types, request context, emit helper (no text, no personal data)
│       ├── chain.py          # append-only daily file, hash chain, standard-output copy, verify
│       ├── usage.py          # consumption summary derived from events; ledger rebuild
│       ├── register.py       # model and prompt register, system.config fingerprint at start
│       └── alerts.py         # thresholds -> security.alert events
└── web/
    ├── index.html            # demo page: role and user pickers, answer, sources, voice, log view link
    └── audit.html            # admin view: request trace, usage by model, route and role, register, alerts

tests/
├── unit/                     # calculator, wording choice, masking, SQL whitelist
├── security/                 # three roles x leak targets; injection cases
├── audit/                    # trail completeness, model-call records, usage vs ledger, integrity, privacy, admin access
├── retrieval/                # gold-set recall at 1 and 5 by source type
├── ingest/                   # inventory: every file indexed or marked unreadable
├── conftest.py               # fixtures for the three roles' Authorisation objects and test tokens
└── api/                      # contract tests against the running app

eval/
├── dev.jsonl                 # dev split for tuning and model choice (with dev_key.jsonl)
├── questions.jsonl           # held-out questions in the kit's format (run once, frozen config)
├── key.jsonl
├── dev_key.jsonl
├── retrieval_gold.jsonl
└── README.md                 # how the splits are made and the rule that held-out is run once

tools/
└── runner_auth.py            # copy of the kit runner that sends the Authorization header (kit files untouched)

pytest.ini                    # test configuration
Dockerfile                    # kit file, extended (public ingestion at build, protected at start)
```

**Structure Decision**: a single Python service (Option 1 style) with a static page, because there is one endpoint, one deployable and four people working in parallel along the module boundaries in `contracts/internal-interfaces.md`. No separate frontend project and no database server.

## Complexity Tracking

> Fill only where the constitution's simplicity principle (VIII) is stretched.

| Item | Why needed | Simpler alternative and why it is kept as a fallback only |
|---|---|---|
| Local embeddings and reranker | Reworded and Hinglish questions miss exact keywords; the dev and held-out sets are reworded on purpose | BM25 plus metadata filters alone. It is built **first**; embeddings and reranker are added only if recall at 5 stays under the 90% target, one change at a time. |
| Audio transcription at ingestion | The helpline recording holds a scored fact (complaint date) | Skipping it would lose the scenario; done once, cached by file hash, local, no spend. |
| Vision-model fallback for images | The rate-card table image and the handwritten note defeat plain OCR at low resolution | Higher-resolution OCR first; the vision call is made at ingestion only, once per file, and its output is cached. |
| Two stores (read-only claims database and writable ledger file) | The spend cap must survive restarts | Keeping the ledger in memory would reset the cap on every restart; the ledger is a separate tiny file, never the claims data. |
| Signed-token verification (US7) | No unauthorised direct call to the API; the role must not come from the request (owner request, constitution 1.1.0 Principle III) | A shared secret or trusted header was rejected: it cannot carry per-user identity and a leak mints any role. Kept small: one maintained token library, public keys only in the service, no login route, no identity provider. |
| Hash-chained audit trail | Every event, access decision and model call must be recorded and checkable (owner request; spend cap depends on it) | Plain log lines: not tamper-evident and not queryable by request id. Kept small: append-only daily file plus a copy to standard output, no database, no log service of our own. |
| Model and prompt register | Changes of model or prompt must be visible and tied to results | A note in DECISIONS.md only: not tied to each request. Kept small: one file written at start-up and at each configuration change. |
