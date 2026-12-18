# Phase 0 Research: LaneSure Claims Desk Assistant

Each entry: **Decision**, **Rationale**, **Alternatives considered**, and, where something cannot be settled from this repository, an explicit **Check before building** item. Nothing here is a measured result. Anything marked TBD is to be measured or verified during the build, not assumed.

## R-01. Overall shape: deterministic pipeline with a thin model layer

- **Decision**: guard, route, authorise, fetch, write, validate, in plain Python modules in one service. The model classifies and phrases; code authorises, fetches, calculates and checks.
- **Rationale**: the spec requires exact rupees (FR-011, FR-013), record-level privacy (FR-014 to FR-016) and clause citations (FR-003). Each of those is checkable in code and unreliable in a prompt. It also keeps most questions off the paid model, which is what makes the US$5 cap workable (FR-028).
- **Alternatives**: a tool-calling agent that lets the model choose and write queries (rejected: the model would sit inside the security boundary, and cost and latency vary); one big retrieval-then-generate prompt (rejected: it cannot guarantee amounts or access control).

## R-02. Ingestion: clause-aware chunks with a metadata record per chunk

- **Decision**: parse each file type with a dedicated reader, split at clause, schedule, endorsement and table boundaries, keep a parent link (clause to section to document), and attach to every chunk: document id, type, version, effective-from and effective-to, status (in force, draft, proposed, withdrawn, lapsed, archived, other insurer), authority rank, region, `restricted`, `min_role`, and a locator (page, clause, sheet, timestamp).
- **Rationale**: wrong-contract, stale-FAQ and withdrawn-circular traps are all metadata problems; a fixed-size chunker cannot see them. Clause locators are what the `sources` field needs (FR-003).
- **Structured data**: Excel rate tables, the labour rate card, the garage register and the endorsement register are loaded as **tables**, not text, so the calculator reads exact cells. The garage register is combined with dated bulletin events into a garage status history.
- **Alternatives**: fixed-size overlapping chunks (kept as the baseline in the retrieval comparison, not the design); page-level chunks (rejected: a clause and its exception can sit on different pages).

## R-03. Messy media: OCR and speech once, cached by file hash

- **Decision**: text PDFs read natively; scanned PDFs and images use Tesseract at a higher resolution than the 90 dpi that garbled the rate-card table earlier; a vision-model call is a per-file fallback; the recording is transcribed with faster-whisper locally. Every result is cached by file hash with a confidence note, and names heard in audio are checked against the database before use.
- **Rationale**: the spec requires scans, handwriting, screenshots and the recording to be usable (FR-010) without paying at question time (FR-028). Reading an illegible fax or a damaged file as "cannot read" is the required behavior (FR-004).
- **Alternatives**: a vision model for every page at question time (rejected: cost and latency); skipping media (rejected: scored scenarios depend on it).
- **Check before building**: re-run OCR of the three scanned circulars and the rate-card image at higher resolution and compare digits against the neighbouring typed circulars; record the result in EVALUATION.md.

## R-04. Retrieval: filter first, then rank, in measured stages

