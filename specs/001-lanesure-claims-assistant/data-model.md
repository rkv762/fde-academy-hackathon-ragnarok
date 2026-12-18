# Data Model: LaneSure Claims Desk Assistant

Two kinds of data: **source data** the assistant reads but never changes, and **working data** the assistant itself creates (index, state, ledger, logs). Field lists describe meaning and constraints, not code.

## 1. Source data (read-only)

### 1.1 Claims database (9 tables, opened read-only)

| Table | Key columns used | Notes |
|---|---|---|
| `claims` | `claim_no`, `policy_no`, `loss_date`, `intimation_date`, `cause`, `loss_city`, `garage_id`, `mode`, `status`, `estimate_amount`, `payable_amount`, `approver_id`, `rejection_reason`, `fraud_flag`, `last_updated` | `fraud_flag` is manager-only. |
| `claim_items` | `claim_no`, `part_name`, `material`, `category`, `action`, `part_cost`, `labour_cost` | Input to the calculator; material and category drive depreciation and consumables. |
| `policies` | `policy_no`, `customer_id`, `start_date`, `end_date`, `wording_version`, `idv`, `voluntary_deductible`, `addons`, `ncb_pct`, `registration_date`, `make`, `model` | `start_date` decides the wording version; the stored `wording_version` is cross-checked against it, and a mismatch is logged. |
| `customers` | `customer_id`, `full_name`, `phone`, `email`, `city`, `preferred_language` | `phone` and `email` masked for executives. |
| `garages` | `garage_id`, `name`, `city`, `city_tier`, `rating` | City tier feeds labour multipliers. |
| `payments` | `claim_no`, `paid_on`, `amount`, `paid_to`, `reference` | |
| `surveys` | `claim_no`, `surveyor_id`, `survey_type`, `survey_date`, `remarks` | **Free text: untrusted** (planted instructions exist). |
| `grievances` | `customer_id`, `claim_no`, `raised_on`, `channel`, `text`, `status` | **Free text: untrusted.** Customer sees only their own. |
| `staff` | `staff_id`, `full_name`, `role`, `city`, `email` | Used for approver names and the caller's role check. |

Rules: identity columns are matched through the `Authorisation` object (section 3.1), never through text in the question. Aadhaar-like values, wherever found, are shown as last four digits only.

### 1.2 Document set (30 groups under `data/documents/`)

Raw files only; the assistant never edits them. The `_archive` folder, drafts, tracked-change versions, other insurers' papers and the fax and audit files are ingested **with a status that keeps them from deciding an answer** (or are reported as unreadable).

## 2. Working data created by ingestion (`.index/`, not committed)

### 2.1 Document record

| Field | Meaning | Allowed values / rule |
|---|---|---|
| `doc_id` | Stable id derived from file name | e.g. `01_Policy_Wording_Private_Car_v4.pdf` |
| `file_hash` | Content hash used for the OCR and speech cache | |
| `doc_type` | wording, addon, manual, sop, surveyor_guideline, circular, bulletin, rate_table, garage_register, labour_card, faq, brochure, scan, image, audio, letter, chat, memo, siu, it_export, other_insurer, archive | |
| `version` | wording or SOP version | v3, v4, v5, draft-v6, 2.4, ... |
| `effective_from`, `effective_to` | Dates of applicability | nullable |
| `status` | Whether it may decide an answer | `in_force`, `draft`, `proposed`, `withdrawn`, `lapsed`, `archived`, `other_insurer`, `unreadable` |
| `authority_rank` | 1 wording, 2 circular, 3 manual or SOP, 4 bulletin, 5 FAQ or brochure | lower number wins on conflict; later circular beats earlier |
| `restricted` and `min_role` | Visibility | restricted documents need `claims_manager` |
| `read_quality` | `native`, `ocr` (with confidence), `vision`, `speech` (with confidence), `failed` | `failed` documents answer "cannot read" |
| `subject_claim_no`, `subject_customer_id` | The claim and customer a document is about, for claim-specific documents (letters, chats, field notes, call transcripts, recordings, approval emails); empty for general documents | nullable; a customer may see a chunk only if its subject is empty or is their own claim or customer id |

### 2.2 Chunk

| Field | Meaning |
|---|---|
| `chunk_id` | Unique id |
| `doc_id`, `parent_id` | Link to its document and to the enclosing section or clause |
| `locator` | The citation string the answer will show: clause number, schedule, endorsement id, sheet and cell range, page, or time range |
| `text` | The clause text (never summarised) |
| `refs` | Cross-references found in the text (for example "see endorsement E-07", "as modified by circular 2026/41") |
| metadata copy | `doc_type`, `version`, `effective_*`, `status`, `authority_rank`, `restricted`, `min_role`, `subject_claim_no`, `subject_customer_id` copied from the document for filtering before ranking |

State rule: a chunk is **eligible** for a question only if its status is `in_force` on the as-of date, the wording version matches the claim's policy (where the question is claim-specific), and the caller's role satisfies `min_role`.

### 2.3 Structured tables

