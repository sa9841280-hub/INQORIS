# INQORIS public API reference

This document describes the HTTP API that this build serves. The route table in
`src/chaosmind/collab/api.py` is the source of truth, and
`GET /api/v1/openapi.json` serves a generated OpenAPI 3.0.3 document for every
route.

## Versioning

| Surface | Prefix | Behaviour |
| --- | --- | --- |
| Public, versioned | `/api/v1/...` | Resolves to the same handler as `/api/...` |
| Legacy | `/api/...` | Unchanged, still served |

- Every response, success or error, carries `X-Inqoris-API-Version: v1`.
- `GET /api/v1/version` returns the served version, the supported versions and
  both prefixes.
- An unknown version, for example `/api/v2/projects`, returns HTTP 404 with
  error code `unsupported_api_version` and the supported version list. It is
  never treated as a missing resource.
- `GET /api/v1/openapi.json` returns the generated document. It needs no token.

## Authentication

- `POST /api/v1/auth/register` creates a user and returns a session token.
- `POST /api/v1/auth/login` with `identifier` and `password` returns a session
  token.
- Send the token as `Authorization: Bearer <token>`.
- `POST /api/v1/auth/logout` revokes the current session.
  `POST /api/v1/auth/logout-all` revokes every session of the user.
- Tokens are stored hashed. A session expires after the configured TTL (86400
  seconds by default).
- Routes declare one of three auth modes: `required`, `optional` or `none`. The
  OpenAPI document lists the mode of every route through its `security` field.

## Response shapes

- A resource reply is a JSON object. Most create calls return the resource
  itself; a few return an envelope such as `{"run": {...}}` or
  `{"extension": {...}}`. The SDK hides that difference.
- List calls return a named array plus `total` where the service supports
  paging, for example `{"projects": [...], "total": 3, "limit": 50,
  "offset": 0}`.
- Errors always use one envelope:

```json
{"error": {"code": "validation_error", "message": "name is required",
           "details": {"field": "name"}}}
```

`details` is optional and appears only when the service has extra information.

## Error catalogue

| Status | Code | Meaning |
| --- | --- | --- |
| 400 | `validation_error` | The request is not valid |
| 401 | `unauthorized` | Missing, invalid, expired or revoked session |
| 403 | `forbidden` | Authenticated but not permitted |
| 404 | `not_found` | Missing, or not visible to this caller |
| 404 | `unsupported_api_version` | The version prefix is not served |
| 405 | `method_not_allowed` | The path exists for another method |
| 409 | `conflict` | Conflicts with current state |
| 409 | `version_conflict` | Optimistic concurrency clash |
| 413 | `payload_too_large` | Body or upload too large |
| 422 | `agent_contract_error` | Agent output breaks its contract |
| 422 | `capability_unavailable` | The requested capability is not supported in this build |
| 429 | `rate_limited` | Too many requests |
| 500 | `internal_error` | The server could not handle the request |
| 503 | `provider_unavailable` | No provider transport is configured |

The catalogue lives in `src/chaosmind/collab/public_api.py` as
`ERROR_CATALOGUE`. A test checks that the status of each error class matches it.

## Rate limiting

The server applies one in-memory token bucket per client address, method and
path. The default is 120 requests per minute with a burst of 30. A refused
request returns 429 `rate_limited`. The SDK retries 429 within its retry budget.

## Pagination

`GET /api/v1/projects` and `GET /api/v1/investigations` accept `limit` and
`offset`. `limit` is clamped to 1..100. `total` in the reply is the full count
for the query, so a client can page without guessing. `GET
/api/v1/investigations` also requires `project`.

## Operation groups used by the SDK

All paths below are relative to `/api/v1`. Every one is authenticated except
where noted.

| Method | Path | Operation |
| --- | --- | --- |
| GET | `/version` | Served API version (no auth) |
| GET | `/openapi.json` | Generated OpenAPI document (no auth) |
| GET | `/health` | Liveness and schema version (no auth) |
| POST | `/auth/register` | Create a user and a session (no auth) |
| POST | `/auth/login` | Sign in (no auth) |
| POST | `/auth/logout` | Revoke the current session |
| GET | `/auth/me` | Current user |
| POST | `/projects` | Create a project (the problem container) |
| GET | `/projects` | List projects, paged |
| GET | `/projects/{project}` | Read one project |
| POST | `/projects/{project}/investigations` | Run an investigation |
| GET | `/investigations/{id}` | Read an investigation record |
| GET | `/investigations?project=...` | List investigations, paged |
| GET | `/investigations/{id}/evidence` | Evidence with provenance plus manual entries (Round 58) |
| POST | `/investigations/{id}/evidence` | Add durable manual evidence entry (Round 58, live) |
| GET | `/investigations/{id}/findings` | Findings from stored run plus manual entries (Rounds 56 & 58, live) |
| POST | `/investigations/{id}/findings` | Add durable manual finding entry (Round 58, live) |
| GET | `/agents/adapters` | Registered agent adapters |
| POST | `/agents` | Register an agent |
| GET | `/agents` | List agents |
| POST | `/projects/{project}/orchestrations` | Create an orchestration |
| POST | `/orchestrations/{id}/run` | Run an orchestration |
| GET | `/orchestrations/{id}/result` | Stored result and digest |
| GET | `/orchestrations/{id}/report` | Markdown report |
| POST | `/organizations/{org}/extensions` | Register an extension manifest |
| GET | `/organizations/{org}/extensions` | List extensions |
| GET | `/extensions/{id}` | Read one extension |
| POST | `/extensions/{id}/activate` | Activate |
| POST | `/extensions/{id}/deactivate` | Deactivate |