- **Decision**: three stages, each kept only if recall improves on the gold set (Principle VI): (1) metadata filters (as-of date, status, wording version, caller's role) plus BM25; (2) add local embeddings and fuse ranks; (3) add a small local reranker over the top candidates. After ranking, cross-references are followed (manual clause to the endorsement that amends it; circular to the circular it modifies) and up to the parent clause is added for context.
- **Rationale**: applicability must be decided before similarity, otherwise the newest or most similar document wins (the deck's number-one trap). Staging keeps complexity honest (Principle VIII).
- **Alternatives**: embeddings only (rejected: weak on clause numbers and exact terms); a hosted vector database (rejected: about 15 MB of text does not need a server); GraphRAG (out of scope in the constitution).
- **Open**: which embedding and reranker model; chosen by comparing two or three small candidates on the gold set. TBD.

## R-05. Wording version and the calculator

- **Decision**: the policy start date selects the wording (before 1 October 2026: v3; from 1 October: v4; from 15 December: v5); the calculator is pure functions over structured tables, ordered as the manual states (parts less depreciation, plus labour, plus allowed consumables, less compulsory and voluntary deductibles), with total-loss at 75% of insured value, Zero Depreciation limits, the consumables cap and approval authority by payable amount. Results below zero are shown as nil.
- **Rationale**: Principle II; the scorer accepts only +-Rs 1.
- **Alternatives**: letting the model do the arithmetic (rejected: unreliable and not testable); loss-date or policy-year-end versioning (rejected: contradicts clause A2).
- **Check before building**: unit tests first, from the PRIMER example and the key amounts, before any wiring.

## R-06. Language models and cost control

- **Decision**: OpenRouter with the paid key through the existing OpenAI-compatible client and the `LLM_CHAIN` setting. Use a small cheap model for routing, Hinglish normalisation and phrasing, and a stronger one only for multi-clause questions that fail validation on the first pass; one fallback model for outages. Per request: at most two model calls and a small prompt budget. Deterministic templates produce the reply when no model is needed (status, amount, count, garage status). A request cache and a spend ledger sit in front of every call.
- **Daily cap (spec FR-028, clarified)**: US$5 per day, counted in the Asia/Kolkata calendar day. At the cap, every question that rules and records can answer still works; model-dependent questions receive "daily limit reached, try tomorrow", marked as not answered. As a second layer, create a dedicated OpenRouter key with its own credit limit if the dashboard allows one.
- **Rationale**: Principle VII and the owner's instruction that token cost must stay low.
- **Alternatives**: a single strong model for everything (rejected: cost); free-tier models only (rejected: the kit's free limits are too small for the scorer plus evals).
- **Check before building (cannot be verified from the repository)**: current model identifiers and per-token prices on OpenRouter; pick the cheap and strong models by running the 45 scenarios and the dev split (never the held-out set) against two or three candidates and recording accuracy and cost. All figures TBD.

## R-07. Observability and the log view

- **Decision**: one JSON line per request with: time, hashed caller id, role, route, source ids, whether refused and reason code, injection flags, latency, models used, tokens and cost, cache hit. **No question text, answer text or personal data.** Logs go to standard output (so the host collects them) and the page links to an admin-only view of the same fields, protected by a token held in a secret.
- **Rationale**: the owner wants the page and logs; the constitution forbids raw personal data in logs; an unprotected log page would itself be a leak.
- **Alternatives**: logging question text for debugging (rejected for the deployed service; allowed only in a local debug mode that is off by default); a hosted log product (rejected: more setup than needed tonight).

## R-08. Security design

- **Decision**: an `Authorisation` object is created from the verified token's role and id before any tool is called; every SQL template requires it and adds the role predicate (customer: own customer id; executive: all rows, masked columns; manager: all rows). Only whitelisted, parameterised statements are executable, on a connection opened read-only. Restricted documents (the investigation summaries, the IT export that contains a password, internal approval emails as marked in metadata) are excluded from the index for non-managers by metadata filter, and secret-like strings are removed by the output scrubber for every role. The protected investigation file is decrypted at ingestion with a key supplied by a deployment secret, never read from retrieved text and never written to the repository.
- **Customer review reply and refusals**: fixed reply texts defined in code, matching the clarified spec (executive: "under review by a manager"; customer: neutral reply with no mention of fraud or investigation).
- **Prompt injection**: retrieved text and database free text are placed in a quoted data slot; the router and tool selection ignore instructions found there; known patterns are flagged and logged; tests plant instructions in surveys, grievances and the archive notes.
- **Rationale**: Principles III and V; fails closed.
- **Alternatives**: prompt-only rules (rejected); filtering the model's output only (rejected: the model has already seen the data).

## R-09. Conversation state and follow-ups

- **Decision**: server-side state per conversation id holding the active claim, policy, garage, language, last intent, and the role and id that owns the conversation. A follow-up that names a new claim, or says "the other one", triggers a fresh authorisation check. If the conversation id is reused with a different caller, the state is discarded.
- **Rationale**: FR-021 and Story 3 scenarios 9 and 10; the manual (14.5) says to ask which claim when ambiguous.
- **Alternatives**: sending raw history to the model each turn (rejected: cost and leak risk).

## R-10. Hinglish

- **Decision**: one cheap call normalises the question into an English query plus extracted entities (claim number, amounts, dates) that are copied verbatim and checked against the original text; the reply language follows the user's language. Common Hinglish status and payout phrasings are also matched by rules so they keep working at the spend cap only where rules suffice.
- **Alternatives**: multilingual embeddings alone (rejected: does not handle intent); a translation service (rejected: another dependency).

## R-11. Voice (scenario D9)

- **Decision**: the demo page uses the browser's speech recognition and speech synthesis; the question goes to the same text endpoint and the spoken reply is the text answer, with sources shown on screen. A spoken claim number is read back for confirmation before the question is sent.
- **Rationale**: zero server cost, no new endpoint, identical access control; D9 is judged from the recorded video (FR-024).
- **Alternatives**: server-side speech with Whisper and a speech-synthesis model (rejected: cost, latency, extra surface); a telephony product (out of scope).
- **Check before building**: confirm the browser used for the recording supports the speech APIs; fall back to typed input shown with spoken output if not.

## R-12. Hosting on AWS and a fallback

- **Decision**: package the kit `Dockerfile` (extended for dependencies; public ingestion at image build; the one secret-dependent step, the protected investigation file, at container start from the secret store so the key never enters an image layer) and run **one instance** on AWS with HTTPS, secrets in AWS Secrets Manager, and logs in CloudWatch. Pin the instance count to one so the spend ledger is consistent.
- **Check before building (cannot be verified here; the AWS tools in this session were unreachable without credentials)**: which AWS container service is open to the team's account and region tonight (candidates: a managed container web service such as App Runner or ECS Express Mode, or ECS on Fargate behind a load balancer), whether the account has quota and a billing method, and how long first deployment takes. If this costs more than an hour, use the kit's Cloud Run route (constitution fallback).
- **Alternatives**: Lambda (rejected: model and index load time, 60-second limit pressure); a virtual machine (rejected: manual patching and HTTPS setup).

## R-13. Evaluation approach

- **Decision**: four layers: (1) the kit scorer on the 45 scenarios; (2) a dev split in `eval/` for tuning and model choice, and a separate held-out set, both in the kit's format, the held-out set run once on a frozen configuration and replaced if it ever drives a change; (3) retrieval gold set with recall at 1 and 5 by source type, run per retrieval stage; (4) unit tests for the calculator and security tests under three roles with leak targets. Measured numbers go into EVALUATION.md and nowhere else first.
- **Rationale**: Principle VI; matches EVALUATION.md.

## R-14. AI governance and audit trail

- **Decision**: one hash-chained, append-only audit trail of typed events per request (receipt, access decisions, refusals, routing, tool calls, retrievals, calculations, cache lookups, model calls, budget events, validation, response, admin access, configuration, ingestion, alerts), written to a daily file and to standard output (host log service). Usage and the spend ledger are derived from the events. Callers are recorded as an HMAC of their id; claim and policy references are kept; no question or answer text is stored. Full design in [governance-and-audit.md](./governance-and-audit.md).
- **Rationale**: the spec requires proof of who accessed what, which models were called and what they cost (FR-032 to FR-041, SC-010 to SC-012) without storing personal data; deriving the ledger from the events removes drift and fixes the restart problem that a separate in-memory ledger has; a hash chain gives tamper evidence without a database.
- **Alternatives**: a database table for events (rejected: a second store and a writable path for no gain at this scale); logging question and answer text (rejected: Principle III and the privacy tests); a separate cost ledger only (rejected: cannot be reconciled with the trail); an external observability product (deferred: not needed for the entry).
- **Check before building**: (a) the OpenRouter response fields for tokens and cost, and whether a per-call cost is returned, so the `reported` versus `estimated` split is real; (b) whether the chosen AWS service keeps a persistent volume, or the host log stream must be used to rebuild the day's spend after a redeploy; (c) the audit retention period (team decision, TBD); (d) alert thresholds from observed behavior (TBD).

## R-15. API authentication

- **Decision**: every protected call carries a signed token (user, application or administrator type) verified with public keys held by the service; tokens are issued offline by an administrator tool; there is no login route. Identity and role come from the token only. Full design in [api-security.md](./api-security.md).
- **Rationale**: the user required that no one can call the API directly without authorisation and that the token carries the user's information; an asymmetric signature means a compromised service still cannot mint tokens; no login route removes the password store and brute-force surface; separating token types stops privilege crossing.
- **Alternatives**: a shared API key (rejected: carries no user identity, cannot bind role); trusting the body role (rejected: role spoofing); a login endpoint with seeded passwords (rejected for now: new attack surface and a public repository cannot hold real passwords); a symmetric-key token verified and minted by the same service (rejected: a service compromise could mint any role).
- **Check before building**: (a) whether the organisers' scorer can send an `Authorization` header or a token (it does not by default: `tools/runner.py` sends only `Content-Type`); if not, the narrow application-token-in-address option applies; (b) where the private signing key lives for the team (a password manager or the AWS secret store, never the repository); (c) maximum lifetimes by type (TBD); (d) the maintained token library and its pinned version.

## Summary of open checks (all must be closed during the build, none can be decided here)

| # | Item | Owner suggestion | Where recorded |
|---|---|---|---|
| 1 | Current OpenRouter model IDs and prices; choose cheap and strong models by test | API, safety and deploy | DECISIONS.md, EVALUATION.md |
| 2 | Embedding and reranker model choice (only if stage 1 misses the target) | Retrieval | EVALUATION.md |
| 3 | OCR resolution and vision fallback results on scans and the rate-card image | Ingestion and OCR | EVALUATION.md |
| 4 | Which AWS service and region; time to first deploy | API, safety and deploy | DECISIONS.md |
| 5 | Browser support for speech on the recording machine | API, safety and deploy | README |
| 6 | Dedicated OpenRouter key with a credit limit, if offered (task T020) | API, safety and deploy | README |
| 7 | OpenRouter per-call token and cost fields; audit rebuild source after a redeploy; retention period; alert thresholds | API, safety and deploy | governance-and-audit.md, DECISIONS.md |
| 8 | Can the organisers' scorer send a token or header? If not, use the narrow application-token option; signing key location; token lifetimes | API, safety and deploy | api-security.md, README |
