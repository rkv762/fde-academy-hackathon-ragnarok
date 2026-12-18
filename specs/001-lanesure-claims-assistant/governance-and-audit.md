# AI Governance and Audit

Companion to [spec.md](./spec.md) (User Story 6, FR-032 to FR-041), [plan.md](./plan.md), [security-and-guardrails.md](./security-and-guardrails.md) and [data-model.md](./data-model.md) section 4. It answers: **who did what, which model was called, what it cost, what evidence was used, and can we prove nothing was altered afterwards?**

This is an internal governance design for the hackathon system. It is not a regulatory classification or legal advice; any mapping to insurance, data-protection or AI regulation is out of scope and would need a separate review. Every number that is not yet measured is **TBD**.

## 1. AI system inventory (register entry)

| Item | Value |
|---|---|
| System | LaneSure Claims Assistant (`POST /ask`, demo page, admin audit views) |
| Purpose | Answer questions from claims staff and customers about policy rules and claims, with cited sources and exact amounts |
| Nature of output | **Information, not decisions.** It cannot approve, reject, change or pay anything (security-and-guardrails section 1) |
| Users | Customer, claims executive, claims manager (callers); administrators (audit views, by administrator-type token only) |
| Data used | Claims database (read-only), LaneSure documents, structured rate tables, garage events |
| Data not used | Real customer data from outside the kit; nothing is sent for model training |
| Models | A small set of language models through one gateway (OpenRouter): cheap, strong, backup. Identifiers and prices **TBD** until selection (task T122 in tasks.md) |
| Where models are used | Routing of hard cases (Hinglish, follow-ups) and phrasing of verified facts only. Never for access control, SQL, arithmetic or citation checks |
| Human oversight | Managers decide claims; the assistant refuses all action requests; unanswerable questions return `not_found` rather than a guess |
| Internal risk view | Advisory, read-only; main risks are a wrong payout figure, a data leak, prompt injection and cost overrun (see section 6) |
| Owners | See [TEAM.md](../../TEAM.md); named accountable owner per area in section 9 |

## 2. What is recorded: the audit trail

One **audit trail per request**, made of ordered **audit events** that share a `request_id`. Together they answer "what happened, in what order, under whose authority, using which model and sources".

| # | Event type | Recorded when | Key fields (no raw text) |
|---|---|---|---|
| 1 | `request.received` | Every call to `/ask` | caller_hash, role, conversation_hash, question_hash, question_length, language, channel (text or voice) |
| 2 | `request.rejected` | Malformed, oversize, unknown role, rate-limited | reason_code |
| 3 | `guard.flag` | Injection pattern found in a question or retrieved data | flag_type, where (question, document, record) |
| 4 | `auth.decision` | Every object-level check (claim, policy, garage, document) | resource_type, resource_ref, allowed, reason_code |
| 5 | `action.refused` | Approve, reject, reopen, change, legal, other-insurer requests | intent, reason_code |
| 6 | `route.chosen` | After routing | route, router (rules or model), intent |
| 7 | `tool.call` | Each read-only query template | template_id, row_scope_applied, rows_returned (count only) |
| 8 | `retrieval.run` | Each retrieval | stage, filters_applied, source_ids, eligible_count |
| 9 | `calc.run` | Each calculation | calc_id, wording_version, value (the amount, which is business data), source_ids |
| 10 | `cache.lookup` | Every cache check | hit |
| 11 | `model.call` | Every language-model call (full record in section 3) | model, purpose, tokens, cost, latency, status |
| 12 | `budget.event` | Warning at 80% of the day's cap, cap reached | spend_usd, cap_usd, day |
| 13 | `validation.result` | After writing | checks_passed, failed_check, regenerated |
| 14 | `response.sent` | Every response | route, refused, reason_code, latency_ms, source_ids, models_used, cost_usd |
| 15 | `admin.access` | Any view of audit, log, usage or register data | endpoint, actor (administrator name from the token), client_hash, success |
| 16 | `system.config` | Service start and any configuration change | config_fingerprint, model chain ids, prompt versions, as_of_date, data_version, commit id; **never secrets** |
| 17 | `ingest.run` | Each ingestion run | files_read, files_skipped (unchanged), files_unreadable, per-file hash |
| 18 | `security.alert` | A threshold in section 7 is crossed | alert_type, caller_hash, window |
| 19 | `chain.anchor` | First event of each day | previous day's chain head hash, event count |
| 20 | `credential.check` | Every protected call | outcome, reason_code, token type, application name, hashed token id, source hash, user acted for; never the token |