## Investigation evidence and findings availability

All four investigation evidence/findings routes are **live** (schema stays `32`, using self-bootstrapping tables `investigation_manual_evidence` and `investigation_manual_findings`):

| Method & path | Status | Notes |
| --- | --- | --- |
| `GET /api/v1/investigations/{id}/evidence` | **Live (`200`)** | Returns recorded `evidence`, `final`, `provenance`, plus `manual_evidence` and `manual_evidence_count` (auth + viewer scope). |
| `POST /api/v1/investigations/{id}/evidence` | **Live (`201`, Round 58)** | Stores a manual evidence row (`summary` required; optional `evidence_type`, `source_ref`, `detail`). Enforces auth (`401`), outsider hiding (`404`), contributor role (`403`), and writes `investigation.evidence_added` audit event. |
| `GET /api/v1/investigations/{id}/findings` | **Live (`200`, Rounds 56 & 58)** | Returns run-synthesized entries (`source: "investigation_record"`) merged with manual entries (`source: "manual"`), plus `count`, `manual_count`, and `provenance` (auth + viewer scope). |
| `POST /api/v1/investigations/{id}/findings` | **Live (`201`, Round 58)** | Stores a manual finding row (`summary` required; optional `finding_type`, `severity` in `info|low|medium|high|critical`, `evidence_refs`, `detail`). Enforces auth (`401`), outsider hiding (`404`), contributor role (`403`), and writes `investigation.finding_added` audit event. |

## Workflow execution API

- `POST /api/projects/{project}/executions` accepts a project id or a project slug and resolves it to the real project id before it stores the row. An unknown project returns 404 `not_found`. A reference that is not a valid project id or slug shape returns 400 `validation_error`. A database constraint error is not returned as 500.
- The create body accepts an optional boolean `async`, default `false`. A value that is not a boolean returns 400 `validation_error`. Any other unknown top-level key is still refused with 400 `validation_error`.
- With `async: true` the create returns 202 and the same item body as a sync create. The row is stored `queued` and is not run inside the request. A sync create returns 201 for a new row and 200 for an idempotent replay, as before.
- A background worker claims one `queued` row with one conditional `UPDATE ... WHERE id = ? AND status = 'queued'` inside an immediate transaction. Exactly one claimant sees a row count of one and runs the job. A second claimant gets no row and skips it. `POST /api/executions/{id}/run` stays synchronous and unchanged.
- A `queued` row survives a restart. The next worker run, or `POST /api/executions/{id}/recover`, picks it up. `GET /api/executions/{id}` shows `queued`, `running`, `succeeded` or `failed` with the stored result or error.
- The create body accepts an optional `operation` string, default `workflow.execution`. An operation name that is not registered returns 400 `validation_error`, and the message lists the known operation names. The create response includes `operation`.
- `GET /api/projects/{project}/executions` accepts a project id or slug. Each item has `id`, `status`, `attempt_count`, `created_at`, `operation`, `failure_code`, `max_attempts` and `error`. `error` is a short one-line string from the stored error JSON, or `null`.
- `GET /api/executions/{id}` returns the same item fields plus `project_id` and `domain`.
- The run route, the worker and retry use the operation name stored on the row. Schema version 29 adds `workflow_executions.operation`.
- Registered operations are `workflow.execution` (default), `code.review.static`, `code.review.report` and `workflow.code.review`. `code.review.static` reviews a Python source tree through `analyze_program`: the request is `{"root": "<absolute directory>", "files": ["relative/path.py", ...], "max_findings": 200}`. `files` and `max_findings` are optional. The root must resolve inside `CHAOSMIND_ANALYSIS_ROOTS` (split with `os.pathsep`, default current working directory). An invalid request returns 400 `validation_error` with one clear message per error. The result is stored in the execution's `result_json` with `summary`, `findings`, `provenance`, `limits` and `generated_at`. Provenance is kept in the result JSON only because the collab layer has no generic per-execution evidence table. `code.review.report` writes a Markdown report from a stored `code.review.static` result into `out_dir` inside the allowed base.
- `workflow.code.review` runs the two-step workflow `code.review`: step `review` uses `code.review.static`, then step `report` uses `code.review.report` with the stored review output. The request is `{"root": "<absolute directory>", "out_dir": "<absolute directory>", "files": [...], "max_findings": 200, "title": "optional string"}`; `files`, `max_findings` and `title` are optional and both directories must resolve inside `CHAOSMIND_ANALYSIS_ROOTS`. The result `result_json` contains `workflow`, `status`, `steps`, `report_path`, `report_sha256`, `summary`, `findings` and `generated_at`. Schema version 30 adds `workflow_execution_steps`.
- `GET /api/executions/{id}/steps` returns the ordered step rows as `{"execution_id": ..., "steps": [...], "count": n}`. Each row has `step_name`, `operation`, `status` (`pending`, `succeeded`, `failed` or `skipped`), `attempt`, `error`, `started_at` and `finished_at`; the large `input_json` and `output_json` bodies are omitted. A non-workflow execution returns an empty `steps` list. Unknown execution returns 404 `not_found`.
- Workflow retry resumes a failed execution. A step already `succeeded` in that execution is not run again; its stored output is reused. The failed step runs again with its attempt incremented, and later skipped steps can then run. If a step fails, the execution ends `failed` with a message that names the failed step and later steps are recorded `skipped`. See `docs/OPERATIONS.md` for the workflow contract and examples.

