# Implementation Plan: Role Workspaces

**Branch**: `002-role-workspaces` | **Date**: 2026-12-19 | **Spec**: [spec.md](./spec.md) | **UX**: [ux.md](./ux.md)

**Status**: Draft for owner review. Nothing in this plan is built or approved.

## Summary

Replace the single shared page with four role workspaces (customer, executive, manager, administrator) inside one app shell, built as static HTML, CSS and JavaScript served by the existing FastAPI service, backed by a small set of new **read-only view endpoints** (claim lists, claim detail, summaries) and **account-management endpoints** (administrator only). Every screen figure is computed by the code that already answers questions; every request goes through the existing credential check, data-layer access control, scrubber and audit trail.

## Technical Context

- **Backend**: Python 3.12, FastAPI (existing). New packages `app/lanesure/views/` and `app/lanesure/accounts/`.
- **Frontend**: plain HTML, CSS (variables) and browser-native ES modules. **No build step, no framework, no third-party scripts, fonts or icon fonts** (NFR-003). One stylesheet set shared by all workspaces; one dictionary per language.
- **Storage**: claims database unchanged and read-only. Accounts move from a read-only secret file to a **writable, persistent account store** on the EFS volume (seeded once from the existing secret); sessions are ended through the existing revocation file plus a per-account "sessions valid after" time.
- **Testing**: pytest for the new endpoints (role matrix, equality with the assistant, counts against the database, account lifecycle, no secrets in logs), static checks for the UI (no approve/reject controls, language parity, content security policy, no persistent storage of credentials), and a scripted manual UAT in the built-in browser with screenshots at 360, 768 and 1280 pixels in light and dark.
- **Target**: the existing AWS service (ECS Fargate, ALB, EFS); the Vercel copy stays a protected mirror.
- **Constraints**: no new language-model calls (FR-028); responses paged with a hard maximum; every new route needs a signed user-type or administrator-type token.
- **Unknowns**: response-time targets (NFR-001, NFR-002) and the password policy values are owner decisions; both stay TBD until confirmed and measured.

## Constitution Check

| Principle | Status | Note |
|---|---|---|
| I. Spec before code | Gate | This plan and the tasks must be approved by the owner before any code or tests are written. |
| II. Amounts in code | Pass | Screens call the calculator; no amount is computed in the browser. A single function produces the payout breakdown for both the assistant and the screen so they cannot differ (FR-008). |
| III. Access in the data layer, fail closed | Pass, with one amendment | Read-only views use the existing whitelisted, role-scoped query templates and field allow-lists per role. **Amendment needed**: account management writes to the account store; the constitution's "no role can change anything" and "out of scope: database writes" must be amended to say they cover the claims database and claim records, and that password sign-in is in scope (the owner enabled it on 19 Dec 2026). Proposed constitution v1.2.0. |
| IV. Sources with clause citations | Pass | Payout lines carry clause references that open the clause text through the existing `/source` route. |
| V. Untrusted text | Pass | Free text is rendered with `textContent` only; no HTML from records or answers is ever injected. |
| VI. Measured, not assumed | Pass | Response times, usability results and counts-equal-database checks are measured and recorded, numbers whatever they are. |
| VII. Cheap, bounded, observable | Pass | No model cost added; every view request and account action is an audit event without text or personal data. |
| VIII. Simplicity and scope | Gate | Six user stories is a large scope; the owner approves it in this spec. Delivery is ordered so the product is useful after each phase. |

**Result**: no unjustified violation. Two approvals are required from the owner: the scope in Principle VIII and the amendment to Principle III and the scope list.

## Architecture

```
Browser (static app: shell, router, i18n, views)
   │  Authorization: Bearer <session token>      (kept in tab memory only)
   ▼
FastAPI
   ├─ credential check (existing) ── user/administrator token required, application tokens refused
   ├─ account check (new)          ── account enabled, token issued after "sessions valid after"
   ├─ /view/*  read-only           ── views/ → ClaimTools (existing scoped SQL) + calc.payout + tools.authority
   ├─ /admin/accounts*  write      ── accounts/ store (administrator only, rate limited, audited)
   ├─ /ask, /source (existing)     ── assistant panel and clause text
   └─ audit trail (existing)       ── new event types: view.read, account.action
```

