# Remediation proposal for the analysis findings (critical and high)

**Status**: Applied on 2026-12-19 with the owner's approval (one commit). Kept as a record of what changed and why.
Task numbering is unchanged (no task added or removed). In `quickstart.md` the new check is item 6 of step 2a.

**Source**: `/speckit-analyze` re-run of 2026-12-19. Findings covered: C1 (critical); C2, I1, U1, U2, G1 (high).

**Order of approval**: C1 first, because the constitution governs the other edits (Principle VIII requires scope
changes to be approved before they are built).

---

## 1. C1: Constitution amendment (version 1.0.0 to 1.1.0, MINOR)

**Why**: the constitution lists "real authentication (the role in the request is trusted)" as out of scope, while the
owner has asked for API security with signed tokens (US7, FR-042 to FR-051). Governance says amendments are proposed
here, approved by the owner and versioned; a new in-scope capability and a redefined logging principle make this MINOR.
Password sign-in, single sign-on and multi-factor authentication stay out of scope.

**File**: `.specify/memory/constitution.md`

### 1a. Sync Impact Report (replace the comment block at the top)

```text
<!--
Sync Impact Report
- Version: 1.0.0 -> 1.1.0
- Principles modified: III (identity comes from a verified signed token), VII (audit trail replaces single log line)
- Sections modified: Technology and Scope Constraints (out-of-scope list: signed-token verification is now in scope;
  password sign-in, single sign-on and multi-factor authentication remain out)
- Sources: specs/001-lanesure-claims-assistant/api-security.md, governance-and-audit.md; owner requests of 2026-12-19
- Templates to check: plan-template.md Constitution Check (no edit needed; plans list Principles I-VIII)
- Follow-up TODOs: none
-->
```

### 1b. Principle III: add one bullet after "No role can approve, reject or change anything..."

Old: *(none)*

New:
```text
- Identity is never taken from the request body or the question text. The caller's id and role come only from a
  verified, signed, unexpired authorisation token (asymmetric signature, pinned algorithm); a body that names a
  different user or role is refused. Anything that cannot be verified is refused before any data is read.
```

### 1c. Principle VII: replace the logging bullet

Old:
```text
- One structured JSON log line per request: route, sources, latency, token use and cost. No raw personal data in logs.
```

New:
```text
- An ordered, tamper-evident audit trail per request (events, model calls with tokens and cost, access decisions) plus
  one structured summary log line per request: route, sources, latency, token use and cost. No raw question or answer
  text, no raw personal data and no secrets in logs or audit records.
```

### 1d. Technology and Scope Constraints: replace the out-of-scope bullet

Old:
```text
- **Out of scope:** database writes, approvals or notifications; third-party liability claims; fine-tuning, GraphRAG,
  multi-agent designs; real authentication (the role in the request is trusted); languages beyond English and
  Hinglish text; a polished mobile app; reading the damaged garage audit file (reported as unreadable).
```

New:
```text
- **Out of scope:** database writes, approvals or notifications; third-party liability claims; fine-tuning, GraphRAG,
  multi-agent designs; password sign-in, single sign-on and multi-factor authentication (callers present a signed
  token issued by an administrator tool; verifying it is in scope); languages beyond English and Hinglish text; a
  polished mobile app; reading the damaged garage audit file (reported as unreadable).
```

### 1e. Version line

Old: `**Version**: 1.0.0 | **Ratified**: 2026-12-18 | **Last Amended**: 2026-12-18`
New: `**Version**: 1.1.0 | **Ratified**: 2026-12-18 | **Last Amended**: 2026-12-19`

---

## 2. C2: Plan gate text and Complexity Tracking

**File**: `specs/001-lanesure-claims-assistant/plan.md`

### 2a. Replace the post-design re-check sentence (line 63)

Old:
```text
**Post-design re-check (after Phase 1)**: all eight still pass; the designed contracts add no write path, no new external service and no second endpoint beyond `/health`, the demo page and the admin log view.
```

