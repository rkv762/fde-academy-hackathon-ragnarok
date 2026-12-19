# Tasks: Role Workspaces

**Input**: [spec.md](./spec.md), [ux.md](./ux.md), [plan.md](./plan.md), [data-model.md](./data-model.md), [contracts/views-api.md](./contracts/views-api.md)

**Status**: Draft. **No task may start until the owner says "go ahead" for this feature** (constitution Principle I). Test tasks come first in each phase and must fail before the code that satisfies them is written. Format: `- [ ] T### [P?] [Story?] description with path`. `[P]` means it can run in parallel with other `[P]` tasks (different files).

## Build status (19 Dec 2026)

Phases 1 to 4 (MVP) are built on this branch and verified in the browser on a throwaway key; checked tasks are done. Deviations recorded in the commit: design tokens and themes are in one `tokens.css`; the claim detail is one shared view for all roles (`views/claim-detail.js`); the payout screen and the assistant both read the same `calc.payout.Payable` (an equality test replaces rewriting the writer); `GET /view/waiting` and the manager screens' Summary page are present as routes, with the Summary screen a placeholder; the staff global search, the garage screen and the queue are done. T009/T010 and the assistant-context checks are covered by `tests/views/`. Phases 5 and 6 are built too (manager Summary and the Administrator monitoring workspace: overview, usage and cost, audit trail, alerts, models and prompts, request trace). The classic audit page at `/admin/audit` is kept (existing tests pin it) and linked from the overview instead of redirected. Usability tasks (T055, T056), user management (Phase 7) and the final polish (Phase 8) remain open. The old page at `/` stays until the new shell is accepted (T061); the new app is at `/app`.

## Phase 1: Setup (design foundations)

- [X] T001 Create the folders `app/web/css/`, `app/web/js/{ui,views/customer,views/staff,views/admin}/`, `app/web/locales/`, `app/web/assets/`, `app/lanesure/views/`, `app/lanesure/accounts/`, `tests/{views,accounts,web,e2e}/` with placeholders
- [X] T002 [P] Write design tokens for light and dark (colour, type scale, spacing, radius, elevation, motion) in `app/web/css/tokens.css` and `app/web/css/themes.css` per ux.md section 6, with tabular figures for amounts
- [X] T003 [P] Write `app/web/css/base.css` and `app/web/css/layout.css` (reset, shell grid, breakpoints 360, 768, 1024, 1280, print styles, reduced motion)
- [X] T004 [P] Draw the owned inline icon set and logo mark in `app/web/assets/icons.svg` and `app/web/assets/logo.svg` (status shapes, navigation, lock, chevrons, theme, language)
- [X] T005 [P] Write `app/web/js/i18n.js` and the empty dictionaries `app/web/locales/en.json` and `app/web/locales/hi.json`; keys are the single source of interface text
- [X] T006 Add a static route in `app/lanesure/api.py` that serves only an allow-list of files from `app/web/` with `Cache-Control: no-store`, no directory listing, correct types, and a tightened content security policy (own-origin scripts and styles, no inline) (NFR-003)

## Phase 2: Foundations (blocks every story)

### Tests first

- [X] T007 [P] Write `tests/web/test_static_rules.py`: no element or script offers approve, reject, reopen, edit or delete on a claim; `en.json` and `hi.json` have identical keys and no empty values; no use of `localStorage`, `sessionStorage` or cookies for credentials; no inline script or style; no third-party URL (FR-016, FR-025, FR-026, NFR-003, NFR-006)
- [X] T008 [P] Write `tests/views/test_role_matrix.py`: for each route in the contract, customer, executive, manager, administrator and application tokens, no token and a tampered token get exactly the responses in the contract; administrator tokens never receive claim data; a denied and a missing claim give the identical `404 Not available`
- [X] T009 [P] Write `tests/views/test_field_allowlists.py`: the exact key set of every list row and detail section per role equals data-model.md; a column added to a table never appears unless allow-listed; executive contact is masked to the last four characters in every field and nowhere in the page payload; fraud and investigation content never appear for customer or executive (SC-001)
- [X] T010 [P] Write `tests/views/test_paging_and_filters.py`: `page_size` above the maximum is refused, unknown sort or filter values are `422`, counts equal the database for at least 20 filter combinations (SC-003, NFR-004)
- [X] T011 [P] Write `tests/views/test_screen_equals_assistant.py`: for every kit and dev-split payout question, the screen payout and its lines equal the assistant's answer to the rupee (SC-002, FR-008)

### Implementation

