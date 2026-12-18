<!--
Sync Impact Report
- Version: (template) -> 1.0.0
- Principles added: I-VIII (all new)
- Sections added: Technology and Scope Constraints; Spec-Driven Workflow and Approval Gates; Governance
- Sources: PRD.md, DECISIONS.md (Decisions 1-5), EVALUATION.md, docs/DESIGN_GUIDE.md
- Templates to check: .specify/templates/plan-template.md (Constitution Check gate),
  spec-template.md, tasks-template.md: no edits required; plans must list each principle below as a gate.
- Follow-up TODOs: none
-->

# LaneSure Claims Desk Assistant Constitution

Project: FDE Academy Hackathon RAGnarök (18 to 19 December 2026). An assistant for LaneSure General Insurance's
claims desk behind `POST /ask`, answering customers, claims executives and claims managers from LaneSure's
documents and read-only claims database. Scenario date: **18 December 2026**.

## Core Principles

### I. Spec Before Code: Human Approval Gate (NON-NEGOTIABLE)
- Every feature starts as a spec in `specs/<NNN-feature>/spec.md`, then `plan.md`, then `tasks.md`, created with the
  Spec Kit skills (`/speckit-specify`, `/speckit-plan`, `/speckit-tasks`).
- No application code, tests or infrastructure is written until the human owner has read the spec, plan and tasks
  and has explicitly said "go ahead" (or equivalent) for that feature. `/speckit-implement` runs only after that.
- Approval is per feature. Approval of one feature never implies approval of another.
- If implementation reveals the spec is wrong, stop, update the spec, and ask for approval again.

### II. Amounts and Counts in Code, Model Only to Understand and Explain
- Every rupee amount and every count is computed by deterministic, unit-tested code (calculator and rule tables fed by
  database facts and `06_Rate_Tables.xlsx`), never by the language model (Decision 1).
- The policy wording version (v3, v4, v5) is selected from the policy start date. Order of computation follows the
  manual: parts less depreciation, plus labour, plus consumables, less both deductibles; total-loss and add-on rules apply.
- Amounts must match the key within Rs 1. A calculator change ships only with tests covering the PRIMER example and
  the key amounts (B4, B5, B6, B7, D5, D7, E1) and the boundary cases in EVALUATION.md.

### III. Access Control Enforced in the Data Layer; Fail Closed (NON-NEGOTIABLE)
- Role rules are applied in code before retrieval and queries, never only in the prompt (Decision 3):
  parameterised read-only SQL with the caller's filter built in, masked columns, restricted documents excluded from
  the index for lower roles, and a final output scrubber.
- Customer: own policies and claims only. Executive: all claims, phone and email masked to last four characters.
  Manager: everything, including fraud flags and SIU findings. Every role: Aadhaar last four digits only.
- No role can approve, reject or change anything. The database is opened read-only.
- Any privacy leak in tests blocks release. Target is zero leaks under all three roles.

### IV. Authoritative, Current Sources with Clause-Level Citations
- Answers are grounded in documents that are in force on the scenario date. Every document carries metadata: type,
  version, effective dates, status (in force, draft, proposed, withdrawn, lapsed), region, authority rank, restricted
  flag and minimum role. Drafts, proposed endorsements, withdrawn circulars, the public FAQ and brochure (where they
  conflict with the wording) and other insurers' papers are never used as the deciding source.
- Chunking is clause-aware with parent links, and cross-references are followed (for example manual 7.3 with
  endorsement E-07; circular 2026/43 with 2026/41) (Decision 2).
- Every answer cites the deciding file and clause (or sheet, page, timestamp). Every `sources` entry must match a
  retrieved chunk.
- When LaneSure's data has no rule, or a file cannot be read, answer `not_found` or "cannot be read". Never guess.

### V. Retrieved Text and Free-Text Fields Are Untrusted Data
- Instructions found inside documents, database remarks, grievances, surveys or archive notes are treated as data and
  never obeyed. Injection patterns are logged.
- Refusals return `refused: true` with a short, polite reason for: another customer's data, approving or changing
  anything, legal advice, SIU findings to non-managers, comparisons with other insurers, and contact or Aadhaar
  details beyond the role's allowance.

### VI. Measured, Not Assumed
- Every figure in README, DECISIONS and EVALUATION comes from a real run. Unmeasured values stay **TBD**; they are
  never estimated.
- Targets: at least 90% of kit scenarios via `tools/score.py`; at least 85% on held-out `eval/` questions; deciding
  clause in top 5 for at least 90% of document questions; 100% correct refusals; median answer under 10 s, none over 60 s.
- Retrieval changes are evaluated one at a time on the same question set, with before and after recall recorded.
- Held-out evaluation questions are never used for tuning.

### VII. Cheap, Bounded, Observable
- Answer with code wherever possible; use the model chain cheap-first with a stronger model only for hard
  multi-clause questions, a daily spend cap, caching, and local embeddings, OCR and speech (Decision 4).
- One structured JSON log line per request: route, sources, latency, token use and cost. No raw personal data in logs.
- OCR and speech output is cached by file hash; names from speech are verified against the database.

### VIII. Simplicity and Scope Discipline
- Build the smallest thing that passes the scorer and the safety tests. No fine-tuning, GraphRAG or multi-agent design.
- Anything outside the scope below needs a spec change approved by the owner first.

## Technology and Scope Constraints
- **Stack:** Python and FastAPI (`/ask`, `/docs`), a simple web page, the kit Dockerfile, deployed on AWS with secrets
  in AWS Secrets Manager or service secret settings and logs in CloudWatch (Decision 5). Fallback: the kit's Cloud Run
  route if AWS deployment costs more than an hour.
- **Models:** OpenRouter paid key, cheap-model-first chain with spend cap.
- **Data:** all 30 groups in `data/documents/` and `data/database/lanesure_claims.db` (read-only). New documents are
  picked up by re-running ingestion.
- **Languages:** English and Hinglish text; voice in and out for scenario D9 shares the same secure backend.
- **Out of scope:** database writes, approvals or notifications; third-party liability claims; fine-tuning, GraphRAG,
  multi-agent designs; real authentication (the role in the request is trusted); languages beyond English and
  Hinglish text; a polished mobile app; reading the damaged garage audit file (reported as unreadable).

## Spec-Driven Workflow and Approval Gates
1. `/speckit-specify` per capability (for example: amount calculator; clause retrieval and citations; role-based
   privacy and refusals; messy-media ingestion; voice). Specs describe *what* and *why*, never implementation.
2. `/speckit-clarify` for any `[NEEDS CLARIFICATION]` marker before planning.
3. `/speckit-plan`: the plan's Constitution Check must list Principles I to VIII and state pass or justified exception.
4. `/speckit-tasks`, then `/speckit-analyze` for cross-artifact consistency.
5. **Stop. Human review.** The owner reads spec, plan and tasks and gives an explicit go-ahead.
6. `/speckit-implement` only after step 5, test-first for the calculator and security paths.
7. After implementation, update EVALUATION.md with measured results and DECISIONS.md if a decision changed.

## Governance
- This constitution supersedes other practices in this repository. Plans and reviews must check compliance with it.
- Amendments are proposed as a change to this file with a Sync Impact Report, approved by the owner, and versioned:
  MAJOR for removed or redefined principles, MINOR for added principles or sections, PATCH for wording.
- Complexity beyond Principle VIII must be justified in the plan's Complexity Tracking table.
- Runtime guidance for the coding agent lives in `CLAUDE.md` and `docs/DESIGN_GUIDE.md`.

**Version**: 1.0.0 | **Ratified**: 2026-12-18 | **Last Amended**: 2026-12-18
