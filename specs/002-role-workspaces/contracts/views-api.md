# Contract: View and account endpoints

All routes need a signed **user-type** token (views) or **administrator-type** token (accounts). Application tokens are refused. Every response is `Cache-Control: no-store` and carries `X-Request-Id`. A denied or missing resource returns the **same** `404 {"detail":"Not available"}`. A wrong-type or missing token returns the existing identical `401`.

## Read-only views (customer, executive, manager)

| Method and path | Roles | Purpose |
|---|---|---|
| `GET /view/me` | all user roles | Identity shown in the shell: id, role, session expiry. No data. |
| `GET /view/claims?status=&city=&garage=&from=&to=&q=&sort=&page=&page_size=` | customer (own only; filters limited to status and dates), executive, manager | Paged claim summaries and `total`. `q` matches a claim or policy number exactly or by prefix. |
| `GET /view/claims/{claim_no}` | customer (own), executive, manager | Claim detail with the sections allowed for the role (data-model.md). |
| `GET /view/summary` | manager | Counts by status and city, referred claims by age. |
| `GET /view/waiting?sort=&page=` | manager | Claims waiting for a manager, with approver and waiting time. |
| `GET /view/garages/{garage_id}?on=` | executive, manager | Garage network status on a date with basis and source. |
| `GET /source?source=` (existing) | all user roles | Clause or table-row text for a citation. |
| `POST /ask` (existing, optional `context.claim_no`) | all user roles | Assistant answers with the claim in context. |

Limits: `page_size` default 25, maximum 50; unknown filter or sort values are `422`; at most one filter value per field.

## Administrator monitoring (existing routes, folded into the workspace)

`GET /audit/usage`, `/audit/verify`, `/audit/register`, `/audit/events`, `/audit/requests/{id}`, `/audit/caller`, `/logs`, plus new `GET /admin/overview` (service health, cost against cap, request counts, alert list, chain status summary, all from audit and health data; no claim data).

## Account management (administrator only)

| Method and path | Purpose | Notes |
|---|---|---|
| `GET /admin/accounts` | List accounts | No hash or salt, ever |
| `POST /admin/accounts` | Create `{id, typ, role}` | Returns the temporary password **once** in this response only |
| `POST /admin/accounts/{id}/disable` and `/enable` | Disable or enable | Refuses the last enabled administrator |
| `POST /admin/accounts/{id}/reset-password` | New temporary password | Shown once; sets `must_change` and ends sessions |
| `POST /admin/accounts/{id}/end-sessions` | Sets `sessions_valid_after` to now | |
| `POST /auth/change-password` | Any signed-in person changes their own password | Needs the current password; enforces policy; failing rule named |

Rate limits and lockouts reuse the existing login throttles. Every call is an `account.action` audit event.

## Errors

`401` identical for every credential defect; `403` identity mismatch; `404 Not available` for missing or not permitted; `422` for invalid parameters, naming the parameter, never echoing record data; `429` with `Retry-After`.
