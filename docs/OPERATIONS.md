# INQORIS operations

An operation is a named unit of work that runs through the execution lifecycle.
The contract and registry live in `src/chaosmind/collab/operations.py`.

## Operation contract

An operation is a class derived from `Operation` with:

- `name`: a non-empty unique string.
- `validate(request) -> list[str]`: returns human readable error strings. An
  empty list means the request is valid. Use one clear message per error.
- `run(context, request) -> dict`: runs the work and returns a JSON-serializable
  result dict. Raise a clear exception for a fatal error; the lifecycle records
  the execution row as `failed` with the error message.

The registry functions are `register(operation)`, `get(name)` and `names()`.
`get(name)` raises `LookupError` with the known operation names in the message
when the name is not registered.

An execution stores its operation name in `workflow_executions.operation`.
`create_execution(..., operation="workflow.execution")` validates the name
against the registry. `run_execution` loads the stored name and calls
`get_operation(<stored name>)`; retry and the background worker use the same
stored name with no signature changes. When the runner is `None`, the operation
request is validated before the execution row is claimed. The result dict is
stored in `workflow_executions.result_json`. A `problem_workflows` row is
written only by the `workflow.execution` operation.

## How to write an operation

1. Create a module in `src/chaosmind/collab/` with a class derived from
   `Operation`.
2. Set a unique `name`.
3. Implement `validate` with one clear message for each invalid condition.
4. Implement `run` with the real service functions. Return a dict with plain
   JSON values. Do not store secrets or objects that cannot be serialized.
5. Call `register(YourOperation())` at module import.
6. Import the module in `operations.py` next to the existing registration so
   the operation is registered when the platform imports the registry.

Rules for operations:

- Validate before doing work. Do not use a different validation path in `run`.
- Raise a clear exception for a missing or unreadable required resource so the
  execution row records a readable failure.
- Keep fatal errors and skippable items separate; a bad input file can go into
  a result list such as `limits.skipped` when the operation contract says so.
- Do not add a new HTTP route for an operation. Create an execution with
  `"operation": "<name>"` and use the existing run, retry and worker paths.

## `code.review.static`

Module: `src/chaosmind/collab/operations_code_review.py`.

This operation performs a static review of a Python source tree. It uses the
real `chaosmind.analysis.cross_file.analyze_program` function. That function
calls `analyze_tree` from `chaosmind.analysis.static_reasoning` first and then
adds cross-file evidence from the program graph. `analyze_program` is used for
every file count, including one file, so the output has one consistent shape
and includes cross-file evidence for a package.

### Request

```json
{
  "root": "<repo-root>/src/chaosmind/analysis",
  "files": ["cross_file.py", "static_reasoning.py"],
  "max_findings": 200
}
```

- `root` (required): an absolute path to an existing directory.
- `files` (optional): a list of relative `.py` paths under `root`. When it is
  omitted, the operation discovers every `.py` file under `root`, sorts the
  paths, uses at most 200 files, and sets `limits.files_truncated` to `true`
  when more than 200 files were found.
- `max_findings` (optional): an integer from 1 to 500. The default is 200.

`validate` refuses, with one clear message per error: a non-object request; an
unknown key (the message names the key); a missing or empty `root`; a relative
`root`; a `root` that is not an existing directory; a `root` outside the allowed
base; `files` that is not a list; an absolute file path; a path with a `..`
segment; more than 200 files; a file that is not `.py`; and `max_findings` that
is not an integer from 1 to 500 (booleans are refused).

The allowed base is the set of directories in the `CHAOSMIND_ANALYSIS_ROOTS`
environment variable, split with `os.pathsep`. When the variable is unset, the
allowed base is the current working directory of the process. Real resolved
paths are compared, so a symlink or `..` cannot escape the allowed base.

### Response

The result dict has these keys:

- `summary`: `files_analyzed`, `findings` (all findings found, before the cap),
  `by_severity` and `analysis` (the analysis function name, `analyze_program`).
- `findings`: a list of `id`, `severity`, `kind`, `file`, `line`, `message`.
  `severity` is `high` for direct evidence, `medium` for inferred evidence and
  `low` for heuristic evidence. Findings are ordered by severity, file, line and
  id, and then capped at `max_findings`.
