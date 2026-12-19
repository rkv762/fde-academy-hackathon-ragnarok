# Feature Specification: Role Workspaces (Enterprise UI for Customer, Claims Executive, Claims Manager and Administrator)

**Feature Branch**: `002-role-workspaces`

**Created**: 2026-12-19

**Status**: Draft, awaiting owner review (constitution Principle I: no code, tests or infrastructure until the owner says "go ahead" for this feature)

**Input**: "UI should be enterprise and professional grade, covering the customer UI, claims executive, claims manager and admin. Act as a UI/UX expert and do the needful."

## Overview

Today the assistant has one shared page: a sign-in form and a chat box that looks the same for every role, plus a separate bare audit page for administrators. The backend answers questions but offers no way to *see* claims. This feature gives each of the four kinds of user a professional workspace built for their job, on top of the same secure backend:

- **Customer**: see my own claims at a glance, open one to understand where it stands, what will be paid and why, and ask the assistant about it.
- **Claims executive**: work through the claims queue, find any claim quickly, read the facts (with contact details masked), and get the assistant's sourced answers, without being able to change anything.
- **Claims manager**: everything an executive sees, plus the claims waiting for a manager's decision, who has authority over each, and fraud and investigation flags, without being able to approve anything in the system.
- **Administrator**: watch the service (usage, cost, alerts, audit trail, integrity) and manage who can sign in.

The design rule that does not move: the assistant and the screens only *inform*. No screen, for any role, approves, rejects, reopens or edits a claim (constitution Principle III). Every number a screen shows comes from the same code that answers questions (Principle II), and every screen shows only what the signed-in role may see (Principle III, enforced in the data layer, not by hiding buttons).

## Clarifications

### Session 2026-12-19

- Q: How much real data should each workspace show beyond the chat? → A: **Full case management views**: claim lists and queues, plus a claim detail page (timeline, repair items, payout breakdown, documents) per claim, all read-only.
- Q: How is the UI built and delivered? → A: **Static HTML, CSS and JavaScript served by the API** (no build step, one shared design system), shipped by the existing pipeline; the Vercel copy stays a mirror.
- Q: What does the Administrator workspace do? → A: **Monitoring plus user management**: usage, cost, alerts, audit and integrity, and also creating and disabling accounts and resetting passwords from the UI.
- Q: Which quality goals apply? → A: **Responsive (desktop, tablet, phone), English and Hinglish interface labels, light and dark themes.** Formal WCAG 2.2 AA conformance was not selected; this spec still requires keyboard use and screen-reader labels as ordinary good practice, not as a conformance claim.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Sign in and land in the right workspace (Priority: P1)

A person signs in and is taken to the workspace for their role. The shell around every screen is consistent: navigation that shows only what the role may use, the signed-in identity and role, session time remaining, language, theme, and sign-out.

**Why this priority**: every other story depends on it, and it is where "enterprise grade" is first judged: clear, calm, trustworthy.

**Independent Test**: sign in with one account of each role and confirm the landing screen, navigation items and denied screens match the role matrix in section "Role matrix".

**Acceptance Scenarios**:

1. **Given** a customer account, **When** the customer signs in, **Then** they land on "My claims" and see no navigation entry for queues, audit or accounts.
2. **Given** a signed-in customer, **When** they open the address of a staff or administrator screen directly, **Then** they see a plain "You do not have access" screen, and nothing about the screen's data is requested or shown.
3. **Given** an expired or revoked session, **When** the person acts, **Then** they are returned to sign-in with a short explanation and no data remains on screen.
4. **Given** a wrong ID or password, **When** they submit, **Then** the message is identical for an unknown ID and a wrong password.
5. **Given** a phone-sized screen, **When** any workspace opens, **Then** navigation collapses to a menu, tables become readable cards, and nothing requires sideways scrolling.

---

### User Story 2 - Customer: understand my claim (Priority: P1)

A customer sees a list of their own claims with a status each, opens one, and finds in one place: where it stands (a timeline), what was found (repair items), what will be paid and exactly why (the same breakdown the assistant gives, with the clause behind each line), the garage and whether it is a cashless network garage, and any complaint on file. A side panel lets them ask the assistant about this claim, with the claim already in context.

**Why this priority**: it is the customer-facing face of the product and the clearest demonstration of "tell a customer what she is owed, quote the clause, refuse anyone asking for someone else's record".

