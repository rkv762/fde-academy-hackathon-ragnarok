# Who built what (team of four)

The team has four members (agreed with FDE Academy). **The roles below are a provisional auto-assignment** made by Claude on 2026-12-18 without knowing each person's skills: swap them freely and update this file. GitHub handles (except Randhir's) and key commits are **TBD**; fill them from `git log` as work lands.

| Person | GitHub handle | What they built | Key commits |
|---|---|---|---|
| Randhir Kumar Verma | [rkv762](https://github.com/rkv762) | Assigned (lead): API, safety and deploy. Built so far: kit review and documentation (`docs/`, PRD, DECISIONS, EVALUATION, README, TEAM) | TBD |
| Vijay Kulkarni | TBD | Assigned: ingestion and OCR | TBD |
| Shriprakash Singh | TBD | Assigned: retrieval and retrieval evals | TBD |
| Phani Sai | TBD | Assigned: data, access control and calculation | TBD |

## Work areas (provisional owners)

| Area | What it covers | Owner | Done when |
|---|---|---|---|
| API, safety and deploy | FastAPI `POST /ask`, request guard (refusals, injection handling), answer validators and citation check, web page and logs, AWS deployment, secrets off Git, backup model, README run command, demo video, scorecard | Randhir Kumar Verma | Live URL answers the kit scorer; keys not in Git; fallback model works |
| Ingestion and OCR | Parsers for every file type (PDF, scans, images, audio, Word with tracked changes, Excel with hidden sheets), OCR and speech cache by file hash, clause-level chunks and metadata (type, version, dates, status, authority, restricted), damaged and protected files reported as "cannot read" | Vijay Kulkarni | Every data-room file ingested or explicitly flagged; chunk metadata checked against the document inventory |
| Retrieval | Hybrid index (BM25 plus embeddings), metadata filters applied before ranking, rerank, cross-reference and circular-chain following, wording-version selection from policy start date, `eval/retrieval.jsonl` and recall at 1 and 5 by source type | Shriprakash Singh | Recall at 5 meets the PRD target on the gold set |
| Data, access control and calculation | Read-only SQL templates with the role filter built in, masking (phone, email, Aadhaar), restricted-document access (SIU manager-only), payout calculator and its unit tests, approval authority, labour rates, garage status by date | Phani Sai | Calculator matches all key amounts; zero leaks in the security tests under all three roles |

**Shared:** the `eval/` question set (each owner writes questions for their area), prompt-injection tests, voice scenario D9 (start with Randhir for the endpoint and Phani for the backend lookup once text works) and the final integration run on the live URL.

Update this table whenever ownership changes, and record real commits in the last column.