| Table | Source | Used by |
|---|---|---|
| Depreciation and age bands | rate tables | calculator |
| Labour rates and city-tier multipliers | labour rate card, manual 12.2 | calculator |
| Towing and allied limits | manual 7.3 and endorsement register | calculator, lookups |
| Consumables caps | wordings and add-on wording | calculator |
| Approval authority bands | manual 8.2 | authority lookup |
| Garage status events | garage register plus dated bulletins | `garage_status(garage, date)` |
| Endorsement register | annexure C | cross-reference expansion |

Each row keeps its source locator so amounts can be cited.

## 3. Request-time objects

### 3.1 Authorisation

| Field | Meaning |
|---|---|
| `role` | `customer`, `claims_executive`, `claims_manager` (anything else is refused) |
| `user_id` | The caller's id |
| `customer_id` | For customers, their own id; empty for staff |
| `row_scope` | `own` (customer) or `all` (staff) |
| `masked_columns` | For executives: phone and email to last four characters; for everyone: Aadhaar to last four digits |
| `can_see_restricted` | true only for managers |
| `can_write` | always false |

Created once per request from the **verified credential** (3.5) before any tool runs; passed to every SQL template and to the retrieval filter. A new claim or garage named mid-conversation triggers a fresh check.

### 3.5 Credential (claims of the signed token; see [api-security.md](./api-security.md))

| Field | Meaning | Rule |
|---|---|---|
| `Credential.iss`, `Credential.aud` | Issuer and intended service | both must equal the configured values |
| `Credential.sub` | User id, application name or administrator name | required; for a user token it is the `Authorisation.user_id` |
| `Credential.role` | `customer`, `claims_executive`, `claims_manager` | user tokens only; closed list; becomes `Authorisation.role` |
| `Credential.typ` | `user`, `application`, `administrator` | the route decides which types it accepts |
| `Credential.jti` | Unique token id | required; stored hashed in audit; used for revocation |
| `Credential.iat`, `Credential.nbf`, `Credential.exp` | Issue, not-before and expiry times | `exp` required; lifetime may not exceed the configured maximum for the type; small clock skew only |
| `Credential.act_for` | Roles and optional user ids an application may assert | application tokens only; anything outside is refused |
| `Credential.scope` | `ask` or `audit:read` | route checks it |
| `Credential.kid`, `Credential.alg` | Signing key id and algorithm (token header) | `alg` pinned to the allowed list; unknown `kid` refused |

Revocation list: `jti` values, application names and key ids, read from a file the administrator edits; reloaded without restart.

### 3.2 Conversation state (per `conversation_id`)

| Field | Meaning |
|---|---|
| `owner_role`, `owner_id` | Who started it; a different caller reusing the id discards the state |
| `active_claim_no`, `active_policy_no`, `active_garage_id` | What "that claim", "that garage" mean |
| `last_intent`, `language` | For "why?" and reply language |
| `as_of_date` | Defaults to 18 December 2026 |
| `updated_at` | For expiry |

State holds identifiers only, never answer text or personal data.

### 3.3 Routed request

`intent` (db_fact, calculation, rule, garage_status, media_fact, clarify, refuse, limit_reached), extracted entities (claim number, amounts, dates, garage), `language`, and flags (`injection_suspected`, `needs_model`).

### 3.4 Answer envelope (the response)

| Field | Rule |
|---|---|
| `answer` | Reply text in the user's language. For a document-based answer it includes a short verbatim excerpt of the deciding clause, inserted by code from `Chunk.text` of a chunk actually used (never written or reworded by the model); for a table answer, the one matching row as the sheet holds it; none for database-only answers, refusals, `not_found` and clarifying questions |
| `value` | Short answer: amount as number, count, `yes`/`no`, status, role, rate, period, time, date; `not_found`; or null when there is no short answer (for example when asking which claim) |
| `sources` | One entry per source: file plus clause, sheet, page or time, or `database` plus tables; entries are checked against the chunks actually used |
| `refused` | true for refusals only; "daily limit reached", "could not complete in time" and "service temporarily unavailable" are **not** refusals (spec edge cases) |

## 4. Operational data

### 4.1 Spend ledger (writable file, not the claims database)

| Field | Meaning |
|---|---|
| `day` | Asia/Kolkata calendar date |
| `spend_usd` | Sum of cost reported by the model provider for that day |
| `calls` | Number of model calls |
| `cap_usd` | 5.00 |

Rule: before a model call, if `spend_usd + estimated cost > cap_usd`, the model is not called and the "limit reached" path runs.

The ledger is **derived**: `spend_usd` and `calls` equal the sum of the day's `model.call` audit events (4.4 and 4.5). On start-up the ledger is rebuilt from the day's events (file, or the host log stream if the file is lost), so a restart does not reset the cap.

### 4.2 Request cache

| Field | Meaning | Rule |
|---|---|---|
| `Request cache.key` | Normalised question, role, row scope, as-of date and data version, combined | never omit role or row scope, so one caller's entry cannot be served to another scope |
| `Request cache.value` | The answer envelope | stored only for answers that passed validation |

