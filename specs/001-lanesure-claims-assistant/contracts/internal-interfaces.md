# Internal Interfaces (module boundaries)

These are the seams the four owners code against so they can work in parallel and test each module alone. They describe inputs, outputs and rules, not code. Names are indicative; the real signatures are fixed in `tasks.md` and the first commit of each module.

Owner suggestions follow [TEAM.md](../../../TEAM.md) (provisional).

## 1. Pipeline order (API, safety and deploy)

`request -> guard -> authorise -> route -> (tools | retrieval | calculator) -> write -> validate -> log -> response`

- Any stage may end the request early with a refusal, a clarifying question, a "cannot read" or a "limit reached" reply.
- A tool is never called before `authorise` has produced an `Authorisation` object.
- The model is called only in `route` (when rules do not suffice) and `write` (when a template does not suffice).

## 2. Authorisation (Data, access control and calculation)

- **In**: request role and user id.
- **Out**: an `Authorisation` object (data-model 3.1) or a refusal if the role or id is unusable.
- **Rules**: customer id comes from the verified token, never from the request body or text in the question; executive masks phone and email; every role masks Aadhaar; restricted content only for managers; `can_write` is always false.
- **Test seam**: a table of (role, target) pairs that must be allowed, masked or denied, run without any model.

## 3. Claims tools (Data, access control and calculation)

- **In**: an `Authorisation` object plus identifiers (claim number, policy number, garage id, date).
- **Out**: typed records with masking already applied, or `not_found` / `denied` (the two must be indistinguishable to a customer asking about someone else's claim).
- **Rules**: only whitelisted parameterised statements; connection is read-only; free-text columns are returned flagged as untrusted.
- **Functions**: claim details, policy details, payments, grievances for a caller, garage status on a date, approval authority for an amount.

## 4. Calculator (Data, access control and calculation)

- **In**: policy and claim facts from the claims tools plus structured tables.
- **Out**: the payable amount, a component breakdown (parts after depreciation, labour, consumables, compulsory deductible, voluntary deductible, add-on effects), the wording version used, and the list of table and clause locators used. Negative results are returned as nil with a reason.
- **Rules**: wording version from policy start date; total loss above 75% of insured value; Zero Depreciation allowance counts only non-rejected claims in the policy year; consumables cap per version; no model involvement.
- **Test seam**: the PRIMER example and the key amounts plus boundary cases before any wiring.

## 5. Ingestion (Ingestion and OCR)

- **In**: `data/documents/**` and the key for the protected investigation file from a deployment secret.
- **Out**: `.index/` with document records, chunks, structured tables, OCR and speech cache (data-model section 2).
- **Rules**: idempotent and cached by file hash; unreadable or damaged files get `status = unreadable` rather than empty text; scans and images record confidence; a re-run picks up new or changed documents only.
- **Test seam**: an inventory check that every file in the data room is either indexed or explicitly marked unreadable, with its metadata printed for review.

## 6. Retrieval (Retrieval)

- **In**: a normalised query, the `Authorisation`, the as-of date, an optional wording version, and optional entity hints.
- **Out**: ranked chunks (with locator and parent), including cross-reference targets, each carrying why it was eligible.
- **Rules**: eligibility filter first (status, as-of date, version, role), then rank; draft, proposed, withdrawn, lapsed, archived, other-insurer and unreadable documents are never returned as deciding sources; restricted chunks only for managers.
- **Test seam**: gold set of question to deciding chunk, reported as recall at 1 and 5 by source type, per stage (BM25 plus filters; plus embeddings; plus reranker).

## 7. Model layer (API, safety and deploy)

- **In**: a task (route, normalise, write), verified facts and quoted clause text as data, the daily ledger.
- **Out**: structured output validated against a schema, plus usage and cost.
- **Rules**: fixed prompts; retrieved text only in a quoted data slot; at most two calls per request; cheap model first, stronger model only after a validation failure, one fallback for outages; before each call check the ledger and, at the cap, return the "limit reached" path instead.

## 8. Validator and scrubber (API, safety and deploy)

- **In**: the draft answer, the facts and chunks used, the `Authorisation`.
- **Checks**: every amount and count in the text equals a computed value; every `sources` entry matches a chunk or table used; no unmasked phone, email or Aadhaar; no secret-like string; no content from restricted chunks for non-managers.
- **On failure**: regenerate once with a stronger model if allowed by the ledger, else return a safe reply (`not_found` or a refusal, never the failing draft).

## 9. Logging (API, safety and deploy)

- **In**: every stage of the pipeline calls `audit.emit(event_type, outcome, reason_code, resource, detail)` through a request context that carries the `request_id`, `caller_hash` and role; the model client calls it for every `model.call` and `budget.event`.
- **Out**: hash-chained audit events (data-model 4.4) to a daily append-only file and to standard output; the request summary line (data-model 4.3) from `response.sent`; `X-Request-Id` on every `/ask` response.
- **Admin reads**: `/logs`, `/audit/events`, `/audit/requests/{id}`, `/audit/usage`, `/audit/verify`, `/audit/register`, all behind an administrator-type token and each recorded as `admin.access`.
- **Rules**: never the question or answer text in the deployed service; if neither the file nor the standard-output write succeeds, data-bearing answers fail closed with a safe reply; the spend ledger is rebuilt from `model.call` events at start-up; audit emit calls must not change any answer.

## 10. Evaluation harness (shared)

- Runs `tools/runner.py` and `tools/score.py` for the kit set and the same pair of files from `eval/` for held-out questions.
- Writes measured results to EVALUATION.md only after a real run; unmeasured cells stay TBD.

## 11. Authentication (API, safety and deploy)

- **In**: the `Authorization` header and the raw request.
- **Out**: a verified `Credential` (data-model 3.5) or a generic 401; for applications, the asserted user checked against `Credential.act_for`; the `Authorisation` (3.1) built from it.
- **Rules**: runs before the body is parsed; pinned algorithm and known key id; issuer, audience, expiry, type, scope and revocation checked; failures return one identical reply and are recorded with a reason code; the service never holds a private signing key; tokens are never logged.