### What is never recorded

Raw question text, raw answer text, retrieved passages, full phone numbers, emails, Aadhaar numbers, fraud flags or investigation content, secrets and keys. The only free text kept is fixed reason codes and template ids. Local debugging may log text only when `LOG_DEBUG` is on, which is off in the deployed service and is itself a `system.config` event. The `question_hash` allows an auditor who already holds a suspect question to confirm it was asked, without the log being a store of questions.

### Identity in the trail

- `caller_hash = HMAC-SHA256(LOG_SALT, user.id)` is stable, so "everything caller X did" is answerable, and it is not reversible from the log alone. An administrator computes the hash of a known user id with an admin-only lookup to find that person's trail.
- `resource_ref` is the internal claim, policy or garage identifier the caller touched. Internal identifiers are kept so an auditor can answer "who looked at claim CL-26-xxxxxxx". They carry no customer name. A setting can hash them if the team decides they are too sensitive.
- The role is taken from the verified token ([api-security.md](./api-security.md)); for application tokens the trail records both the application and the user it acted for.

## 3. Model calls and consumption

Every language-model call writes one `model.call` event. The fields below are the **Model call record** (data-model 4.5).

| Field | Meaning |
|---|---|
| `call_id`, `request_id` | Identity and link to the request |
| `purpose` | `route`, `phrase`, `regenerate`, `normalise` |
| `model_id`, `provider` | As returned by the provider |
| `prompt_id`, `prompt_version`, `prompt_hash` | Which versioned prompt template was used |
| `tokens_in`, `tokens_out` | As reported by the provider |
| `cost_usd` | As reported by the provider; if the provider does not report it, computed from the recorded price and marked `estimated` |
| `latency_ms` | Wall time of the call |
| `status` | `ok`, `timeout`, `error`, `fallback_used`, `blocked_by_budget` |
| `attempt`, `fallback_from` | Retry number and the model that failed, if any |
| `cache` | Whether the answer came from the request cache (then no call is made and the event is `cache.lookup` with `hit: true`) |

### Consumption and cost reporting

`GET /audit/usage` aggregates the recorded events (data-model 4.6 **Usage summary**). It is derived from the events, not kept separately, so it cannot drift from them.

| Cut | Figures |
|---|---|
| By day (Asia/Kolkata) | requests, answered, refused, rules-only share, cache-hit share, model calls, tokens in and out, cost, fallback count, limit-reached count |
| By model | calls, tokens in and out, cost, mean latency, error and timeout counts |
| By purpose and route | calls and cost per route; cost per answer |
| By role | requests, refusals, cost |
| Cap | spend so far today, cap, remaining, time the cap was crossed |

Cost per answer, median latency and daily cost are **measured here** and recorded in [EVALUATION.md](../../EVALUATION.md) (task T121); none is stated before measurement.

### Spend ledger from the trail

The spend ledger (data-model 4.1) is the sum of the day's `model.call` costs. On start-up it is **rebuilt from the day's events**, so a restart does not reset the US$5 cap. Because the trail is also streamed to the host's log service, a redeploy that loses the local file can still be rebuilt from the log stream (an open check in research R-14). As a second layer, a dedicated provider key with its own credit limit remains the plan.

## 4. Integrity: tamper-evident, not tamper-proof

- Every event carries `seq`, `prev_hash` and `event_hash = SHA-256(canonical event body + prev_hash)`. Altering, deleting or reordering any past event breaks the chain from that point.
- Events are written append-only to a daily file and to standard output (host log service) at the same time, so two copies exist in two places.
- At each day's close the chain head is written into a `chain.anchor` event that opens the next day's file.
- If the daily file or the previous day's head is missing at start-up, the service never pretends the chain is whole: it recovers the last head from the host log copy when that copy can be read, and otherwise starts a new chain whose first event is a `chain.anchor` marked `chain_restarted` with the reason, writes a `security.alert`, and `GET /audit/verify` reports the gap as a break at that point.
- `GET /audit/verify` re-computes the chain and reports the first break, if any.
- Honest limit: someone with full control of the instance could rewrite both the file and the chain. The second copy in the host's log service and, as an optional step, a write-once store are the mitigations. Rating this as **tamper-evident only** is deliberate.

## 5. Who may see the audit data

