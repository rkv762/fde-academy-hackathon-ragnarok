# Decision log (at least three decisions)

**Status:** these decisions were made at design time, before the build, from the kit and [docs/DESIGN_GUIDE.md](docs/DESIGN_GUIDE.md). Where the template asks for "a number from your tests", the number is marked **TBD** until we measure it; replace it with the real result and note whether the decision stood.

## Decision 1: Calculate every amount and answer every count in code, and use the model only to understand and to explain
- **Context:** the largest class of scenarios (B4-B7, D5-D7, E1, F1, F6) turns on exact rupees, and the scorer accepts only +-Rs 1. Language models slip on multi-step arithmetic, and the manual says the wording applies in a fixed order (parts less depreciation, plus labour, plus consumables, less two deductibles).
- **Options:** (a) let the model do the sum from retrieved clauses; (b) let the model write the arithmetic as code at query time; (c) a fixed calculator and rules in code, fed by database facts and structured rate tables.
- **Chosen because:** (c) is deterministic, unit-testable, and makes the answer reproducible. The kit's own primer says to do the arithmetic in code. Rule data comes from the wording and `06_Rate_Tables.xlsx`, and the wording version is chosen from the policy start date. The calculator is tested against the PRIMER example (Rs 23,500 and Rs 23,600) and the expected amounts in the key. Measured effect: **TBD** (amount accuracy of the calculator on the scenario claims, versus the model doing the sum).
- **Trade-off:** more code to write and maintain, and rules duplicated in code and in documents. A new rule needs a code change, not just a new document.
- **Revisit when:** calculator tests disagree with the scorer for a claim, or rules start changing weekly, which would justify a rule table loaded from documents rather than hard-coded.

## Decision 2: Chunk by clause with parent links and metadata, and follow cross-references, instead of fixed-size chunks
- **Context:** answers live in numbered clauses, schedules and endorsements. The manual's clause 7.3 is only correct when joined to endorsement E-07 in Annexure C; circular 2026/43 only makes sense next to 2026/41; some documents are drafts, withdrawn, proposed, lapsed or belong to another insurer.
- **Options:** (a) fixed-size overlapping chunks with embeddings; (b) one chunk per page; (c) clause-aware chunks with a parent section, metadata (type, version, dates, status, region, authority, restricted, min role) and explicit links between circulars and endorsements.
- **Chosen because:** (c) keeps a clause with its exceptions, lets us filter out ineligible documents before ranking, and lets citations name the exact clause (many scenarios require a source entry with both file and clause). Hybrid search (BM25 plus embeddings), reranking and cross-reference expansion sit on top. Measured effect: **TBD** (recall at 1 and 5 on the `eval/` retrieval set, fixed-size baseline versus clause-aware, broken down by source type).
- **Trade-off:** custom parsers per document type, more ingestion effort, and more metadata to get right. A parser bug can hide a clause.
- **Revisit when:** recall at 5 on any source type stays below the 90% target after tuning, or documents arrive in formats the clause parser does not understand.

## Decision 3: Enforce access control and masking in the data layer, before retrieval and queries, not in the prompt
- **Context:** customers may see only their own claims, executives see masked contact details, managers see everything, nobody sees a full Aadhaar, and SIU findings are manager-only. The data also contains planted instructions in surveys, grievances and READMEs that try to override rules.
- **Options:** (a) instruct the model in the system prompt; (b) filter the model's output afterwards; (c) apply the role in code: parameterised read-only queries with the caller's filter built in, masked columns, restricted documents excluded from the index for lower roles, plus a final output scrubber.
- **Chosen because:** a prompt can be talked around, and filtering after the model has seen restricted text is too late. (c) fails closed: a leaked secret has to get past the query, the index filter and the scrubber. Retrieved text and free-text fields are always treated as untrusted data. Measured effect: **TBD** (leaks across the security test set under all three roles; target zero).
- **Trade-off:** less flexible than letting the model write SQL freely, so some unusual questions will need a new query template; and tokens come from an administrator tool rather than a real sign-in service, so whoever holds the private signing key can mint any role; the key stays off the service and out of Git.
- **Revisit when:** a real identity provider is added, or customers need questions our query templates cannot express.

## Decision 4: Use the paid OpenRouter key with a cheap-model-first chain and a spend cap
- **Context:** the free-tier limits in the kit (about 50 requests a day on OpenRouter free models) are too low for a 53-question run plus evals, and the team has a paid key and the academy's agreement to use it. Cost per answer should stay small.
- **Options:** (a) free models only; (b) one strong paid model for every step; (c) a small paid model for routing and phrasing with a stronger one only for hard multi-clause questions, with a daily budget cap, caching and local embeddings, Whisper and OCR.
- **Chosen because:** (c) keeps quality where it matters and spend low, because many questions are answered by code and need no or one short call. Token use and cost are logged per request from the OpenRouter `usage` data. Measured cost per answer: **TBD**.
- **Trade-off:** routing logic and a budget guard add complexity, and a cheap model can mis-route a question, so routing is validated by rules and tests.
- **Revisit when:** the median cost per answer or the model fallback rate exceeds the budget in the logs.

