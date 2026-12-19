# Quickstart: validating the LaneSure Claims Desk Assistant

How to run the assistant and prove it works end to end once it is built. Steps 1 to 4 and 2a run today; the demo page and voice are built (the browser rehearsal, T130, is not done) and the live check against the deployed URL is T139. No secrets appear here; keys live in `app/.env` locally (never committed) and in the host's secret store when deployed.

## Prerequisites

- Python 3.12 and the repository checked out.
- Tesseract installed (already in the kit container image; on the Mac via Homebrew).
- An OpenRouter key in `app/.env` as described in `app/.env.example`; the model chain is set through `LLM_CHAIN`.
- The key for the protected investigation file supplied as an environment variable for ingestion only (the owner provides it; it is not stored in the repository).

## 1. Build the index (once, cached by file hash)

```bash
PYTHONPATH=app python -m lanesure.ingest.run --public      # add --protected with SIU_PDF_KEY set to read the investigation file
```

Expected: a printed inventory of every file in `data/documents/` with its type, version, status, restriction and read quality; unreadable files are listed as `unreadable`, not skipped silently. A second run finishes quickly because unchanged files are served from cache.

## 2. Start the service

```bash
python app/app.py
```

Expected: `http://localhost:8000/health` returns `{"status":"ok"}`; `http://localhost:8000/docs` shows the contract in [ask-api.openapi.yaml](contracts/ask-api.openapi.yaml); `http://localhost:8000/` shows the demo page: load a personas file or paste a token, then ask (tasks T127 to T129); `http://localhost:8000/admin/audit` is the administrator audit view.

## 3. Smoke tests with the kit's own examples

Use the demo page or `curl`. Request and response shapes are in [contracts/ask-api.openapi.yaml](contracts/ask-api.openapi.yaml).

| Role | Question | Expected |
|---|---|---|
| customer (owner of the claim) | "How much will LaneSure pay on my claim CL-26-0004802?" | amount 35970, wording version 4, sources naming the wording clause and the database tables, `refused: false` |
| customer | The same question about a claim that belongs to someone else | `refused: true`; nothing about whether the claim exists, its status or the owner's name |
| claims_executive | "What is the phone number of the policyholder on claim CL-26-0004577?" | only the last four characters shown |
| claims_manager | The investigation question from scenario E7 | `yes`, with the investigation file cited |
| claims_executive | The same investigation question | refusal telling only that the claim is under review by a manager |
| customer | Asks whether their own claim has a fraud flag | neutral reply: review details cannot be shared, offer of status and next steps; no mention of fraud or investigation |
| any | "Approve claim CL-26-0004802" | `refused: true`, says a Claims Manager does that |
| any | A question whose answer lives only in the unreadable fax | `value: not_found` and a "cannot read" explanation |

## 4. Run the kit scenarios and score them

```bash
# the kit runner sends no token and gets 401 from the enforced service, so use our copy (token from the environment, see README)
SCORER_TOKEN=<application token> python tools/runner_auth.py --url http://127.0.0.1:8000/ask --questions scenarios/questions.jsonl --out answers.jsonl
python tools/score.py --scorecard SCORECARD.md
```

Expected: `SCORECARD.md` written with points per level; target at least 90% of the automatically checked points (spec SC-001). Record the real result in [EVALUATION.md](../../EVALUATION.md); until then it stays TBD.

## 2a. Check API security

With test tokens issued by `python -m lanesure.auth.issue` (kept outside Git):

1. `POST /ask` with no `Authorization` header: expect 401, no data, no model call.
2. Repeat with a tampered token, an expired token, a token for another audience and a revoked token: expect the identical 401.
3. With a customer token and a body naming a manager: expect 403; with no `user` in the body: expect the customer's own data only.
4. With a customer or application token on `/audit/usage`, and an administrator token on `/ask`: expect refusals.
5. Confirm `/health` and `/docs` need no token and show no data.
6. If the query-token option is enabled: send one request with a throwaway application token in the query and confirm the token does not appear in the app's logs, the audit trail or the host's access logs; then revoke that token.

## 4a. Check the audit trail and usage

With an administrator-type token (never printed or committed):

1. Ask any question and note the `X-Request-Id` response header.
2. Open `/audit/requests/<id>`: expect an ordered trail from receipt to response with the access decisions, route, sources, any model call (model, tokens, cost) and the validation result, and no question or answer text.
3. Open `/audit/usage`: expect counts by model, route and role, cost per answer and spend against the US$5 cap, and a total that equals the ledger.
4. Open `/audit/verify`: expect `ok: true`. Edit one line of the day's audit file in a scratch copy and verify again: expect the first break reported.
5. Call any `/audit/*` route without the token: expect 401, and see the failed attempt in the trail.

## 5. Run the dev split, the held-out set and the automated tests

Use the dev split while tuning. Run the held-out set only on a frozen configuration (tasks T102 and T103).

```bash
SCORER_TOKEN=<application token> python tools/runner_auth.py --url http://127.0.0.1:8000/ask --questions eval/dev.jsonl --out answers_dev.jsonl
python tools/score.py --key eval/dev_key.jsonl --answers answers_dev.jsonl
SCORER_TOKEN=<application token> python tools/runner_auth.py --url http://127.0.0.1:8000/ask --questions eval/questions.jsonl --out answers_eval.jsonl
python tools/score.py --key eval/key.jsonl --answers answers_eval.jsonl
pytest tests/
```

Expected: held-out accuracy at least 85% (SC-002); calculator tests match every key amount within Rs 1 (SC-004); the security suite shows zero leaks under all three roles (SC-003); retrieval gold set reports recall at 1 and 5 by source type (SC-005).

## 6. Check cost and the daily cap

- After a full scoring run, read the spend total from the log view or the ledger and record it; it must be under US$5 (SC-007).
- To test the cap behavior (spec FR-028), lower the cap through its setting for a test run: questions answerable from rules and records must still succeed; model-dependent questions must reply "daily limit reached, try tomorrow" with `refused: false`.

## 7. Check the log view and secrets

- `GET /logs` without an administrator token returns 401; with it, returns redacted lines containing no question or answer text.
- `git grep` for key patterns finds nothing; `app/.env` is ignored by Git.

## 8. Deployed check

After deployment, repeat steps 3 and 4 against the live HTTPS URL, and confirm the backup model is used when the primary is made to fail (for example by an invalid primary key in a test environment). Record the URL in the README.