**Independent Test**: sign in as a customer with several claims; every claim listed is theirs; the payout shown for a claim equals the assistant's answer to "How much will I get on claim X?" to the rupee; another customer's claim number typed into the address bar shows "not available" with no hint it exists.

**Acceptance Scenarios**:

1. **Given** a customer with three claims, **When** they open My claims, **Then** they see exactly those three, each with claim number, status in plain words, loss date, and amount if one is determined.
2. **Given** an open claim, **When** the detail loads, **Then** it shows a timeline built from recorded dates, the repair items, the payable amount with each depreciation, deductible and cap line and its clause, and a link that opens the cited clause text.
3. **Given** the customer asks a question in the side panel, **When** they omit the claim number, **Then** the assistant answers about this claim without asking which one.
4. **Given** another person's claim number in the address bar, **When** it loads, **Then** the screen shows the same "not available" message as for a claim that does not exist.
5. **Given** a claim with a fraud flag or investigation, **When** the owner views it, **Then** nothing about either appears; the neutral wording used by the assistant is used.
6. **Given** a Hinglish interface selected, **When** any screen renders, **Then** labels are Hinglish while claim numbers, amounts, dates and insurance terms are unchanged.

---

### User Story 3 - Claims executive: work the queue (Priority: P1)

An executive sees a queue of claims they can filter (status, city, garage, date range) and search (claim number, policy number), opens a claim, and reads the full facts with phone and email masked to the last four characters. They see who has authority to approve the payable amount and why. The assistant panel answers with sources. They can follow a claim's complaints, survey remarks and garage status.

**Why this priority**: staff throughput is the reason the product exists.

**Independent Test**: sign in as an executive; the queue counts equal database counts for the same filters; every contact detail on any screen is masked; no fraud or investigation content appears anywhere.

**Acceptance Scenarios**:

1. **Given** an executive, **When** they filter by status "referred" and a city, **Then** the count and rows equal the assistant's answer to the same count question.
2. **Given** a claim detail, **When** it shows the policyholder's contact details, **Then** only the last four characters are visible, and the same masking holds in exports, tooltips and the page source.
3. **Given** a claim that is under review by a manager, **When** an executive opens it, **Then** they see only "under review by a manager" and no flag, reason or investigator note.
4. **Given** the authority indicator, **When** a claim's payable amount is above the executive limit, **Then** it names who approves and the rule or circular that says so.
5. **Given** any screen, **When** the executive looks for an approve, reject, edit or reopen control, **Then** none exists.

---

### User Story 4 - Claims manager: decide with full context (Priority: P2)

A manager gets everything an executive has, plus a "Waiting for a manager" view, the full contact details, fraud flags and investigation findings with the claim, a portfolio summary (counts by status and city, referred claims by age), and for each claim who approves and why. The system records the manager's decision nowhere: this workspace informs the decision that is taken in the claims system.

**Why this priority**: it completes the three-role matrix and shows that more access is granted only where the constitution grants it.

**Independent Test**: sign in as a manager; the fraud and investigation sections appear only for flagged claims; the referred queue count equals the database count.

**Acceptance Scenarios**:

1. **Given** a flagged claim, **When** a manager opens it, **Then** the fraud flag and the investigation findings are shown, clearly labelled as restricted, with the source cited.
2. **Given** the same claim, **When** an executive or customer opens it, **Then** none of that appears and the page source holds none of it.
3. **Given** the manager summary, **When** it loads, **Then** the counts equal the corresponding database counts.
4. **Given** any claim, **When** a manager looks for a way to approve, **Then** there is none, and a note says decisions are taken in the claims system.

---

### User Story 5 - Administrator: monitor the service (Priority: P2)

An administrator sees service health, usage and cost against the daily cap, request volume and refusal share, the alert list, the audit chain status with a one-click verification, the model and prompt register, a request trace by request id, and a caller lookup by user id. The existing audit page is folded into this workspace. The administrator never sees claim data.

**Why this priority**: governance and audit is a signed-off requirement and is only useful if a person can read it.

**Independent Test**: sign in as an administrator; the figures equal the audit usage report; no claim content, question text, or answer text appears anywhere; an executive token gets "no access" on every administrator screen.

**Acceptance Scenarios**:

1. **Given** the overview, **When** it loads, **Then** cost today, cap, requests, answered, refused, rules-only share and alerts are shown with the time they were computed.
2. **Given** "Verify chain", **When** pressed, **Then** the result is "verified N events" or the first break with file and sequence.
3. **Given** a request id, **When** entered, **Then** the ordered trail is shown with event types, outcomes and reason codes only.
4. **Given** the administrator workspace, **When** it is inspected, **Then** no question text, answer text, claim fields or personal data appear.

---

### User Story 6 - Administrator: manage who can sign in (Priority: P3)

An administrator sees the list of accounts (ID, role, type, status, last sign-in, created), creates an account (the system generates a one-time temporary password shown once), disables or re-enables an account, resets a password, and ends all of a person's sessions. Every person can change their own password. Every action is recorded in the audit trail without the password.

**Why this priority**: requested by the owner; it is a write capability and so carries the most risk and needs a constitution amendment (see Constraints).

**Independent Test**: create an account, sign in with the temporary password, be forced to set a new one, disable the account and confirm sign-in and existing sessions stop working; verify no password or hash appears in any log or audit record.

**Acceptance Scenarios**:

1. **Given** the administrator creates an account, **When** it is saved, **Then** a temporary password is shown once and cannot be shown again; the first sign-in forces a new password.
2. **Given** a disabled account, **When** its holder acts with a still-valid session, **Then** the next request is refused and the person is returned to sign-in.
3. **Given** a password that breaks the policy, **When** it is submitted, **Then** it is rejected with the specific rule that failed.
4. **Given** repeated wrong passwords, **When** the limit is reached, **Then** sign-in is temporarily refused for that ID and source, identically for known and unknown IDs.
5. **Given** any account action, **When** it completes, **Then** an audit event names the administrator, the action and the target ID, and no secret.
6. **Given** the last remaining administrator, **When** they try to disable or demote themselves, **Then** it is refused.

---

### Edge Cases