- `provenance`: `root` (the resolved root) and `files`, each with `path`,
  `sha256` and `bytes`.
- `limits`: `max_files` (200), `max_findings`, `files_truncated`,
  `findings_truncated` and `skipped`. Each skipped item has `path` and `reason`.
  A file that cannot be decoded, for example invalid UTF-8, goes into `skipped`
  and does not fail the run.
- `generated_at`: ISO 8601 UTC timestamp.

Real response values from a demo run against `src/chaosmind/analysis` through
the HTTP execution lifecycle (`operation: "code.review.static"`, request
`{"root": "<repo-root>/src/chaosmind/analysis"}`):

```json
{
  "summary": {
    "analysis": "analyze_program",
    "by_severity": {"high": 0, "low": 0, "medium": 0},
    "files_analyzed": 6,
    "findings": 0
  },
  "limits": {
    "files_truncated": false,
    "findings_truncated": false,
    "max_files": 200,
    "max_findings": 200,
    "skipped": []
  },
  "findings": [],
  "provenance": {
    "root": "<repo-root>/src/chaosmind/analysis",
    "files": [
      {"bytes": 107, "path": "__init__.py", "sha256": "f53546a78f40221961229e162a9900d790574751347ff939fa38856ba3303116"},
      {"bytes": 13164, "path": "cross_file.py", "sha256": "3d73b9cadb43fe8927421d3cb8b7d3854a0157ea439a2c8b493d1cdef0e16017"},
      {"bytes": 37144, "path": "program_graph.py", "sha256": "dd046446e9f10afa746b39da5635e16107224bf80708d853ead78142313c43fe"},
      {"bytes": 10510, "path": "safety.py", "sha256": "d48a73e0884e7439652c279a319ad2aad573a2f1d87eb39ebc428f2306382d44"},
      {"bytes": 6977, "path": "source.py", "sha256": "3f46258c4d6cb0587713e980a6cd982e0b628c095879ab4f4ee8125d06576d85"},
      {"bytes": 33213, "path": "static_reasoning.py", "sha256": "a79b3d6db544760b556eb797ccec0c4316173700a5228423d1aa9f1bf77e7815"}
    ]
  },
  "generated_at": "2026-12-25T03:04:33Z"
}
```

Real finding from the test fixture (`pkg/app.py` calls the imported `add` with
one argument):

```json
{
  "file": "pkg/app.py",
  "id": "cross_file_call_binding|pkg/app.py|5|5|total|missing required argument 'right'",
  "kind": "cross_file_call_binding",
  "line": 5,
  "message": "cross-module call cannot bind to the imported signature: missing required argument 'right'",
  "severity": "high"
}
```

### Evidence storage

There is no generic per-execution evidence table in the collab layer.
`chaosmind.evidence_v2` is an in-memory record model, and the existing
evidence storage belongs to investigations (`investigations.evidence_json`),
knowledge reviews (`knowledge_review_evidence`), and agent runs
(`agent_run_evidence`). This operation therefore keeps provenance in the
result JSON only. It does not create an evidence record and does not add a new
evidence subsystem. The provenance is in `workflow_executions.result_json`
under `provenance`. `GET /api/executions/{id}` shows the row status; it does not
return `result_json`.

## `code.review.report`

Module: `src/chaosmind/collab/operations_code_report.py`.

This operation renders a stored `code.review.static` result as one Markdown
report file. It never runs analysis again. The request is
`{"review": <code.review.static result>, "out_dir": "<absolute directory>", "title": "optional string"}`.
`validate` refuses a non-object request, unknown keys named in the message, a
missing `review` or one without a `summary` object and `findings` list, a
missing or relative `out_dir`, an `out_dir` outside the allowed base (same
`CHAOSMIND_ANALYSIS_ROOTS` rule as `code.review.static`), and a non-string
`title`. `run` creates `out_dir` if needed, writes one Markdown file, and returns
`report_path`, `sha256`, `bytes`, `summary`, `findings` (the number rendered) and
`generated_at`. The file contains the summary and every finding message.

## Supervised worker service

The worker can run as a supervised background service. The supervisor is a
small process that runs the real `execution_worker` as its child.

Commands:

```bash
python -m chaosmind.cli worker start [--threads N] [--interval S] [--db PATH]
python -m chaosmind.cli worker status
python -m chaosmind.cli worker stop
```

- `start` starts a detached supervisor, then prints the state directory and the
  log path. The state directory is `CHAOSMIND_WORKER_STATE` when set, else
  `.inqoris/worker` in the current directory.
- `status` prints `status` (`running` or `stopped`), `pid`, `started_at`,
  `restarts` and `log`. Exit code is 0 when running and 1 when stopped.
- `stop` asks the supervisor to stop, waits for it, kills it if it does not
  stop, and removes the pid file.
- The supervisor restarts the child after an unexpected child exit. Each
  restart goes into `worker.log` and the `restarts` counter in `worker.json`.
  A clean stop is not a restart.
- On start the child calls the real `recover_stale_executions` before its first
  poll. A stale `running` row goes to `unknown` with reason `stale heartbeat`,
  which is the documented state for an unknown outcome. It is not put back in
  `queued`.

Files in the state directory:

- `worker.pid`: supervisor process id.
- `worker.json`: status, supervisor pid, child pid, start time, restart count.
- `worker.log`: supervisor and child log lines.

### Reboot: Windows Task Scheduler

Run once in an elevated Command Prompt. Change the paths to your install.

```bat
schtasks /create /tn INQORISWorker /sc onlogon /f /tr "cmd /c cd /d C:\path\to\CHAOSMIND && set PYTHONPATH=src && python -m chaosmind.cli worker start"
```

`/sc onlogon` starts the worker when the user signs in. `/sc onstart` starts it
at boot but needs an account with a stored password. Remove the task with
`schtasks /delete /tn INQORISWorker /f`. No task is created by this project.

### Reboot: POSIX cron

```cron
@reboot cd /path/to/CHAOSMIND && PYTHONPATH=src python -m chaosmind.cli worker start >> .inqoris/worker/cron.log 2>&1
```

### Reboot: systemd

```ini
# ~/.config/systemd/user/inqoris-worker.service
[Unit]
Description=INQORIS execution worker

[Service]
WorkingDirectory=/path/to/CHAOSMIND
Environment=PYTHONPATH=src
ExecStart=/usr/bin/python3 -m chaosmind.collab.execution_worker --threads 2 --poll-interval 0.5
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
```

With systemd, `systemctl --user enable --now inqoris-worker` starts it at login
and systemd does the restart handling. Do not run both the supervisor and the
systemd unit on the same database.

## Workflow contract

Module: `src/chaosmind/collab/operation_workflows.py`.

A workflow is an `Operation` with a `name` and ordered `WorkflowStep` entries.
Each step has `name`, `operation` (a registered operation name), `depends_on`
(list of step names) and a request builder callable `(request, outputs) ->
request`. The `outputs` dict holds the outputs of the dependency steps by step
name. The module keeps a registry like the operation registry:
`register_workflow(workflow)`, `get_workflow(name)` and `workflow_names()`.
The workflow itself is registered as an operation, so it runs through the
existing execution lifecycle with no new route for creating runs.

A workflow run:

1. Validates the workflow request before any step row is created.
2. Validates each step through the step operation's own `validate` before any
   step runs.
3. Runs the steps in dependency order in the same execution and stores each
   step request and output in `workflow_execution_steps`.
4. If a step fails, records that step `failed`, records later steps `skipped`,
   keeps earlier succeeded rows, and ends the execution `failed` with a
   readable error that names the failed step.
5. On retry, reuses each step already `succeeded` in that execution from its
   stored output and does not run it again. The failed step runs again with its
   `attempt` incremented; later skipped steps can then run.

Workflow steps table (schema version 30, migration 30):
`workflow_execution_steps(execution_id, step_name, operation, status, attempt,
input_json, output_json, error, started_at, finished_at)`. `status` is one of
`pending`, `succeeded`, `failed` or `skipped`. The primary key is
`(execution_id, step_name)`.

`GET /api/executions/{id}/steps` returns the ordered rows as
`{"execution_id": ..., "steps": [...], "count": n}`. Each row has `step_name`,
`operation`, `status`, `attempt`, `error`, `started_at` and `finished_at`; the
large `input_json` and `output_json` bodies are omitted.

