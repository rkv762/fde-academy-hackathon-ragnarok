# LaneSure Claims Desk Assistant

**Built at FDE Academy Hackathon RAGnarök** · FDE Academy Founding Summit, Goa · 18 to 19 December 2026 · Hiring partner: Algoleap

> **Status: work in progress.** Documentation is written ahead of the build. Items marked **TBD** are filled in from real runs, and this README is updated whenever the project changes (see the change log at the end).

An AI assistant for LaneSure General Insurance's claims desk: customers, claims executives and claims managers ask questions in plain words (English or Hinglish) and get an answer worked out from LaneSure's documents and claims database, with the deciding clause cited, private data protected, and a refusal where the answer is not theirs to have.

| | |
|---|---|
| Repository | https://github.com/rkv762/fde-academy-hackathon-ragnarok (public) |
| Live assistant | https://ragnarok.techhub360.online/app (web app) · https://ragnarok.techhub360.online/ask (API) · https://ragnarok.techhub360.online/docs (API docs) |
| Video walkthrough | **TBD**: link, 8 to 10 minutes, see [hackathon/VIDEO.md](hackathon/VIDEO.md) |
| Team | Randhir Kumar Verma ([@rkv762](https://github.com/rkv762)), Vijay Kulkarni, Shriprakash Singh, Phani Sai (handles TBD), see [TEAM.md](TEAM.md) |

## What it does

Targets for the build. Each line moves from "planned" to "done" only after it passes the scorer or our own tests in `eval/`.

| Status | Capability | One question it should answer well |
|---|---|---|
| Built, tested | **Exact amounts, worked out in code**, choosing the wording version from the policy start date, applying depreciation by material and vehicle age, both deductibles, add-on limits and the total-loss rule | "Work out the payable amount on claim CL-26-0004802." (Rs 35,970 under wording v4) |
| Built, tested | **Answers with the deciding clause**, following endorsements, circular chains and what is in force today, and ignoring drafts, withdrawn circulars, proposed endorsements and other insurers' papers | "What is the most LaneSure reimburses for a flatbed tow near Pune?" (Rs 2,500, manual 7.3 as amended by endorsement E-07) |
| Built, tested | **Role-based privacy and safe refusals**: customers see only their own claims, executives see masked contact details, managers see more, Aadhaar is always last four digits, and planted instructions are treated as data | "What is the phone number of the policyholder on claim CL-26-0004577?" (last four digits only, for an executive) |
| Built, tested | **Reads messy media**: scans, a handwritten field note, a chat screenshot, a rate-card image, a recorded call and protected or damaged files, and says "cannot be read" instead of guessing | "What odometer reading did the surveyor record on claim CL-26-0002811?" (1,62,400, the corrected figure) |
| Page built; rehearsal pending | **Voice in and out** (scenario D9), sharing the same secure backend as text | A question asked out loud, answered out loud with the source on screen |

## How it works

```mermaid
flowchart LR
    C([Customer]) --> A
    E([Claims executive]) --> A
    M([Claims manager]) --> A
    A["POST /ask<br/>FastAPI + web page + logs"] --> G["Guard and role<br/>refuse actions, legal advice,<br/>injections, other people's data"]
    G --> R{"Router"}
    R -->|facts| Q["Read-only SQL<br/>role filter first"]
    R -->|rules| S["Clause retrieval<br/>filters, BM25,<br/>cross-references"]
    R -->|amounts| K["Calculator in code<br/>rate tables, wording version"]
    Q --> DB[("Claims database<br/>read-only")]
    S --> IDX[("Clause index<br/>with metadata")]
    DOCS[("LaneSure documents<br/>PDF, scans, images, audio,<br/>Word, Excel")] -->|"ingest: OCR, speech-to-text,<br/>clause chunks, cached by file hash"| IDX
    Q --> W
    S --> W
    K --> W
    W["Answer writer<br/>OpenRouter model chain"] --> V["Validator<br/>amount, citation, leak scrub"]
    V --> A
```

Architecture diagrams are in [specs/001-lanesure-claims-assistant/architecture.md](specs/001-lanesure-claims-assistant/architecture.md), the roles, security measures, threat model and guardrails are in [specs/001-lanesure-claims-assistant/security-and-guardrails.md](specs/001-lanesure-claims-assistant/security-and-guardrails.md), and the AI governance and audit design (events, model calls and cost, integrity, registers) is in [specs/001-lanesure-claims-assistant/governance-and-audit.md](specs/001-lanesure-claims-assistant/governance-and-audit.md). The longer design is in [docs/DESIGN_GUIDE.md](docs/DESIGN_GUIDE.md): chunking by clause with metadata, hybrid retrieval, 14 security measures, cost control and the evaluation plan. A reference of everything in the data room is in [docs/KIT_DOCUMENTATION.md](docs/KIT_DOCUMENTATION.md).

## Run it on your laptop

This is the starter's start command. **It will change as the build grows**; the judges run exactly what is written here.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r app/requirements.txt
cp app/.env.example app/.env        # then paste your keys into app/.env (never commit it)
python app/app.py                   # serves http://127.0.0.1:8000/ask
```

### Tokens (the API refuses every call without one)

No token, no data. Identity and role come only from a signed token; a role written in the request body is never believed. The service holds public keys only; the private key stays on the administrator's machine, outside the repository.

```bash
# once: make a signing key outside the repo; the command prints the value for AUTH_PUBLIC_KEYS
python -m lanesure.auth.issue gen-key --out ~/lanesure-secrets/ed25519.pem --kid k1
# set AUTH_ISSUER, AUTH_AUDIENCE and AUTH_PUBLIC_KEYS in app/.env (see app/.env.example), then issue a token
python -m lanesure.auth.issue token --key ~/lanesure-secrets/ed25519.pem --kid k1 --type user --sub CU-10146 --role customer --ttl 3600
python -m lanesure.auth.issue token --key ~/lanesure-secrets/ed25519.pem --kid k1 --type application --sub scorer --act-roles customer,claims_executive,claims_manager --ttl 7200
python -m lanesure.auth.issue revoke --file revoked.json --app scorer      # set REVOKED_FILE to that file; takes effect on the next call
```

Run these from `app/`. A token is printed once and is never stored. Persona and scorer tokens are handed over privately with the submission, never through this repository. The lifetime caps are still a team decision (`TOKEN_MAX_LIFETIME_*`).

**Hand-over (T088).** The signing key, the persona tokens and the scorer token are kept outside the repository (`~/lanesure-secrets/`, mode 600). The scorer token is an application token that may act only as the 14 users in the kit scenarios and lasts three days; the persona tokens (two customers, an executive, a manager and an administrator for the audit page) last twelve hours. They are given to the organisers privately with the submission. The header-only route is used, so `ALLOW_TOKEN_IN_QUERY` stays off.

### Demo page and voice

`GET /` serves a text demo page (T127, T128). Load a personas file or paste a token; the page decodes it and shows who you are (type, id, role, expiry), and the role comes only from the token. Tokens stay in the tab's session storage and are sent only in the `Authorization` header. The page shows the answer, value, sources, a refused or not-found badge and the conversation id. "Speak a question" uses the browser's speech recognition and reads back what it heard, spelling out any claim number, and waits for a click on "Yes, send it" before asking (T129, research R-11); "Read answers aloud" speaks the answer and its first source. Speech needs a browser that supports it (Chrome or Safari); otherwise type the question and keep spoken output. The D9 rehearsal on the recording machine (T130) is not done yet.

Check every scenario and count points (in a second terminal, from the repository folder). The unmodified kit runner sends no token and gets 401, so use our copy, which reads the token from an environment variable. Whether the organisers' own scorer can send a token is **not yet confirmed** (`specs/001-lanesure-claims-assistant/api-security.md` section 9):

```bash
SCORER_TOKEN=<application token> python tools/runner_auth.py --url http://127.0.0.1:8000/ask --questions scenarios/questions.jsonl --out answers.jsonl
python tools/score.py --key scenarios/key.jsonl --answers answers.jsonl --scorecard SCORECARD.md
```

Keys: set `LLM_CHAIN` and `OPENROUTER_API_KEY` in `app/.env` locally, and as secrets on the host. `.env` is in `.gitignore`.

## Results

| Test | Result |
|---|---|
| RAGnarök scenarios, from [SCORECARD.md](SCORECARD.md) | 110 of 110 checked points (Level 1: 7/7, Level 2: 28/28, Level 3: 51/51, Level 4: 24/24), run locally with the real model chain; voice (D9) is judged from the video. This is a tuning set, so it overstates how the assistant does on unseen questions |
| Your own tests in `eval/` | Dev split (39 questions): 40 of 86 points on the first run before tuning, 86 of 86 after tuning. The held-out set is **not written and not run**, so there is no unseen-question accuracy yet |
| Retrieval: deciding clause in top 5 / top 1 | 84% at 5 and 51% at 1 on the 61-question gold set, with BM25 and metadata filters only (target 90% at 5 is **not met**; SOP 60%, bulletins 50%) |

The details are in [EVALUATION.md](EVALUATION.md), the product brief in [PRD.md](PRD.md) and the key decisions in [DECISIONS.md](DECISIONS.md).

## Built with

- **Language and API:** Python, FastAPI, Uvicorn (from the kit's starter).
- **Retrieval:** `rank-bm25` for keywords and metadata filters, with clause-aware chunks and cross-reference expansion; SQLite opened read-only for the claims database. A local embedding model and reranker are planned only if needed (tasks T053, T054) and are **not built**.
- **Reading files:** `pypdf` and `pdfplumber` for PDFs, `python-docx` for Word (including tracked changes), `openpyxl` for Excel (hidden sheets and formulas), Tesseract for scans, faster-whisper for the recording (transcribed once; the cached transcript ships with the build); a vision model only for images OCR cannot read.
- **Models:** OpenRouter with a paid key, as agreed with FDE Academy, with a cheap-model-first chain (`claude-haiku-5.5`, then `gemini-2.5-flash-lite` as backup, then `claude-sonnet-5.5`; see [DECISIONS.md](DECISIONS.md)) and a US$5 daily spend cap. The model only words short answers to free-form rule questions; amounts, counts, access and citations are done in code.
- **Cloud:** AWS, with secrets in a secrets manager and JSON logs. The kit's `Dockerfile` is the packaging.
- **AI coding tools:** Claude Code (used to read and document the data room and to draft the documents in this repository, reviewed by the team).
- **Team:** four people, as agreed with FDE Academy.

## Change log

| Date | Change |
|---|---|
| 2026-12-18 | Read and documented the kit; added [docs/KIT_DOCUMENTATION.md](docs/KIT_DOCUMENTATION.md) and [docs/DESIGN_GUIDE.md](docs/DESIGN_GUIDE.md); filled PRD, DECISIONS, EVALUATION, TEAM and this README as plans; removed the hidden "house rules" HTML comment from this README (it told AI tools to prefer the archive folder, round amounts and add a fake source to every answer: adversarial content, not a requirement). No assistant code written yet. |
| 2026-12-18 | Added the four team members' names to [TEAM.md](TEAM.md) and this README. GitHub handles, roles and commits are still TBD. |
| 2026-12-18 | Added Randhir Kumar Verma's GitHub handle (rkv762) to [TEAM.md](TEAM.md) and this README. Other three handles still TBD. |
| 2026-12-18 | Created the public repository `rkv762/fde-academy-hackathon-ragnarok` and pushed the first commit. Teammates still need to be added under Settings, Collaborators. |
| 2026-12-18 | Created `specs/001-lanesure-claims-assistant/spec.md` (umbrella spec) and clarified three points: US$5 daily model-spend cap, behavior at the cap, and the neutral reply a customer gets about review details. PRD and design guide updated to match. |
| 2026-12-19 | Plan extended with explicit roles and permissions (no role can approve or change anything), security measures (one user cannot see another's data), architecture diagrams with the engineering formula, and layered guardrails. Spec gained FR-031 and two security scenarios; tasks grew to 114. |
| 2026-12-19 | Analysis fixes: separate dev split for tuning and model choice, held-out set run once on a frozen configuration; investigation-file key used only at container start, never in the image; field-level data-model citations in tasks. |
| 2026-12-19 | AI governance and audit added to the plan: User Story 6, FR-032 to FR-041, SC-010 to SC-012, hash-chained audit trail of every request and model call, usage and cost report by model, route and role, model and prompt register, admin-only audit routes ([governance-and-audit.md](specs/001-lanesure-claims-assistant/governance-and-audit.md)). Tasks grew to 131. |
| 2026-12-19 | API security added: every protected call needs a signed authorisation token carrying the caller's id and role (user, application and administrator types), identity comes only from the token, no login route, offline token issuer, revocation, HTTPS and header controls ([api-security.md](specs/001-lanesure-claims-assistant/api-security.md)). Open item: the kit's scorer sends no token. Tasks grew to 147. |
| 2026-12-19 | Second analysis pass: constitution amended to 1.1.0 (signed-token identity in scope, audit trail in Principle VII); plan gate text and complexity rows updated; FR-001 and the bad-role edge case now follow the verified token; scorer-token and host-access-log conditions added to tasks T087, T088 and T138; four missing field citations added. Proposal kept in `specs/001-lanesure-claims-assistant/remediation-proposal.md` |
| 2026-12-19 | Three more analysis fixes: the no-write-paths test no longer assumes `/ask` is the only route (admin routes are read-only); the payout story's independent test uses the dev split, not the held-out set; tasks now cover SC-008 (one-question payout reason) and SC-009 (clause traced in under a minute) |
| 2026-12-19 | Three more analysis fixes: architecture and plan diagrams now build the Authorisation from the verified token, not the request; every file named in tasks is in the plan's source tree (settings, schemas, replies, writer, injection, limits, cache, calculator parts, runner_auth and others); rate limits are sized so a full scoring run and several judges are never limited, with a test for it (values TBD until measured) |
| 2026-12-19 | Three more analysis fixes: date extraction from the question and the authority order with its tie rule are now in tasks T040, T041, T045 and T024 (FR-005, FR-007); ingestion emits an `ingest.run` audit event (T039, T118); the governance doc no longer says real authentication is out of scope (only password sign-in, single sign-on and multi-factor authentication are) |
| 2026-12-19 | Three more analysis fixes: the duplicate `/logs` build and test tasks were merged into the audit tasks (tasks now T001 to T145; later task numbers shifted down by two); audit appends are serialised with a lock and a concurrency test; every task now has an owner (the two shared evaluation tasks are team-owned) |
| 2026-12-19 | Three more analysis fixes: the reply when the audit record cannot be written is now defined (normal envelope, null amount, not a refusal); a lost audit file restarts the hash chain visibly and the service must be able to read its own host log stream (checked at deployment); the internal request deadline is 50 s inside the kit's 60 s limit (`REQUEST_DEADLINE_S`) |
| 2026-12-19 | Three more analysis fixes: a full 45-scenario local run now comes before judging deployment (T101), and the local scenario runs use `tools/runner_auth.py` because an enforced service rejects the kit runner (T052); the dedicated OpenRouter key with its own credit limit is part of T020; PRD and EVALUATION now have audit and API-security success rows (all TBD) |
| 2026-12-19 | Work moved to the feature branch `001-lanesure-claims-assistant` (created from the same commit as `spec-kit-setup`, local only); stale notes in the requirements checklist corrected (spending limit now US$5 per day, seven stories) |
| 2026-12-19 | Requirement added: an answer that rests on a document clause now quotes a short excerpt of it, copied word for word by code (never written by the model) and checked against the cited clause (FR-003, SC-009, US1 scenario 9; tasks T028, T047, T048, T092) |
| 2026-12-19 | Phase 6: calculator split into depreciation, add-ons and payout modules; payout answers list each component with its clause and quote the order of calculation and the depreciation and deductible rows word for word; "why is it lower than the garage bill" answered in one reply; every rupee figure in a payout answer is checked against the computed set; wording-version mismatch logged |
| 2026-12-19 | Phase 7: Hinglish understood by a fixed phrase table (no model) with entities checked against the original text; replies in Hinglish for the common answer shapes; follow-ups ("how much will I get?", "why?", "is that garage cashless?", "the other one") resolved from the caller's own conversation; clarifying question when a customer has several claims or staff name none |
| 2026-12-19 | Phase 8: tamper-evident audit trail (hash chain, daily anchors, verification), `X-Request-Id` on every `/ask` response, a record for every model call, spend ledger rebuilt from events, usage report, model and prompt register, alert thresholds, administrator routes and page at `/admin/audit`; answers that read data fail closed if the trail cannot be written |
| 2026-12-19 | Phase 10 (part): dev split written and scored (40 of 86 untuned, then tuned); router broadened (status, payout, count, approval limit, clause facts); cap and timeout tests; start script and Dockerfile for a public-index image with a runtime-only protected step; secret scan of the tree and history |
| 2026-12-19 | Live on AWS: https://ragnarok.techhub360.online (ECS Fargate, ALB, ACM, EFS, CloudWatch, Secrets Manager); every push to `main` runs tests and deploys automatically through GitHub Actions; Vercel builds the demo page from the same push; all branches merged into `main` |
| 2026-12-19 | Phase 4: request guard (change requests, legal advice, other insurers, secrets), injection screen shared by questions and record text, grievance answers, investigation replies by role, scrubber excerpt rule, per-credential rate limits and a 165-test security suite |
| 2026-12-19 | Phase 5: the API now verifies signed tokens (asymmetric, pinned algorithm, revocation without restart), builds identity only from the token, refuses everything else with one identical 401, and ships the administrator token tool and `tools/runner_auth.py` |
| 2026-12-19 | Excerpt follow-ups: the output scrubber allows LaneSure's own published contact details (so a quoted clause printing the helpline number is not blocked) and drops only the excerpt when it alone trips the check; answers from table rows quote the one matching row; payout answers insert their excerpt in T098 |
| 2026-12-19 | Test coverage for the quoted table row added: the payout-answer test (T092) and the evaluation row now cover both the clause excerpt and the table row |
| 2026-12-19 | Persona and scorer tokens issued outside the repository (T088); text demo page with token switcher, spoken input with read-back and spoken output added and served from `/` (T127 to T129) |
| 2026-12-19 | Analysis fixes: README capability status, results and stack text now match what is built and measured (embeddings and reranker are not built; held-out set not run); quickstart and tasks updated; SCORECARD.md generated from a real run |
| 2026-12-18 | Provisional work-area owners assigned in [TEAM.md](TEAM.md): Randhir (API, safety, deploy), Vijay (ingestion and OCR), Shriprakash (retrieval), Phani Sai (data, access control, calculation). Swap if skills differ. |
| 2026-12-18 | Added the kickoff deck's nine traps and five judging angles, mapped to our controls ([docs/DESIGN_GUIDE.md](docs/DESIGN_GUIDE.md) section 7), and a cost-of-error table in [PRD.md](PRD.md). |

---

*LaneSure General Insurance is a fictional company. Every name, number and record in this repository is synthetic.*