## Execution audit trail

Each successful execution write route adds one row to `activity_events`, through the same writer the rest of the platform uses.

| Route | Action | Target |
| --- | --- | --- |
| POST `/api/projects/{p}/executions` | `execution.created` | `execution`, the new id |
| POST `/api/executions/{id}/run` | `execution.run` | `execution`, the id |
| POST `/api/executions/{id}/retry` | `execution.retried` | `execution`, the id |
| POST `/api/projects/{p}/executions/recover` | `execution.recovered` | `project`, the project id |
| POST `/api/projects/{p}/executions/reconcile` | `execution.reconciled` | `project`, the project id |
| POST `/api/workflow-executions/recover` | `execution.recovered` | `execution_key` |
| POST `/api/workflow-executions/reconcile` | `execution.reconciled` | `execution_key`, `scope:type:key` |
| POST `/api/workflow-executions/retry` | `execution.retried` | `execution_key`, `scope:type:key` |

A row holds the action, `actor_id` from the session, `project_id` when the target names a project, the target id, a short `summary` and `metadata_json`. The metadata holds `outcome`, and for the key routes the `scope_id`, the count or the attempt number. No token, password or file path is written. A body field such as `actor_id` or `reconciled_by` never sets the actor.

A refused request (400, 403 or 404) writes no row. The project activity feed shows these rows through `GET /api/projects/{project}/activity`.

## Execution route permissions

Every execution and workflow route needs a session. Without one the API answers 401.

- Read routes need the viewer role on the execution's project: `GET /api/executions/{id}`, `GET /api/executions/{id}/steps` and `GET /api/projects/{project}/executions`. A caller with no project role gets 403, except on a public project, which any signed-in user may read.
- Write routes need the contributor role: `POST /api/projects/{project}/executions`, `POST /api/executions/{id}/run`, `POST /api/executions/{id}/retry`, `POST /api/projects/{project}/executions/recover` and `POST /api/projects/{project}/executions/reconcile`. A viewer or a non-member gets 403.
- The project recover and reconcile routes change stale rows of the named project only.
- The key routes `POST /api/workflow-executions/reconcile`, `/retry` and `/recover` take `scope_id` in the body. A `scope_id` that names a real project needs the contributor role on that project. Any other `scope_id` is an idempotency scope, not project data. `/recover` skips every scope that names a project the caller cannot contribute to, so its `count` can be 0 for that caller.
- The actor of `POST /api/workflow-executions/reconcile` is the session user. A `reconciled_by` value in the body is ignored.

## Recovery states and migration checks