New:
```text
**Post-design re-check (after Phase 1 and the audit and API-security additions)**: all eight still pass. The contracts add no write path and no new external service. The extra routes are read-only and administrator-only (`/audit/*`, `/logs`); `/health`, the demo page and `/docs` are public and show no data; there is no login route. Principle III is met by token verification before any body parsing (api-security.md), and Principle VII by the redacted, hash-chained audit trail (governance-and-audit.md). The added weight is listed in Complexity Tracking below.
```

### 2b. Append three rows to the Complexity Tracking table

```text
| Signed-token verification (US7) | No unauthorised direct call to the API; the role must not come from the request (owner request, constitution 1.1.0 Principle III) | A shared secret or trusted header was rejected: it cannot carry per-user identity and a leak mints any role. Kept small: one maintained token library, public keys only in the service, no login route, no identity provider. |
| Hash-chained audit trail | Every event, access decision and model call must be recorded and checkable (owner request; spend cap depends on it) | Plain log lines: not tamper-evident and not queryable by request id. Kept small: append-only daily file plus a copy to standard output, no database, no log service of our own. |
| Model and prompt register | Changes of model or prompt must be visible and tied to results | A note in DECISIONS.md only: not tied to each request. Kept small: one file written at start-up and at each configuration change. |
```

### 2c. Technical Context: add the token library to Primary Dependencies

Old (last bullet of Primary Dependencies):
```text
- Models: OpenAI-compatible client against OpenRouter (paid key), configured through `LLM_CHAIN`; no model IDs are hard-coded.
```

New (adds one bullet after it):
```text
- Authentication: one maintained signed-token library (asymmetric algorithms, pinned algorithm list); its choice is recorded in research.md before use. The service holds public verification keys only.
```

---

## 3. I1: FR-001, the unknown-role edge case and `ROLE_INVALID`

**Why**: FR-001 and an edge case still say the request carries the identity and role and that a bad role is "refused".
FR-042 to FR-044 and api-security.md make identity come from the token. The outcome of a bad body role is undefined.

### 3a. `spec.md` FR-001

Old:
```text
- **FR-001**: The system MUST accept a question together with the caller's identity and role (customer, claims executive or claims manager) and a conversation identifier, and return an answer, an amount where applicable, the list of sources, and whether the request was refused.
```

New:
```text
- **FR-001**: The system MUST accept a question and a conversation identifier from a caller whose identity and role (customer, claims executive or claims manager) are established from a verified credential (FR-042 to FR-044), not from the request content, and return an answer, an amount where applicable, the list of sources, and whether the request was refused.
```

### 3b. `spec.md` edge case (line 194)

Old:
```text
- A caller with an unrecognised role or a missing user: the request is refused.
```

New:
```text
- A request whose body names a user or role that differs from the verified credential, a role outside the three allowed, or (for an application credential) a user or role outside its allow-list: the request is refused with the same neutral denial as any other access refusal, nothing is read, and the reason is recorded. A request with no valid credential never reaches this point (FR-042, FR-043).
```

### 3c. `security-and-guardrails.md` reason-code table

Old:
```text
| `ROLE_INVALID` | Unknown role in a request body for an application token |
```

New:
```text
| `ROLE_INVALID` | Role in the request body is not one of the three roles, or is outside the application token's allow-list: refused with 403, logged, nothing read |
```

---

## 4. U1: The kit scorer sends no token (fold into existing tasks, no new IDs)

**Why**: the organisers' answer is unknown, and a submission blocked by authentication scores nothing automated. The
tasks must say what happens in each case. Tasks T087 and T088 are extended; the order of preference in
api-security.md section 9 does not change.

### 4a. `tasks.md` T087

Old (tail): `...and record the organisers' answer on whether their scorer can send a token (api-security.md section 9, research check 8)`

New (tail): `...and record the organisers' answer on whether their scorer can send a token (api-security.md section 9, research check 8). Send the message to the organisers before deployment (T140), and keep the answer in README.md. If the scorer can send a header, nothing else is needed; if it cannot, T088 applies the query-token option and T140 applies its conditions`

### 4b. `tasks.md` T088

Old:
```text
- [ ] T088 [US7] Issue the persona tokens for the video and the scorer application token (allow-list limited to the scenario users) with the administrator tool, store them outside the repository, and record in `README.md` only how they are handed over, never the tokens
```

New:
```text
- [ ] T088 [US7] Issue the persona tokens for the video and the scorer application token (allow-list limited to the scenario users) with the administrator tool, store them outside the repository, and record in `README.md` only how they are handed over, never the tokens. Only if the organisers' scorer cannot send a header: set `ALLOW_TOKEN_IN_QUERY` for the application type only, with a short expiry, a low call limit that still allows one full scoring run (about 45 questions) plus a judge's session, and revoke the token after judging; do this only after the T140 log condition holds, and record the change as a `system.config` audit event
```

---

## 5. U2: A query-string token would leak into host access logs

**Why**: FR-049 keeps the token out of the app's logs, but a host or load balancer records the full request address
(including the query string) in its own access logs, outside the app's scrubbing. No task covers this.

### 5a. `api-security.md` section 4, query-string bullet: append

Old (end of bullet): `...and enabling the setting is itself a recorded configuration event.`

New (end of bullet): `...and enabling the setting is itself a recorded configuration event. It may be enabled only while the hosting layer's access logs are turned off or strip the query string, checked on the live URL before the option is turned on.`

### 5b. `tasks.md` T140: append

Old (tail): `...fall back to the kit's Cloud Run route if this exceeds one hour; record the choice in DECISIONS.md`

New (tail): `...fall back to the kit's Cloud Run route if this exceeds one hour; record the choice in DECISIONS.md. Turn off, or configure to strip the query string from, the host and load-balancer access logs before `ALLOW_TOKEN_IN_QUERY` is ever enabled, and check on the live URL that a test token sent in the query appears in no host log`

### 5c. `quickstart.md` step 2a: add a check

New line to add at the end of step 2a:
```text
- If the query-token option is enabled: send one request with a throwaway application token in the query and confirm the token does not appear in the app's logs, the audit trail or the host's access logs; then revoke that token.
```

---

## 6. G1: Constrained fields without an explicit citation

**Why**: four constrained fields in `data-model.md` have no explicit `data-model.md` + `Entity.field` citation in an
implementing task.

### 6a. `tasks.md` T079

Old: `...checks of `Credential.iss`, `Credential.aud`, `Credential.exp`, `Credential.nbf`, maximum lifetime...`

New: `...checks of `Credential.iss`, `Credential.aud`, `Credential.iat`, `Credential.exp`, `Credential.nbf`, `Credential.alg` (pinned to the allowed list), maximum lifetime...`

### 6b. `tasks.md` T036

Old: `...assign data-model.md `Document record.effective_from`, ...`

New: `...assign data-model.md `Document record.doc_id` (stable id from the file name), `Document record.version`, `Document record.effective_from`, ...`

---

## 7. Not included here (medium and low findings)

I3, I4, I2, D1, C3, G2 to G7, U3 to U7, A1, A2, I5 are not in this proposal. They can follow in a second pass or be
fixed during implementation under the spec-change rule. The most useful of them to do next, because they are quick and
change what is built: I2 (reword T061), C3 (US2 independent test uses the dev split), G2 (tasks for SC-008 and SC-009).

## 8. Checks I will run after applying

- Task IDs still run T001 to T147 in sequence and every line keeps the checklist format.
- `contracts/ask-api.openapi.yaml` still parses.
- No stale phrases: "role in the request is trusted", "Authorisation from request" (excluding the intentional historical mentions).
- The edited constitution version, date and Sync Impact Report agree.
- `git diff` shows only the documents named above.