- [X] T012 Add whitelisted, role-scoped read-only query templates (list with filters and paging, count, waiting list, status and city counts, referred age buckets) in `app/lanesure/security/sql.py`; the template check at import must still fail if a scoped template lacks its row scope
- [X] T013 [P] Implement per-role field allow-lists in `app/lanesure/views/serializers.py` (data-model.md)
- [X] T014 Implement the single payout breakdown in `app/lanesure/views/payout_view.py` and make `writer.payout_text` consume it, so the assistant and the screens cannot differ
- [X] T015 Implement claim list and detail composition in `app/lanesure/views/claims.py` (timeline from recorded dates, items, payout view, garage status on date, grievances, survey remarks, authority via `tools/authority.py`, restricted section only when the authorisation allows it, scrubber applied)
- [X] T016 [P] Implement portfolio summary and waiting list in `app/lanesure/views/summary.py`
- [X] T017 Add the `/view/*` routes to `app/lanesure/api.py` with the existing credential check, user-type tokens only, application tokens refused, neutral 404, `no-store`, `X-Request-Id`, and a `view.read` audit event; add `view.read` and `account.action` to the closed event list in `app/lanesure/audit/events.py` and their allowed fields
- [X] T018 Add the optional `context.claim_no` to `AskRequest` in `app/lanesure/schemas.py` and use it in `app/lanesure/pipeline.py` as a hint only (access re-checked through the data layer; ignored when the caller may not see the claim); extend `tests/api/test_followups.py`
- [X] T019 [P] Write `app/web/js/api.js` (fetch wrapper, request id capture, error mapping), `auth.js` (token kept in tab memory only, expiry timer, warning, sign-out), `router.js` (hash routes, role allow-list, access-denied route), `state.js`, `format.js` (Indian grouping, dates, claim numbers)
- [X] T020 Build the app shell in `app/web/index.html`, `app/web/js/main.js` and `app/web/js/ui/shell.js`: top bar, side navigation and phone bottom bar per role, role chip, session timer and banner, language and theme switches (remembered), staff footer note
- [X] T021 [P] Build the shared components in `app/web/js/ui/` and `app/web/css/components.css`: table that becomes cards, filter chips, status chip (text, shape, colour), timeline, definition list, payout breakdown, citation link and clause dialog (via `/source`), restricted panel, form field, toast, banner, dialog, empty state, error with retry, skeleton, pagination, tabs

**Checkpoint**: T007 to T011 pass; a signed-in user sees the empty shell for each role.

## Phase 3: User Story 1 and 2 (P1): Sign-in and the Customer workspace

- [X] T022 [P] [US2] Write `tests/e2e/uat_customer.md` and the scripted checks: own claims only, payout equals the assistant, another customer's claim number shows "not available", no fraud or investigation hint, Hinglish labels, 360, 768, 1280 widths, dark theme
- [X] T023 [US1] Build the sign-in screen with ID and password and the signed-token fallback in `app/web/js/views/signin.js`: identical failure message, temporary-password and expiry messages, role landing, access-denied screen, expired-session return
- [X] T024 [US2] Build My claims in `app/web/js/views/customer/my-claims.js` with empty state
- [X] T025 [US2] Build the claim detail page in `app/web/js/views/customer/claim-detail.js`: summary strip, timeline, payout block with clause links and "How this was worked out", repair items, garage and network status, complaints, print stylesheet
- [X] T026 [US2] Build the assistant panel in `app/web/js/ui/assistant.js`: claim in context, suggested questions, sources link, answer text rendered as plain text, phone sheet layout, voice controls kept from the current page
- [X] T027 [US2] Add customer-facing status words and all customer strings to `en.json` and `hi.json`; mark Hinglish labels for native-speaker review
- [X] T028 [US1] Responsive and dark-theme pass for sign-in and customer screens; fix findings; screenshots into `specs/002-role-workspaces/uat/`

**Checkpoint (MVP part 1)**: a customer can sign in, see their claims and understand their payout.

## Phase 4: User Story 3 (P1): Claims executive workspace

- [X] T029 [P] [US3] Write `tests/e2e/uat_executive.md` and checks: queue counts equal the database, contact masked everywhere including page source, "under review" shows no reason, no write control exists
- [X] T030 [US3] Build the claims queue in `app/web/js/views/staff/queue.js`: search, filter chips, sort, paging, cards on phones, keyboard navigation
- [X] T031 [US3] Build the staff claim detail in `app/web/js/views/staff/claim-detail.js`: shared pattern, masked contact, survey remarks, authority indicator with rule and source, garage status
- [X] T032 [P] [US3] Build the global claim and policy search in the top bar and `app/web/js/views/staff/search.js`
- [X] T033 [P] [US3] Build the garage network screen in `app/web/js/views/staff/garages.js` (status on a chosen date with basis and source)
- [X] T034 [US3] Executive strings in both dictionaries; responsive and dark-theme pass; screenshots

**Checkpoint (MVP)**: customer and executive workspaces are complete and shippable.

## Phase 5: User Story 4 (P2): Claims manager workspace

- [X] T035 [P] [US4] Write `tests/e2e/uat_manager.md` and checks: restricted sections appear only for flagged claims and only for managers, summary counts equal the database, no approve control
- [X] T036 [US4] Build "Waiting for a manager" in `app/web/js/views/staff/waiting.js` (oldest first, flagged filter, approver and waiting time)
- [X] T037 [US4] Build the portfolio summary in `app/web/js/views/staff/summary.js` using inline SVG bars (no chart library)
- [X] T038 [US4] Add the restricted panel (fraud flag and investigation findings with source) to the staff claim detail, visible only to managers; full contact for managers
- [X] T039 [US4] Manager strings, responsive and dark-theme pass, screenshots

