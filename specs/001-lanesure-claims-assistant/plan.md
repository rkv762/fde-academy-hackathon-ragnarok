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

Voice (scenario D9) is handled **in the browser** (speech in and out on the demo page) over the same text endpoint, so it adds no server speech cost and cannot bypass any access check. Everything the spec requires of OCR and audio is done **once, at ingestion**, with results cached by file hash.

Retrieval is built **in measured stages** (Principle VI): BM25 plus metadata filters first, then embeddings, then a reranker; each stage is kept only if recall on the gold set improves.

## Technical Context

**Language/Version**: Python 3.12 (matches the kit's container image; the laptop has 3.13, tests must also pass on 3.12)

**Primary Dependencies**:
- API and page: FastAPI, Uvicorn, Pydantic.
- Reading files: `pypdf` (and `pdfplumber` for tables), `python-docx` (tracked changes read from the XML), `openpyxl` (hidden sheets, formulas), Tesseract (already in the kit image), `faster-whisper` for the recording, a vision-capable model only as a fallback for images OCR cannot read.
- Retrieval: `rank-bm25`; a small local embedding model and a small local reranker run through an ONNX runtime library (no GPU, no heavy framework) **only if** the staged evaluation shows they help.
- Models: OpenAI-compatible client against OpenRouter (paid key), configured through `LLM_CHAIN`; no model IDs are hard-coded.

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
| VI. Measured, not assumed | Figures only from real runs; staged retrieval changes; held-out set not used for tuning | **Pass** | Staged retrieval with per-stage recall; held-out set kept in a separate file never read by tuning scripts; all unmeasured numbers stay TBD. |
| VII. Cheap, bounded, observable | Cheap-first chain, spend cap, cache, local OCR and speech, one log line per request | **Pass** | Budget guard, request cache, deterministic paths, local ingestion, structured redacted logs (see research R-06, R-07). |
| VIII. Simplicity and scope discipline | Smallest thing that passes; no GraphRAG, fine-tuning, multi-agent | **Pass with tracked complexity** | One process, one endpoint, no vector database, no agent framework. Items that add weight are listed in Complexity Tracking and are conditional on measurement. |

**Post-design re-check (after Phase 1)**: all eight still pass; the designed contracts add no write path, no new external service and no second endpoint beyond `/health`, the demo page and the admin log view.

## Project Structure

### Documentation (this feature)

```text
specs/001-lanesure-claims-assistant/
├── spec.md
├── plan.md              # this file
├── research.md          # Phase 0: decisions, rationale, alternatives, open checks
├── data-model.md        # Phase 1: entities, metadata schema, state, ledger, log record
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
│   ├── api.py                # POST /ask, GET /health, GET /logs (admin), serves the page
│   ├── pipeline.py           # guard -> route -> authorise -> fetch -> write -> validate
│   ├── guard.py              # request validation, injection and intent screens, refusal replies
│   ├── router.py             # rules first, cheap model for the rest; Hinglish normalisation
│   ├── state.py              # conversation state, access re-check on resource change
│   ├── security/
│   │   ├── access.py         # role policy, Authorisation object, record predicates
│   │   ├── masking.py        # phone, email, Aadhaar masking; output scrubber; secret patterns
│   │   └── sql.py            # read-only connection, whitelisted templates only
│   ├── tools/
│   │   ├── claims.py         # claim, policy, payments, grievances lookups
│   │   ├── garages.py        # garage status by date from register plus bulletins
│   │   └── authority.py      # approval authority by payable amount
│   ├── calc/
│   │   ├── wording.py        # wording version from policy start date
│   │   ├── payout.py         # payable amount, total loss, add-ons, consumables cap
│   │   └── tables.py         # structured rate, depreciation, labour, towing tables
│   ├── ingest/
│   │   ├── run.py            # builds .index/ from data/documents
│   │   ├── pdf.py  docx.py  xlsx.py  csvmd.py  ocr.py  audio.py
│   │   ├── chunk.py          # clause-aware chunks with parent links
│   │   └── metadata.py       # type, version, dates, status, authority, restricted, min_role
│   ├── retrieval/
│   │   ├── index.py          # BM25, optional embeddings, metadata filter before ranking
│   │   ├── rerank.py         # optional, added only if measured better
│   │   └── expand.py         # cross-reference and circular-chain following
│   ├── llm/
│   │   ├── client.py         # chain with fallback, timeouts, usage capture
│   │   ├── budget.py         # US$5/day ledger and cap behavior
│   │   └── prompts.py        # fixed prompts; retrieved text only in a quoted data slot
│   ├── validate.py           # amount, citation and leak checks
│   └── logging.py            # one redacted JSON line per request
└── web/
    └── index.html            # demo page: role and user pickers, answer, sources, voice, log view link

tests/
├── unit/                     # calculator, wording choice, masking, SQL whitelist
├── security/                 # three roles x leak targets; injection cases
├── retrieval/                # gold-set recall at 1 and 5 by source type
└── api/                      # contract tests against the running app

eval/
├── questions.jsonl           # held-out questions in the kit's format
├── key.jsonl
└── retrieval_gold.jsonl
```

**Structure Decision**: a single Python service (Option 1 style) with a static page, because there is one endpoint, one deployable and four people working in parallel along the module boundaries in `contracts/internal-interfaces.md`. No separate frontend project and no database server.

## Complexity Tracking

> Fill only where the constitution's simplicity principle (VIII) is stretched.

| Item | Why needed | Simpler alternative and why it is kept as a fallback only |
|---|---|---|
| Local embeddings and reranker | Reworded and Hinglish questions miss exact keywords; the held-out set is reworded on purpose | BM25 plus metadata filters alone. It is built **first**; embeddings and reranker are added only if recall at 5 stays under the 90% target, one change at a time. |
| Audio transcription at ingestion | The helpline recording holds a scored fact (complaint date) | Skipping it would lose the scenario; done once, cached by file hash, local, no spend. |
| Vision-model fallback for images | The rate-card table image and the handwritten note defeat plain OCR at low resolution | Higher-resolution OCR first; the vision call is made at ingestion only, once per file, and its output is cached. |
| Two stores (read-only claims database and writable ledger file) | The spend cap must survive restarts | Keeping the ledger in memory would reset the cap on every restart; the ledger is a separate tiny file, never the claims data. |