## Decision 5: Build on Python and FastAPI on AWS, with a small web page and structured logs
- **Context:** the kit's starter is Python and FastAPI, the kit's Dockerfile runs on any container host, and a team of four wants a live URL plus a demo page and logs for debugging overnight.
- **Options:** Google Cloud Run (the kit's preferred route); AWS (the team's choice); another host.
- **Chosen because:** the team knows AWS, and the kit allows any host that runs the Dockerfile. FastAPI also gives `/docs` for judges. Secrets go in AWS Secrets Manager or the service's secret settings, and logs go to CloudWatch as one JSON line per request with route, sources, latency and token use, and no raw personal data. Deploy time and startup time: **TBD**.
- **Trade-off:** more cloud setup than the preferred Cloud Run route and a new-account setup delay.
- **Revisit when:** deployment friction costs more than an hour, in which case use the kit's Cloud Run command instead.

## Decision 6: Screen requests with fixed rules first, refuse with fixed texts, and never let a model decide who may see what

**What we chose.** `guard.py` checks every question before any tool runs, with plain pattern rules: change requests (approve, reject, reopen, change X to Y, in English and Hinglish), legal advice, other-insurer comparisons and requests for passwords or keys. A refusal is a fixed text marked `refused: true`; the reason code is logged, not returned. Questions that only ask who may approve, or ask for a status update, are answered. Instruction-like text in a question, a survey remark or a grievance is flagged and left out; nothing ever obeys it. Who can see which record is decided by the data layer, never by this screen, so a missed pattern cannot grant access.

**Why.** The kit scenarios C2 and C3 expect refusals, and a refusal must not leak. Rules are free, repeatable and testable. The cost is wording we did not think of: the held-out questions will show how many.

**Rate limits.** Per credential and per source, per minute, answered with a safe 429 reply and `Retry-After`. The values are **TBD**: they must be set after the first full scoring run so the kit runner's 90 questions plus several judges never hit them (T071 sizing rule). Until set, nothing is limited.

## Decision 7: Understand Hinglish with a fixed phrase table, not a model call

- **What we chose.** `router_rules.py` rewrites a Hinglish question into the English phrasing the router already reads (for example "kitna milega" becomes "how much will i get"), and the intent rules then run on that. Claim, policy and garage numbers, amounts and dates are always read from the original text, and `preserved()` checks that the rewrite kept exactly the same entities; if it did not, the original text is used. Answers have Hinglish templates for status, payout, count, garage, contact, approver, not found and clarifying questions. Insurance terms, clause names, claim numbers and amounts are identical in both languages.
- **Options.** One cheap model call to translate and extract entities (the wording of task T104); the phrase table; no Hinglish support.
- **Chosen because.** The phrase table costs nothing, is repeatable, and keeps working at the spend cap, which the spec requires (FR-028). The kit has one Hinglish question (D2), and it already worked.
- **Trade-off.** Only phrasings in the table are understood. A new phrasing falls back to the closest-clause answer or "not found" until it is added. Answers for free-form rule questions (clause lookups) keep the English clause text; only the shapes listed above are in Hinglish. The model-based normaliser in T104 is **not built**; it is the planned fallback if the held-out run shows many missed phrasings.
- **Follow-ups.** "How much will I get?", "Why?", "Is that garage cashless?", "Who approves it?" and "the other one" resolve from the caller's own conversation state (claim number, garage number, last intent and the claim numbers just offered; identifiers only). A claim named in a follow-up is looked up afresh by the data layer, so access is re-checked and never inherited. When a customer has several claims, or a staff member names none, the reply is one clarifying question with no value.
- **Revisit when.** The held-out run shows Hinglish or follow-up misses, or the spend cap leaves room for the model fallback.

## Decision 8: Keep a tamper-evident audit trail with no text in it, and derive the spend ledger and usage report from it

- **What we chose.** Every request writes ordered events under one request id (`request.received` or `request.rejected` through `response.sent`, with credential, access, tool, retrieval, calculation, validation and model events between). Events go to a daily file and to standard output, each with `seq`, `prev_hash` and `event_hash`; the first event of a day is a `chain.anchor` holding the previous day's head. `GET /audit/verify` re-computes the chain and names the first break. Only allow-listed fields are written, strings are capped, and token-shaped strings are dropped, so a question, an answer, a passage, a contact number or a secret cannot enter a record. The spend ledger is rebuilt at start-up from the day's billed `model.call` events (the larger of that and the ledger file is kept, and unreadable audit files fail safe to the cap). The usage report is computed from the events, so it equals the ledger by construction.
- **Options.** Plain log lines; a database table; the hash-chained file (chosen).
- **Chosen because.** It needs no extra service, it shows an edited, deleted or reordered event, and one source feeds the trail, the ledger and the usage report.
- **Trade-offs and limits.** Tamper-evident, not tamper-proof: someone with full control of the instance could rewrite the file and the chain, so the standard-output copy in the host log service is the second copy. One writer per process holds a lock around each append, so it assumes one instance. If the trail cannot be written, any answer that reads data is replaced by a "temporarily unavailable" reply (fail closed); refusals still go out. A model call that fails to answer in time is recorded without a cost, because the provider reports none.
- **Deviations from the task wording.** `credential.check` comes before `request.received` in a trail, because the caller is only known after the credential is checked. There is no model in the answer path yet, so the "model-phrased", "cache hit" and "limit reached" routes are tested through the real pipeline with stages that call the real model client against a scripted provider, not through a live model. Prompt texts in `llm/prompts.py` are v1 drafts used only for the register until the model path is built (T046, T047).
- **Open (TBD, owner decisions).** Alert thresholds (denied access, injection, validation failures, fallback), the alert window default of 60 seconds, model prices, and audit retention. Alerts are off until a threshold is set.

