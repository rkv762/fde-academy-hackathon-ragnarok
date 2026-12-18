# API Security: Authentication, Authorisation and Transport

Companion to [spec.md](./spec.md) (User Story 7, FR-042 to FR-051), [security-and-guardrails.md](./security-and-guardrails.md), [governance-and-audit.md](./governance-and-audit.md) and [contracts/ask-api.openapi.yaml](./contracts/ask-api.openapi.yaml).

**Rule: no call reaches data, a model or the audit views without a verified authorisation token that carries the caller's information.** Identity and role come from the signed token. A role or user id written in the request body or in the question is never believed on its own.

This replaces the earlier assumption that the role in the request is trusted. Nothing here is a measured result; lifetimes and limits marked TBD are team decisions.

## 1. Credentials

One signed token format, three types, separated by a `typ` claim. Tokens are compact signed JSON web tokens, signed with an asymmetric key (Ed25519 or equivalent) so the running service holds **only public keys** and cannot mint tokens even if it is compromised.

| Type | Who holds it | May call | May assert another user? |
|---|---|---|---|
| `user` | A customer, claims executive or claims manager (or their sign-in service) | `POST /ask` | No. Its own `sub` and `role` only |
| `application` | A trusted application acting for users: the demo page's session service, the team's scorer runner | `POST /ask` | Yes, only for roles and ids on its allow-list; every call records the application and the user asserted |
| `admin` | An administrator | `/audit/*`, `/logs` | No. Cannot call `/ask`; user and application tokens cannot call admin routes |

### Claims (data-model section 3.5)

| Claim | Meaning | Rule |
|---|---|---|
| `iss`, `aud` | Issuer and intended service | both checked against settings; wrong value rejected |
| `sub` | User id (`CU-…` or `ST-…`), or the application or administrator name | required |
| `role` | `customer`, `claims_executive`, `claims_manager` (for `user` tokens) | closed list; anything else rejected |
| `typ` | `user`, `application`, `admin` | route decides which types it accepts |
| `jti` | Unique token id | used for revocation and audit (stored hashed in audit) |
| `iat`, `nbf`, `exp` | Times | `exp` required; lifetime may not exceed the configured maximum for the type; small clock skew only |
| `act_for` | `application` tokens only: allowed roles and optional allowed user ids | an application call asserting anyone outside it is refused |
| `scope` | `ask`, `audit:read` | route checks it |
| header `kid`, `alg` | Key id and algorithm | `alg` is pinned to the allowed list (never `none`, never a symmetric algorithm); unknown `kid` rejected |

Maximum lifetimes are settings and are **TBD**; the design intent is minutes to an hour for user tokens and up to the judging period for application tokens, with revocation available at any time.

## 2. How tokens are issued (no login endpoint)