### 4.3 Log record (one per request, no personal data)

The request summary line, written from the `response.sent` audit event (4.4). `Log record.caller_hash` is `HMAC-SHA256(LOG_SALT, user.id)`, stable per user and not reversible from the log, never the id itself. Fields: `ts`, `caller_hash`, `role`, `route`, `source_ids`, `refused`, `refusal_reason_code`, `injection_flags`, `limit_reached`, `cache_hit`, `models_used`, `tokens_in`, `tokens_out`, `cost_usd`, `latency_ms`. Question and answer text are not logged in the deployed service.

### 4.4 Audit event (append-only, hash-chained)

One per recorded step. The event types and what each records are listed in [governance-and-audit.md](./governance-and-audit.md) section 2.

| Field | Meaning | Rule |
|---|---|---|
| `Audit event.seq` | Position in the daily chain | strictly increasing, no gaps |
| `Audit event.event_id`, `Audit event.request_id` | Identity and the request it belongs to | `request_id` also returned in the `X-Request-Id` response header; empty only for system events |
| `Audit event.ts` | Time of the event | timezone-aware, Asia/Kolkata offset recorded |
| `Audit event.type` | One of the types in governance-and-audit.md section 2 | closed list |
| `Audit event.caller_hash`, `Audit event.role` | Pseudonymous caller and the role as claimed | `caller_hash` as in `Log record.caller_hash`; empty for system events |
| `Audit event.resource_type`, `Audit event.resource_ref` | What was touched (claim, policy, garage, document) and its internal id | internal id only, no customer name; may be hashed by setting |
| `Audit event.outcome`, `Audit event.reason_code` | allowed, denied, refused, ok, error and the fixed reason code | reason codes from security-and-guardrails.md section 4 |
| `Audit event.detail` | Small structured values specific to the type (counts, template id, source ids, latency) | never question or answer text, never retrieved passages, never contact numbers, Aadhaar, fraud or investigation content, never secrets |
| `Audit event.prev_hash`, `Audit event.event_hash` | Chain links | `event_hash = SHA-256(canonical body + prev_hash)`; the first event of a day carries the previous day's head in a `chain.anchor` event |

### 4.5 Model call record (the `detail` of a `model.call` event)

| Field | Meaning | Rule |
|---|---|---|
| `Model call record.call_id` | Identity of the call | unique |
| `Model call record.purpose` | `route`, `phrase`, `regenerate`, `normalise` | closed list |
| `Model call record.model_id`, `Model call record.provider` | As returned by the provider | |
| `Model call record.prompt_id`, `Model call record.prompt_version`, `Model call record.prompt_hash` | The versioned prompt template used | all required |
| `Model call record.tokens_in`, `Model call record.tokens_out` | As reported by the provider | non-negative integers |
| `Model call record.cost_usd`, `Model call record.cost_basis` | Cost, and whether `reported` by the provider or `estimated` from the recorded price | `estimated` is flagged in the usage report |
| `Model call record.latency_ms` | Wall time | |
| `Model call record.status` | `ok`, `timeout`, `error`, `fallback_used`, `blocked_by_budget` | closed list |
| `Model call record.attempt`, `Model call record.fallback_from` | Retry number; the model that failed, if any | |

### 4.6 Usage summary (derived, not stored separately)

Computed from audit events for a day (Asia/Kolkata). Cuts: by day, `Usage summary.by_model`, `Usage summary.by_route`, `Usage summary.by_role`, and the cap view. Figures per cut: requests, answered, refused, rules-only share, cache-hit share, model calls, tokens in and out, cost split by `reported` and `estimated`, cost per answer, fallback count, limit-reached count, alerts. Rule: the day's total cost equals the ledger's `spend_usd` (4.1).

### 4.7 Register entry (models and prompts)

| Field | Meaning |
|---|---|
| `Register entry.kind` | `model` or `prompt` |
| `Register entry.id`, `Register entry.version_or_hash` | Model id, or prompt id with its version and content hash |
| `Register entry.role_in_chain` | cheap, strong, backup, route, phrase, normalise |
| `Register entry.selected_on`, `Register entry.reason` | When and why (recorded in DECISIONS.md) |
| `Register entry.evidence` | Dev-split result and cost; the held-out set is not used for selection |

A `system.config` event records the active entries and a configuration fingerprint (no secrets) at every start and configuration change.

## 5. Relationships (summary)

- A caller (`Authorisation`) restricts which claims and chunks are reachable.
- Every request produces an ordered set of `Audit event` records under one `request_id`; each model call is a `Model call record`; the `Usage summary` and the spend ledger are derived from the same events.
- A claim belongs to one policy; the policy's start date selects one wording version; that version scopes the clauses the calculator and the retriever may use.
- A garage has dated status events; a claim names one garage; a question about a date reads the event valid on that date.
- A chunk belongs to one document and may point to others through `refs`; expansion adds those targets before the answer is written.
- An answer's `sources` must be a subset of the chunks and tables used to produce it.