- **One breakdown function.** `calc/payout.py` already returns the lines; a new `views/payout_view.py` turns that result into the structure used by both the assistant's text (writer) and the screen. A test compares the two for every kit and dev-split payout.
- **Field allow-lists per role.** Each view serializer lists exactly which fields a role may receive; anything else is not copied. Tests assert the exact key set per role, so a new column can never leak by accident.
- **Server-side paging and filtering.** All filters map to whitelisted query templates with bound parameters; sort columns come from a fixed list; page size is capped.
- **Neutral not-available.** The view layer returns the same 404 body for "not found" and "not yours" (FR-011), as `/source` already does.
- **Restricted content for managers only.** Fraud flag and investigation findings come from the restricted part of the index and the restricted column, included only when the authorisation allows it, and run through the output scrubber.
- **Assistant in context.** The panel calls the existing `/ask` with the claim's conversation id and an optional `context.claim_no`; the server treats it as a hint, re-checks access through the data layer, and ignores it if the caller may not see the claim.
- **Account store.** A JSON file on EFS written atomically under a lock, scrypt hashes only, with created, status, must-change and last-sign-in fields. Disabling an account or ending sessions sets a "sessions valid after" time checked on every request, so existing tokens stop working immediately. The five existing accounts are imported once.
- **Frontend routing.** Hash routes (`#/claims/CL-26-0001231`) keep claim numbers out of server logs and proxies. A small router maps routes to views and to the role's allowed set; the server is the real gate.
- **Security headers.** The content security policy tightens to own-origin scripts and styles with no inline styles or scripts; the pages are served with `no-store`.

## Project Structure

```text
specs/002-role-workspaces/   spec.md  ux.md  plan.md  data-model.md  contracts/views-api.md  tasks.md

app/lanesure/
├── views/
│   ├── claims.py          list, filters, paging, detail composition per role
│   ├── payout_view.py     the one payout breakdown used by assistant and screens
│   ├── summary.py         counts by status/city, referred by age, waiting list
│   └── serializers.py     per-role field allow-lists
├── accounts/
│   ├── store.py           writable account store, atomic writes, lock
│   ├── service.py         create, disable, reset, change password, end sessions, policy
│   └── policy.py          password rules (values from settings once the owner confirms)
├── security/sql.py        new whitelisted read-only templates (list, count, referred, summary)
└── api.py                 /view/*, /admin/accounts*, static asset route, CSP

app/web/
├── index.html             app shell
├── css/                   tokens.css  base.css  layout.css  components.css  themes.css
├── js/
│   ├── main.js  router.js  api.js  auth.js  i18n.js  format.js  state.js
│   ├── ui/                shell, nav, table, cards, chips, timeline, dialog, toast, skeleton, assistant panel
│   ├── views/customer/    my-claims, claim-detail
│   ├── views/staff/       queue, claim-detail (shared, role-aware), search, garages, waiting, summary
│   └── views/admin/       overview, audit, usage, alerts, register, accounts, trace
├── locales/               en.json  hi.json
└── assets/                icons.svg, logo

tests/
├── views/                 role matrix, equality with assistant, counts vs database, field allow-lists, paging bounds
├── accounts/              lifecycle, policy, lockout, last administrator, no secrets in logs, immediate disable
├── web/                   static checks: no write controls, language parity, CSP, no persistent storage
└── e2e/                   scripted UAT checklist and screenshots
```

## Key Decisions to confirm (recorded in DECISIONS.md when approved)

1. **Static app, no framework.** Chosen by the owner. Cost: more hand-written UI code; benefit: no build, no cross-origin change, smallest attack surface.
2. **Account store on EFS.** Needed for writable accounts on a stateless container; seeded from the existing secret. Risk: the file now holds the only copy of changed hashes; it must be backed up (a nightly copy to the same EFS plus export on demand for the administrator) [to decide].
3. **Per-request account check.** Costs one small file read (cached by modification time) per request; gives immediate disabling.
4. **View API under `/view/*`**, not under `/ask`, so the scorer's contract is untouched.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Claim data leaks through a new endpoint | Per-role field allow-lists, whitelisted templates, key-set tests, administrator-without-claim-data test, scrubber on the way out |
| Screen figure differs from the assistant | One breakdown function; equality test across all payout questions |
| Account write path abused | Administrator token only, rate limit, audit event per action, last-administrator guard, no password returned or logged, tests scanning logs |
| Scope too large to finish well | Phases deliver value in order: shell and customer, then executive, manager, administrator monitoring, and user management last; each phase is shippable |
| UI work collides with other sessions editing `app/web` | New code goes in new folders (`css/`, `js/`, `locales/`); the old page stays until the new shell is accepted; one owner per file; this branch is merged only through `main` after review |
| Hinglish wording quality | Dictionary reviewed by a native speaker before release; language parity test only proves completeness, not quality |
| Admin-managed passwords weaker than needed | Policy enforced server-side; the owner confirms values; lockout and rate limits already exist |

## Phases

1. **Setup and foundations**: design tokens and shell, router, i18n, theming, static asset route, CSP, account check hook.
2. **View API**: scoped templates, serializers, payout view, claim list and detail, summaries, audit events.
3. **Customer workspace** (story 2) and **sign-in and shell** (story 1), assistant panel in context.
4. **Executive workspace** (story 3): queue, filters, search, detail with authority indicator.
5. **Manager workspace** (story 4): waiting view, summary, restricted sections.
6. **Administrator monitoring** (story 5): overview, audit, usage, alerts, register, trace, folded audit page.
7. **User management** (story 6): account store, policy, endpoints, screens, forced password change.
8. **Polish and release**: responsive and dark-theme review, language review, usability test, measurements, docs, deployment checks.

**MVP**: phases 1 to 4 (shell, customer, executive).