## Phase 6: User Story 5 (P2): Administrator monitoring

- [X] T040 [P] [US5] Write `tests/views/test_admin_overview.py`: figures equal the audit usage report, no claim data, question text or answer text in any administrator response, executive and manager tokens get 401
- [X] T041 [US5] Add `GET /admin/overview` in `app/lanesure/api.py` (health, cost against cap, request counts and shares, alerts, chain status summary) from audit and health data only
- [X] T042 [US5] Build the administrator overview, usage and cost, audit trail, alerts, register and request trace screens in `app/web/js/views/admin/`, folding the existing `app/web/audit.html` and `audit.js` (keep a redirect from `/admin/audit` for one release)
- [X] T043 [US5] Administrator strings, responsive and dark-theme pass, screenshots

## Phase 7: User Story 6 (P3): User management

*Requires the constitution amendment (plan, Constitution Check) approved first.*

### Tests first

- [ ] T044 [P] [US6] Write `tests/accounts/test_lifecycle.py`: create (temporary password shown once, forced change), sign in, change password, disable (existing token refused on the next request), enable, reset, end sessions
- [ ] T045 [P] [US6] Write `tests/accounts/test_policy_and_lockout.py`: policy failures name the rule, lockout per ID and per source with identical responses for known and unknown IDs
- [ ] T046 [P] [US6] Write `tests/accounts/test_guards.py`: last enabled administrator cannot be disabled or demoted, an account can only be created for an existing customer or staff member, only administrator tokens may call the routes
- [ ] T047 [P] [US6] Write `tests/accounts/test_no_secrets_in_logs.py`: no password, temporary password or hash in any audit record, log line, response other than the one-time creation response, or error message

### Implementation

- [ ] T048 [US6] Implement the account store in `app/lanesure/accounts/store.py` (atomic writes under a lock, scrypt hashes, import of the existing credential file once, modification-time cache)
- [ ] T049 [US6] Implement `app/lanesure/accounts/policy.py` and `service.py` (create, disable, enable, reset, end sessions, change password, generated temporary passwords with a lifetime), with policy values read from settings once the owner confirms them
- [ ] T050 [US6] Add the per-request account check (enabled, `sessions_valid_after`) to the authorisation path in `app/lanesure/security/access.py` and `app/lanesure/api.py` so a disabled account stops immediately
- [ ] T051 [US6] Add `/admin/accounts*` and `/auth/change-password` routes with rate limits and `account.action` audit events
- [ ] T052 [US6] Infrastructure: give the account store a persistent location (EFS access point and mount in the task definition), seed it once from the existing secret at start in `app/start.sh`, and record the backup approach in DECISIONS.md
- [ ] T053 [US6] Build the Accounts screen, create dialog (one-time password box), row actions and the forced-change screen in `app/web/js/views/admin/accounts.js` and `app/web/js/views/change-password.js`; the account menu in the shell links to "Change password" for everyone
- [ ] T054 [US6] User-management strings, responsive and dark-theme pass, screenshots

## Phase 8: Polish, measurement and release

- [ ] T055 Run the usability checks for SC-004 and SC-005 with at least five people (customer and executive tasks), record the results and observations in `EVALUATION.md` as measured
- [ ] T056 Measure home-screen and queue response times against NFR-001 and NFR-002 on the live URL and record the numbers whatever they are in `EVALUATION.md` (SC-009)
- [ ] T057 Native-speaker review of both dictionaries; fix wording
- [ ] T058 Full responsive, dark-theme, keyboard and screen-reader practice pass over all four workspaces; fix findings
- [ ] T059 Amend the constitution to v1.2.0 (scope of the read-only rule, password sign-in in scope, account store) and update `governance-and-audit.md` with the new event types
- [ ] T060 Update `vercel.json` rewrites for the new routes, the README (screens, roles, how to run), DECISIONS.md (static app, account store, view API), and the architecture diagrams
- [ ] T061 Retire the old shared page after acceptance (remove `app/web/index.js` legacy code and the old CSP exceptions)
- [ ] T062 Run `/speckit-analyze`, fix findings, run the full test suite, deploy through the pipeline and verify the live URL for all four roles

## Dependencies and order

- Phase 1 then Phase 2 first. Phase 3 needs Phase 2. Phases 4 and 5 need Phase 3's shell, components and staff routes; Phase 5 needs Phase 4's claim detail. Phase 6 needs Phase 2 only and can run beside Phases 4 and 5 by a different person. Phase 7 needs Phase 6 and the constitution amendment. Phase 8 last.
- Within a phase: tests first, then implementation; `[P]` tasks touch different files.
- **MVP**: Phases 1 to 4. **Parallel ownership suggestion**: backend views and accounts (one person), shell and components (one), role screens (one), tests and UAT (one). One owner per file; this branch merges to `main` only after review.

## Open questions that block specific tasks

- Password policy values (T045, T049).
- Customer detail depth: items and garage (T009, T025).
- Hinglish wording review (T057).
- Response-time targets (T056).