Execution lineage (schema version 31, migration 31): migration 31 adds
`workflow_executions.parent_execution_id` (TEXT, NULL allowed) and the index
`idx_workflow_executions_parent`. The column holds the execution that started
this one, or NULL when nothing did. Rows written before the upgrade get NULL.
`GET /api/executions/{id}/children` lists the direct children. The upgrade adds
a column only, so existing rows stay readable and no backfill runs.

Execution key time columns (schema version 32, migration 32): migration 32
rebuilds `workflow_execution_keys` in Python inside the same `BEGIN IMMEDIATE`
transaction as the `schema_migrations` row so `created_at` and `expires_at` are
`REAL NOT NULL` (matching `workflow_execution._ensure_table` and migration 27's
`NOT NULL` constraint). Finite numbers, numeric strings and ISO 8601 timestamps
(naive timestamps assumed UTC) are converted to Unix seconds; `NULL`, booleans,
non-finite numbers and unparseable values raise `PlatformError` naming the
column, value and key, leaving the database at version 31.

### `workflow.code.review`

This workflow has two steps:

1. `review` (`code.review.static`) reads the source tree.
2. `report` (`code.review.report`, dependency `review`) builds its request from
   the stored `review` output and writes the Markdown report.

The request adds `out_dir` and optional `title` to the `code.review.static`
fields:

```json
{
  "root": "<repo-root>/src/chaosmind/analysis",
  "out_dir": "<temp-dir>/reports",
  "title": "Analysis package review"
}
```

Real values from a demo run against `src/chaosmind/analysis` through the HTTP
execution lifecycle (`operation: "workflow.code.review"`, shown above):

```json
{
  "workflow": "workflow.code.review",
  "status": "succeeded",
  "steps": [
    {"step_name": "review", "operation": "code.review.static", "status": "succeeded", "attempt": 1},
    {"step_name": "report", "operation": "code.review.report", "status": "succeeded", "attempt": 1}
  ],
  "report_path": "<temp-dir>/reports/code-review-20261225T055757Z-c2555eca.md",
  "report_sha256": "5c61ef38a9efc547efc97a7f913e4d829450505efc59b4e782ba4c099e2556dc",
  "summary": {
    "analysis": "analyze_program",
    "by_severity": {"high": 0, "low": 0, "medium": 0},
    "files_analyzed": 6,
    "findings": 0
  },
  "findings": 0,
  "generated_at": "2026-12-25T05:57:57Z"
}
```

`GET /api/executions/{id}/steps` for the same execution returned these ordered
rows (input and output bodies are omitted by the route):

```json
[
  {
    "step_name": "review",
    "operation": "code.review.static",
    "status": "succeeded",
    "attempt": 1,
    "error": null,
    "started_at": "2026-12-25T05:57:57Z",
    "finished_at": "2026-12-25T05:57:57Z"
  },
  {
    "step_name": "report",
    "operation": "code.review.report",
    "status": "succeeded",
    "attempt": 1,
    "error": null,
    "started_at": "2026-12-25T05:57:57Z",
    "finished_at": "2026-12-25T05:57:57Z"
  }
]
```

The analysis package had no findings in this demo, so the report says
`No findings.`. The fixture finding shown under `code.review.static` above is
rendered by the report step with its file, line and message text.

## Rate limiting

`src/chaosmind/collab/rate_limit.py` implements an in-memory, thread-safe,
per-process token bucket (`max_buckets=10_000`, default 120 req/min, burst 30)
with idle eviction and oldest-idle capping. Limits are not shared across worker
processes or hosts; adopting a shared rate-limit backend remains an open owner
decision.

## HTTP access logging

`PlatformRequestHandler` emits one JSON line per request after the response is
sent on the named logger `chaosmind.access` (`logging` module, never `print`).
Fields: `timestamp`, `client_ip`, `method`, `path` (query string stripped),
`status`, `bytes`, and `duration_ms`. Query strings, headers, cookies, tokens,
passwords, and request bodies are never logged. Logging errors are caught and
ignored so a log sink failure never breaks a request.

Control it with `CHAOSMIND_ACCESS_LOG` (or `access_log=` on `create_server()` /
`serve()`). It defaults to `False` in `create_server()` so tests stay quiet and
to `True` in `serve()`.