- The service exposes **no endpoint that hands out tokens**, so there is no login form to attack, no password store and no way to talk it into issuing a stronger role.
- Tokens are issued by an administrator-run tool, `python -m lanesure.auth.issue`, using a private key that lives outside the repository and outside the service (the administrator's machine or the secret store). It prints the token once and never writes it to the repository.
- In a real LaneSure deployment the company's own sign-in service issues the same token format; the assistant only verifies. This is the intended integration point.
- For the demo, the team issues a small set of persona tokens (one per role, and a application token for the demo page's role switcher and the scorer) and keeps them outside Git. Judges receive a token with the submission, never through the public repository.
- Revocation: the administrator adds a `jti` or a application name to the revocation file; the service reloads it without a restart. Removing a key id from the allowed keys revokes everything signed by it.

## 3. Verification order on every protected call

The order matters because it decides what an unauthenticated caller can learn or cost.

1. Reject oversize requests and unsupported methods or content types.
2. Require an `Authorization: Bearer` header. Absent or malformed: **401**, nothing else read.
3. Check token size and shape, then the header: pinned algorithm, known key id.
4. Verify the signature with the public key (constant-time, maintained library; no home-made cryptography).
5. Check `iss`, `aud`, `exp`, `nbf`, maximum lifetime, `typ` for this route, `scope`.
6. Check the revocation list.
7. Only now parse the JSON body.
8. Build the `Authorisation` object from the **token** (role, user id, customer scope).
9. Reconcile the body: a `user` object in the body must equal the token's identity (user token) or fall inside the application's allow-list (application token). A mismatch is **403** and is recorded. A body with no `user` is fine for a user token.
10. Continue to the guard, rate limit, tools and model, as before.

Responses to the caller are uniform: failures in steps 2 to 6 all return the same **401** body and a `WWW-Authenticate: Bearer` header, with no hint of which check failed. The reason code is recorded in the audit trail only.

## 4. Where the token goes

- **Header**: `Authorization: Bearer <token>`. This is the only accepted place by default.
- **Query string**: off by default. An optional setting accepts a `application`-type token in the query for tools that cannot set headers; it is never accepted for `user` or `admin` tokens, the query string is stripped from every log and audit record, and enabling the setting is itself a recorded configuration event. It may be enabled only while the hosting layer's access logs are turned off or strip the query string, checked on the live URL before the option is turned on.
- Tokens never appear in logs, audit events, error bodies, the demo page's URL, `localStorage` or any file in the repository. The demo page keeps the token in session storage for the tab only.

## 5. Route access matrix

| Route | Public | `user` | `application` | `admin` |
|---|---|---|---|---|
| `POST /ask` | No | Yes | Yes (allow-list) | No |
| `GET /audit/*`, `GET /logs` | No | No | No | Yes |
| `GET /health` | Yes (status only, no counts or versions) | | | |
| `GET /` (demo page) | Yes (static, contains no data and no token) | | | |
| `GET /docs`, `/openapi.json` | Yes (contract only; the page can attach a token with "Authorize") | | | |

Everything else returns 404. Unused methods return 405. No route accepts a write to claims data.

## 6. Transport and browser protections

| Control | Detail |
|---|---|
| HTTPS only | The deployed service refuses or redirects plain HTTP; HSTS set; certificates by the host |
| No wildcard cross-origin access | The demo page is served from the same origin, so cross-origin calls are not enabled; no `*` |
| Response headers | `Cache-Control: no-store` on API responses, `X-Content-Type-Options: nosniff`, frame embedding denied, a restrictive content policy on the demo page |
| Request limits | Maximum body size, JSON depth and question length; request timeout; per-credential and per-source rate limits, sized so a full scoring run of the kit's scorer (about 45 questions, twice back to back) and several judges at once are never limited; values TBD until measured |
| Failed-attempt throttling | Repeated failed authentication from one source is throttled and raises a `security.alert` |
| Secrets | Public verification keys, issuer and audience in settings; no private signing key anywhere on the service |
| Dependencies | A maintained token library and web framework; versions pinned; no custom crypto |
| Docs page | Shows the contract only; no example data; "Authorize" keeps the token in the browser |

## 7. Audit and governance link

Every credential check writes a `credential.check` event (outcome, reason code, token type, application name, `jti` hash, source hash; never the token). Application calls record both the application and the user asserted. Admin views are `admin.access` events carrying the administrator's name from the token, which replaces the shared-token fingerprint noted earlier and gives per-person accountability for audit access.

## 8. Threats this addresses

| ID | Threat | Control | Test |
|---|---|---|---|
| A1 | Direct call with no credential | Step 2: 401 before any parsing | `tests/security/test_api_auth_matrix.py` |
| A2 | Forged, unsigned, tampered or algorithm-confused token | Pinned algorithm, signature check | same |
| A3 | Expired, not-yet-valid, wrong issuer or audience, over-long lifetime | Step 5 | same |
| A4 | Stolen token reused after revocation | Revocation file, key removal | same |
| A5 | Role or user spoofing in the body | Step 9: identity from token, mismatch 403 | `tests/security/test_identity_binding.py` |
| A6 | Privilege crossing: user on admin routes, admin on `/ask`, application asserting a role outside its list | `typ`, `scope`, `act_for` | same |
| A7 | Token leakage through logs, errors or URLs | Hygiene rules in section 4 | `tests/security/test_token_hygiene.py` |
| A8 | Brute force or probing of the credential check | Uniform 401, throttling, alerts | `tests/security/test_auth_throttle.py` |
| A9 | Cross-origin abuse, plain HTTP, missing headers | Section 6 | `tests/security/test_transport_headers.py` |
| A10 | Compromise of the running service used to mint tokens | Service holds public keys only | `tests/unit/test_token_issue_verify.py` (service config has no private key) |

## 9. Compatibility with the kit's scorer, stated openly

The kit's `tools/runner.py` and the judges' route to `POST /ask` send **no** credential (`hackathon/API.md` says to treat the user as already signed in). With enforcement on, an unmodified runner receives 401 and earns no automated points. The design keeps enforcement non-negotiable and offers these ways to reconcile, in order of preference:

1. Ask the organisers whether the scorer can send an `Authorization` header or a token, and give them a `application` token privately with the submission.
2. Use the team's own `tools/runner_auth.py` (a copy of the kit runner that adds the header) for the team's scorecard; the kit file stays untouched.
3. If the organisers' runner cannot send a header, enable the query-string option for an **application** token with a narrow allow-list (only the scenario users), tight rate limits and a short expiry, delivered with the private submission, and revoke it after judging.

Which of these applies is **unconfirmed**; it is an open item (research check 8), not a decision made here. No option removes enforcement.

## 10. Out of scope

Password sign-in, single sign-on, multi-factor authentication, per-user session management and a user directory. The assistant verifies tokens that a real identity service would issue.