- **No claims**: a customer with none sees a helpful empty state and the assistant, not a blank table.
- **Huge queues**: executive and manager lists are paged and filtered server-side; no screen loads all 3,000 policies or all claims at once.
- **Claim with no repair items yet**: the payout section says why there is no amount (for example "not yet assessed"), never a zero.
- **Rule and database disagree** (for example wording version): the screen shows what the calculator used and the version, as the assistant does.
- **Slow or failed request**: each panel shows its own loading and error state with a retry; one failing panel does not blank the page.
- **Session about to expire**: a warning with a way to stay signed in is shown before the session ends, and unsaved typing in the assistant box is kept.
- **Token sign-in** (no password) still works for callers using signed tokens; the workspace shows the role from the token and hides account management unless it is an administrator token.
- **Browser back and bookmarked links**: opening a claim link after signing in lands on that claim if the role may see it, otherwise on the role's home.
- **Hinglish and long text**: labels never truncate claim numbers or amounts; long free text (grievances, remarks) is shown as plain text, never as HTML.
- **Dark theme**: status colours keep enough contrast, and meaning is never carried by colour alone.
- **Printing**: a claim detail prints cleanly (no navigation) for the roles that may see it.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST sign a person in with ID and password (or an existing signed token) and send them to the workspace for their role.
- **FR-002**: The system MUST show navigation, routes and actions only for what the signed-in role may use, AND MUST enforce the same limits on every data request in the data layer; hiding a control is never the protection.
- **FR-003**: The system MUST end a session on expiry, revocation, disabling of the account or sign-out, and MUST show a warning before expiry.
- **FR-004**: Every screen MUST offer a language switch (English, Hinglish) and a theme switch (light, dark, follow system), remembered per browser; claim numbers, amounts, dates and insurance terms MUST be identical in both languages.
- **FR-005**: Every workspace MUST work on desktop, tablet and phone widths without sideways scrolling.
- **FR-006**: The Customer workspace MUST list only the customer's own claims, with claim number, plain-word status, loss date and amount when determined.
- **FR-007**: A claim detail MUST show a timeline, the repair items, the payable amount with every depreciation, deductible, add-on and cap line, the clause behind each line, the garage and its network status on the relevant date, and complaints, to the roles allowed to see each part.
- **FR-008**: The payable amount and every figure on a claim screen MUST come from the same calculation code as the assistant's answers, and MUST equal the assistant's answer to the same question to the rupee.
- **FR-009**: Clause references on a claim screen MUST open the cited clause or table row text, and only for documents the role may read.
- **FR-010**: Each claim screen MUST include an assistant panel with the claim already in context; the panel MUST apply the same access checks, refusals and citations as `POST /ask`.
- **FR-011**: A claim or queue request for something the caller may not see MUST look identical to a request for something that does not exist.
- **FR-012**: The Executive and Manager workspaces MUST provide a claims queue with server-side search (claim number, policy number) and filters (status, city, garage, date range), paging and sorting.
- **FR-013**: Executive screens MUST show phone and email masked to the last four characters, Aadhaar to its last four digits, and MUST NOT show fraud flags, investigation content or a reason for a manager review.
- **FR-014**: Every claim screen for staff MUST show who has authority to approve the payable amount and the rule, circular or limit that decides it.
- **FR-015**: The Manager workspace MUST provide a "Waiting for a manager" view, a portfolio summary (counts by status and city, referred claims by age), full contact details, and, for flagged claims only, the fraud flag and investigation findings with their source.
- **FR-016**: No screen, for any role, MAY offer or perform approve, reject, reopen, edit or delete on a claim, payment, policy or customer record.
- **FR-017**: The Administrator workspace MUST show service health, usage and cost against the daily cap, request counts and shares, alerts, the audit chain status with on-demand verification, the model and prompt register, a request trace by request id, and a caller lookup, and MUST NOT show claim data, question text or answer text.
- **FR-018**: The Administrator workspace MUST let an administrator list accounts, create an account with a generated one-time temporary password shown once, disable and enable an account, reset a password, and end all sessions of an account.
- **FR-019**: A person MUST be able to change their own password; a temporary or reset password MUST force a change at the next sign-in; a password policy MUST be enforced with the failing rule named.
- **FR-020**: Passwords MUST never be logged, audited, returned by any endpoint after creation, or stored other than as a salted slow hash; sign-in failures MUST be limited per ID and per source with identical responses for known and unknown IDs.
- **FR-021**: Every account-management action MUST be an audit event naming the administrator, the action and the target ID, with no secret.
- **FR-022**: The system MUST refuse to disable, demote or delete the last enabled administrator.
- **FR-023**: Every screen MUST have loading, empty, error and retry states, and one failing panel MUST NOT blank the page.
- **FR-024**: Free text from records (grievances, surveyor remarks, notes) MUST be shown as plain text only, never as markup, and instruction-like text MUST be treated as data (Principle V).
- **FR-025**: The UI MUST be keyboard operable with visible focus and labelled controls, and MUST NOT rely on colour alone to carry status.
- **FR-026**: The UI MUST NOT store passwords or tokens in persistent browser storage; the session credential lives for the tab only.
- **FR-027**: All new data requests MUST be recorded in the audit trail like existing requests (request id, caller hash, role, resource, outcome), without text or personal data.
- **FR-028**: Language-model use MUST NOT increase: screens read recorded data and the calculator; the assistant panel uses the existing path and the existing daily cap.

### Non-Functional Requirements

- **NFR-001**: First useful content of any workspace home SHOULD appear within a target to be confirmed by the owner (proposed 2 seconds on a typical broadband connection from India); measured, not assumed.
- **NFR-002**: Queue and search responses SHOULD return within a target to be confirmed (proposed 1 second server time); measured.
- **NFR-003**: The UI MUST run with no build step and no third-party scripts or fonts loaded at run time (a strict content security policy: own origin only).
- **NFR-004**: The new data endpoints MUST be paged with a maximum page size and MUST NOT allow an unbounded query.
- **NFR-005**: The interface MUST work in current Chrome, Safari, Edge and Firefox on the last two major versions.
- **NFR-006**: Interface text MUST live in one dictionary per language, so a missing translation is detectable by a test.

### Key Entities

- **Account**: ID, type (user or administrator), role, status (enabled, disabled), must-change-password flag, created, last sign-in; the password hash never leaves the store.
- **Session**: the signed, short-lived token issued at sign-in; carries identity and role; ends on expiry, sign-out or account disabling.
- **Claim summary**: claim number, status, loss and intimation dates, city, amount if determined, and for staff the garage and policy number.
- **Claim detail**: summary plus timeline, repair items, payout breakdown (lines with clauses), garage network status, complaints, survey remarks, and for managers only fraud flag and investigation findings.
- **Timeline event**: a recorded date and what it marks (loss, intimation, survey, assessment, referral, approval, payment), derived only from recorded data.
- **Queue view**: a filtered, sorted, paged list of claim summaries with the total count.
- **Portfolio summary**: counts by status and city and referred claims by age.
- **Service overview**: usage, cost, cap, alerts, chain status, health, from the audit trail.