- `POST /api/workflow-executions/recover` marks stale `in_progress` idempotency keys `abandoned`. A `timeout_seconds` of 0 or less means every `in_progress` key is stale now; for that case the route does not compare two wall clock readings, so a clock step cannot hide a stale row. A positive timeout still compares the key's `created_at` with the clock.
- `recover_stale_executions` moves a stale `running` lifecycle execution to `unknown` with error `{"reason": "stale heartbeat"}`. `unknown` means the outcome is not known. The retry route refuses it; an operator must reconcile it.
- A fresh database migrates to schema version 32. The execution feature needs `workflow_executions`, `workflow_execution_steps`, `workflow_execution_keys` and `problem_workflows`. A database at version 28, 29, 30 or 31 upgrades to 32 and keeps its existing execution rows; version 29 rows keep their `operation` value, version 28 rows get the default `workflow.execution`, and every older row gets `parent_execution_id` NULL. Migration 31 adds `workflow_executions.parent_execution_id` and the index `idx_workflow_executions_parent`. Migration 32 rebuilds `workflow_execution_keys` so `created_at` and `expires_at` are `REAL NOT NULL` Unix timestamps, rejecting invalid or `NULL` values and rolling back atomically with `schema_migrations`.

## Execution lineage

- `POST /api/projects/{project}/executions` takes an optional `parent_execution_id`. The parent must exist (404 when it does not), must sit in the same project (400), must not form a cycle (400) and must not push the new row past depth 8 (400). A refused request reserves no idempotency key.
- The depth rule: the parent chain may hold at most 7 ancestors, so the new row sits at depth 8 or less. The arithmetic is `ancestors > 7`, which refuses the ninth level.
- The cycle rule: the server walks up from the parent and refuses the request when it meets the same id twice. A new row can never point at itself, so a cycle only appears in damaged data; the walk still refuses it.
- The create, get and list responses carry `parent_execution_id`.
- `GET /api/executions/{id}/children` needs the viewer role on the execution's project and returns the direct children with `id`, `operation`, `status`, `attempt_count` and `created_at`. It is a read and writes no audit row.
- The workflow engine records steps in `workflow_execution_steps`. It does not create one execution per step, so no engine path sets a parent today.

## Workspace execution UI

- The Executions tab lists a project's executions with an Operation column from the list route. Click a row to open the detail panel: id, operation, status, attempts (`attempt_count` / `max_attempts`), failure code, error, and the steps from `GET /api/executions/{id}/steps` (step name, status, attempt, `started_at`, `finished_at`, error). An execution with no steps shows a `no steps` line.
- Retry shows on failed rows only. Retry reloads the list and the open detail panel.
- The detail panel shows the execution's `parent_execution_id` (or `none`) and a Children table loaded from `GET /api/executions/{id}/children` (or `no children`). The earlier placeholder sentence saying no parent or child link is stored has been removed.
- All rendered text comes from the server and is inserted with `textContent`. Server text is never assigned as HTML.
- `scripts/ui_check.mjs` runs a headless Chrome check. With no arguments it starts a real server on a temp database, seeds two runs, starts headless Chrome, and then proves the operation text, the detail panel steps of a `workflow.code.review` execution, Retry on failed rows only, text escaping of an error that contains HTML, and the lineage: it starts a root run and a child run from the create form, checks the parent line on the child, checks the children table on the root, and fails if the old gap sentence appears. It prints `UI_EXIT=0` and a screenshot path. With `--url`, `--project`, `--user`, `--password` and `--cdp` it uses a server and a browser you started yourself.
- `GET /api/operations` returns the operation registry names as `{"operations": [...]}`. The Executions tab fills its create form select from this route. The form posts to `POST /api/projects/{project}/executions` with an optional `parent_execution_id`, then reloads the table and opens the new run. The detail panel shows a parent line and a children table from `GET /api/executions/{id}/children`.

## Tenant boundaries

- A project, an organization, an investigation and an extension belong to one
  owner and, optionally, one organization.
- A caller who is not a member gets `not_found` for a private resource, not
  `forbidden`. The API does not confirm that a private id exists.
- Extension registry operations require organization membership. Registration,
  activation and deactivation require the `admin` role.

## Request limits

- JSON bodies must be objects. A non-object body returns 400
  `validation_error`.
- The server refuses a body larger than the API maximum, which is derived from
  the upload limit, with 413 `payload_too_large`.
- An extension manifest is capped at 16 KiB, its config at 64 KiB and its
  metadata at 4 KiB.

## Inherited investigation routes without storage in this build

No route in this build answers `501 not_implemented`. Three inherited routes
remain registered, enforce session auth (`401`), project visibility (`404` when
missing or not visible to the caller) and write role (`403` for viewers on
`POST`), and return `422 capability_unavailable` for authorized callers on an
existing investigation:

- `POST /investigations/{id}/evidence` — manual investigation evidence is not
  supported; evidence is recorded by the domain run. Link existing items via
  `POST /api/v1/investigations/{id}/refs`.
- `POST /investigations/{id}/findings` — manual investigation findings are not
  supported; findings are reported through synthesis.
- `GET /investigations/{id}/findings` — investigations do not store a separate
  findings list; read recorded evidence via `GET /api/v1/investigations/{id}/evidence`
  or orchestration findings via `GET /api/v1/orchestrations/{run_id}/findings`.