| Actor | Access |
|---|---|
| Customer, executive, manager (callers) | None. They never see audit data, including about their own requests |
| Administrator | `GET /audit/*` and `/logs` with their own administrator-type token (named, revocable) |
| Everyone | Each response carries an `X-Request-Id` header (the body is fixed by the kit contract and unchanged) so a user can quote it when reporting a problem |

Every administrator view is itself an `admin.access` event, including failed token attempts. Each administrator token names its holder, so every view is attributable.

## 6. Risk register (internal)

| Risk | Likelihood and impact | Control | Evidence an auditor can pull |
|---|---|---|---|
| Wrong payout figure | TBD | Amounts computed in code and validated | `calc.run`, `validation.result` per request |
| Leak of another person's data | TBD | Authorisation and masking in the data layer | `auth.decision` denials; security suite results |
| Prompt injection | TBD | Retrieved text is data; code decides tools | `guard.flag` events |
| Unauthorised change request | TBD | No write path | `action.refused` events; static scan test |
| Cost overrun | TBD | Daily cap, cache, rules first | `budget.event`, usage report |
| Silent model change or prompt edit | TBD | Versioned prompts, hashed | `system.config`, model register |
| Audit tampering | TBD | Hash chain and second copy | `/audit/verify` |
| Audit becomes a data leak | TBD | No text or personal data in events | `test_audit_privacy` |

Likelihood and impact stay **TBD** until the team scores them; none is invented here.

## 7. Monitoring and alerts

Alerts are `security.alert` events, shown at the top of the usage view. All thresholds are settings and are **TBD** until the team sets them from observed behavior.

| Alert | Trigger |
|---|---|
| Denial burst | A caller exceeds N denied access checks within a window (probing for other people's claims) |
| Injection spike | More than N `guard.flag` events within a window |
| Validation failures | Validation failure rate above a limit |
| Fallback in use | Backup model share above a limit |
| Cap approaching | Spend at 80% of the day's cap, then cap reached |
| Latency | A request exceeds the internal deadline |
| Audit integrity | A chain break found by verification |

## 8. Change management

- Prompts live in version control as numbered templates; each model call records the prompt id, version and content hash.
- On every start and every configuration change a `system.config` event records the model chain, prompt versions, as-of date, data version and commit id, so "what was running when this answer was given" is answerable.
- Model or prompt changes need a recorded reason in [DECISIONS.md](../../DECISIONS.md) and a dev-split run before release; the held-out set is not used to tune (constitution Principle VI).
- The register below is filled with real identifiers only after model selection.

### Model register (to complete, values TBD)

| Model id | Provider | Role in chain | Date selected | Price in and out per million tokens | Evidence (dev-split result, cost) |
|---|---|---|---|---|---|
| TBD | OpenRouter | cheap | TBD | TBD | TBD |
| TBD | OpenRouter | strong | TBD | TBD | TBD |
| TBD | OpenRouter | backup | TBD | TBD | TBD |

### Prompt register (to complete)

| Prompt id | Purpose | Version | Content hash | Changed on | Reason |
|---|---|---|---|---|---|
| route | Classify hard-case questions | TBD | TBD | TBD | TBD |
| phrase | Phrase verified facts with citations | TBD | TBD | TBD | TBD |
| normalise | Hinglish normalisation | TBD | TBD | TBD | TBD |

## 9. Accountability and incident handling

| Area | Accountable (provisional, from TEAM.md) |
|---|---|
| Audit trail, usage reporting, deployment | Randhir Kumar Verma |
| Ingestion events | Vijay Kulkarni |
| Retrieval events | Shriprakash Singh |
| Access decisions and calculation events | Phani Sai |

**If a leak or a wrong amount is suspected**

1. Note the `X-Request-Id`, or the time and caller, and pull the trace from `/audit/requests/{id}`.
2. Check the chain with `/audit/verify` so the trace can be trusted.
3. Read `auth.decision`, `tool.call`, `retrieval.run` and `validation.result` to find the stage that failed.
4. Contain: rotate the affected key or token, and disable the failing route by setting.
5. Record the finding, the fix and the regression test in DECISIONS.md and EVALUATION.md.

## 10. What this design does not claim

- It does not claim regulatory compliance of any kind.
- It does not identify individuals beyond the pseudonymous caller hash; callers are identified only by signed tokens issued by the administrator tool (api-security.md), and password sign-in, single sign-on and multi-factor authentication are out of scope.
- Retention period for the audit files is a team decision: **TBD**. The deployed hackathon system keeps them at least for the evaluation period.
- Cost figures are measured from provider-reported usage; if a provider omits cost for a call, the record is marked `estimated`.