## TLS and reverse proxy

This server speaks plain HTTP and **does not terminate TLS itself**. Never
expose `inqoris serve` directly to the internet. Bind it to localhost only
(`--host 127.0.0.1`) behind a TLS-terminating reverse proxy, and trust
forwarded client IP headers (`X-Forwarded-For`, `Forwarded`) only from that
proxy.

Caddy example:

```caddyfile
inqoris.example.com {
    reverse_proxy 127.0.0.1:8000 {
        header_up X-Real-IP {remote_host}
        header_up X-Forwarded-Proto {scheme}
    }
}
```

nginx example:

```nginx
server {
    listen 443 ssl;
    server_name inqoris.example.com;
    ssl_certificate     /etc/ssl/inqoris/fullchain.pem;
    ssl_certificate_key /etc/ssl/inqoris/privkey.pem;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

## Login lockout

`src/chaosmind/collab/auth.py` tracks consecutive failed logins per account in
the SQLite table `login_attempts` (SHA-256 hashed account keys, created on
demand so schema version stays `32`). Lockout survives server restarts, applies
identically to unknown identifiers to avoid username enumeration, clears on
successful login, and prunes expired/oldest rows to stay bounded.

Defaults and environment variables:

- `CHAOSMIND_LOGIN_MAX_FAILURES` (default `5`): consecutive failed attempts
  before locking login.
- `CHAOSMIND_LOGIN_LOCKOUT_SECONDS` (default `300`): lock duration in seconds.
- `CHAOSMIND_LOGIN_MAX_LOCK_RECORDS` (default `10000`): hard row cap for
  `login_attempts`.

What callers and operators see:

- While locked, `POST /api/v1/auth/login` (and `/api/auth/login`) returns HTTP
  `429` with `{"error": {"code": "rate_limited", "message": "too many failed login attempts; try again later"}}`.
- Clock skew far past the lockout window or SQLite errors on `login_attempts`
  are logged on logger `chaosmind.auth` and never permanently lock out a user
  or bypass password verification.

To clear a lock for a user early, call `svc.clear_login_lockout("<username-or-email>")`
or remove all pending locks from SQLite:

```sql
DELETE FROM login_attempts;
```

## Password reset

INQORIS has no email service, so an operator issues a single-use reset token and
delivers it to the user out of band (for example in person or over a trusted
channel). `src/chaosmind/collab/auth.py` stores only the SHA-256 hash of each
token in the SQLite table `password_reset_tokens` (created on demand so schema
version stays `32`).

Issue a token (print it once, hand it to the account owner):

```bash
inqoris auth issue-reset-token --db chaosmind_platform.db --user alice
```

Apply the token and set the new password:

```bash
inqoris auth reset-password --db chaosmind_platform.db --token <TOKEN> --new-password '<NEW_PASSWORD>'
```

The same two operations are available through the Python API
(`PlatformService.issue_password_reset_token("alice")` and
`PlatformService.reset_password(token, new_password)`) and the HTTP route
`POST /api/v1/auth/reset-password` with body
`{"token": "...", "new_password": "..."}`.

Rules and defaults:

- Token entropy: `PASSWORD_RESET_TOKEN_BYTES` (default `32` bytes, URL-safe).
- Expiry: `DEFAULT_PASSWORD_RESET_TTL_SECONDS` (default `900` seconds, 15
  minutes); override with `CHAOSMIND_PASSWORD_RESET_TTL_SECONDS`.
- Row cap: `DEFAULT_PASSWORD_RESET_MAX_RECORDS` (default `10000`); override
  with `CHAOSMIND_PASSWORD_RESET_MAX_RECORDS`. Expired and used rows are pruned
  when a new token is issued.
- Single use: the first successful reset marks the token used. A bad, used or
  expired token returns the same error message
  (`password reset token is invalid or expired`, HTTP `400`) and does not say
  which case applied.
- The new password must pass the existing password rules (8 to 256
  characters). A weak password is refused before the token is consumed.
- A successful reset clears any login lockout for the account and revokes all
  existing sessions for that user, so old session tokens stop working.
- There is no HTTP route for requesting a reset for an arbitrary account.
  Email delivery is not available, so the operator must deliver the token out
  of band.