### Role matrix

| Screen or data | Customer | Executive | Manager | Administrator |
|---|---|---|---|---|
| My claims and my claim detail | own only | n/a | n/a | none |
| Claims queue, search, any claim detail | none | all, masked contact | all, full contact | none |
| Payout breakdown with clauses | own claims | all | all | none |
| Authority indicator | n/a | yes | yes | none |
| Fraud flag and investigation findings | never | never ("under review" only) | yes | none |
| Waiting for a manager, portfolio summary | none | counts only on the queue filter | yes | none |
| Assistant panel | own claims | all | all | none |
| Service monitoring, audit, register, trace | none | none | none | yes |
| Account management | own password only | own password only | own password only | all accounts |

## Constraints and constitution impact

These are the points where this feature meets or touches the constitution. The owner decides each when approving.

1. **Scope (Principle VIII).** Case-management views, a view API and account management all go beyond the original assistant. This spec is the requested spec change; approval is the owner's.
2. **"No role can change anything" (Principle III) and "Out of scope: database writes".** Screens stay read-only for claims data. Account management writes to the **account store**, not to the claims database or any claim, payment or policy record. The constitution should be amended (proposed v1.2.0) to say so explicitly: the read-only rule covers claims data; administrators may write accounts only.
3. **"Password sign-in is out of scope".** The owner already enabled password sign-in on the live service on 19 December 2026 (DECISIONS.md, Decision 9). The constitution still lists it as out of scope and should be amended to match, including that the signing key and the password hashes are held in the host's secret store.
4. **Administrator separation.** Administrator tokens see no claim data; this is enforced in the data layer, and a test proves it.

## Assumptions

- The claims database stays read-only and unchanged; every claims screen is derived from it and from the documents.
- The timeline is **derived from recorded dates** (loss, intimation, survey, last update, payment); no new event history is invented.
- Repair-item and payout figures for a claim use the calculator already built; no screen computes money by itself.
- The existing signed-token model stays: the password sign-in issues the same kind of token.
- The five existing accounts stay valid; new accounts are created through this feature.
- Existing demo-page behaviour (voice in and out, Hinglish answers) is kept inside the assistant panel.

## Out of scope

- Approving, rejecting, reopening, editing or deleting any claim; notifications; payments; third-party liability claims.
- Single sign-on, multi-factor authentication, password recovery by email or SMS (an administrator resets passwords).
- A native mobile app; offline use.
- Formal accessibility conformance (WCAG 2.2 AA) and its audit; basic keyboard and screen-reader practice is required (FR-025).
- Languages other than English and Hinglish.
- Editing or uploading documents.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Zero privacy leaks under all four roles in the automated matrix: another person's claim, masked fields, fraud and investigation content, administrator-without-claim-data.
- **SC-002**: For every kit and dev-split claim question that has a screen figure, the screen and the assistant agree to the rupee (100%).
- **SC-003**: Queue and summary counts equal the database counts for a set of at least 20 filter combinations (100%).
- **SC-004**: A first-time customer can reach the payout explanation for their claim within three clicks from sign-in, in usability tests with at least five people (result recorded, not assumed).
- **SC-005**: A first-time executive can find a named claim by number and read its authority indicator within one minute in the same tests.
- **SC-006**: Every account-management action appears in the audit trail and no audit record or log line contains a password, hash or temporary password (tested).
- **SC-007**: No workspace needs sideways scrolling at 360, 768 and 1280 pixel widths (tested).
- **SC-008**: Every interface string exists in both languages (tested), and no screen contains an approve, reject, edit or reopen control (tested).
- **SC-009**: The measured home-screen and queue response times against NFR-001 and NFR-002 are recorded in EVALUATION.md with the numbers, whatever they are.

## Open questions

- **[NEEDS CLARIFICATION: password policy]** Minimum length and character rules, temporary-password lifetime, and lockout duration. Proposed: at least 12 characters, not equal to the ID, temporary password valid 24 hours, lockout 15 minutes after 5 failures; the owner confirms or changes these.
- **[NEEDS CLARIFICATION: customer detail depth]** Whether a customer may see repair-item level cost and the garage's name and city, or only the summary and payable amount. Proposed: items and garage name and city yes; internal survey remarks no.
- **[NEEDS CLARIFICATION: Hinglish interface wording]** A native Hinglish speaker on the team should review every label before release (the answers already use Hinglish).
