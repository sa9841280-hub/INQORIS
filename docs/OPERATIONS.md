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

`create_server()` wires `SQLiteRateLimiter` (`src/chaosmind/collab/rate_limit.py`)
as the server's HTTP rate limiter. It stores fixed-window buckets in the
self-bootstrapping `http_rate_limit_buckets` table (no new migration; schema
version stays `32`) using wall-clock `time.time()` bounds (default `120`
requests per `60.0` seconds) so worker processes sharing the same SQLite
database file enforce one combined limit.

Each `allow(key)` runs inside `BEGIN IMMEDIATE` (`db.immediate_transaction()`)
and performs an atomic `INSERT ... ON CONFLICT(bucket_key) DO UPDATE ...
RETURNING count` so concurrent workers cannot both pass the final slot.
Expired rows (`expires_at <= now`) are deleted on write without touching live
buckets. The table is capped at `max_buckets=10_000` live rows: when full, a
brand-new key is rejected (HTTP `429`) rather than evicting live buckets or
growing without bound. On `sqlite3.Error`, the limiter logs a warning on
`chaosmind.rate_limit` (exception class name only, no bucket key) and **fails
open** (allows the request), matching `login_attempts` in `auth.py`.

Scope: shared across worker processes on a single host pointing at the same
SQLite database file; there is no Redis or multi-host backend yet. Enforcement
is verified across both two independent connections in one process
(`tests/test_phase19_5_31_durable_rate_limit.py`) and two separate OS child
processes sharing one SQLite file
(`tests/test_phase19_5_32_rate_limit_os_processes.py`). The in-memory,
per-process `RateLimiter` (`max_buckets=10_000`, default 120 req/min, burst 30,
idle sweep, `time.monotonic`) remains in `rate_limit.py` for direct callers and
tests.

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

## Secret storage

Round 41 (`1909bf7`) audited local secret storage, hashed the last plaintext
bearer token that does not need readback, redacted secret values on failure and
log paths, and tightened local SQLite file and directory permissions.

### Hashed or derived (not stored in plaintext)

- `background_jobs.lease_token`: SHA-256 hash stored in SQLite (schema stays
  `32`). The raw lease token stays only in worker memory after `_claim_next()`,
  comparisons use `hmac.compare_digest` against `hash_token(lease_token)` in
  `_lease_matches()`, and `_row()` always hides `lease_token` (`None`).
- `sessions.token_hash`: SHA-256 hash.
- `password_reset_tokens.token_hash`: SHA-256 hash, single use.
- `email_verification_tokens.token_hash`: SHA-256 hash, single use.
- `invitations.token_hash`: SHA-256 hash.
- `mfa_challenges.token_hash`: SHA-256 hash, single use.
- `mfa_recovery_codes.code_hash`: SHA-256 hash, compared with
  `hmac.compare_digest`, single use.
- `login_attempts.account_key`: SHA-256 hashed account key.
- `users.password_hash` / `password_salt`: PBKDF2 password hash and salt.

### Stored as-is or encrypted at rest (and why)

- `user_mfa.secret` and `user_mfa.pending_secret`: **encrypted at rest**
  (Rounds 54–55) using `seal_secret()` / `unseal_secret()` in
  `src/chaosmind/collab/security.py`. Format is
  `enc:v1:<key_id>:<fernet_token>` via `EnvKeyManager`
  (`INQORIS_SECRET_KEY_V*` or `INQORIS_SECRET_MASTER_KEY`) when configured,
  otherwise a per-database `0600` `.secret_master.key` file (in-memory for
  `:memory:`). Sealing and unsealing **require** `cryptography` (the optional
  `crypto` extra); there is no custom stdlib cipher fallback. Missing
  `cryptography` raises `PlatformError` (`500`, `secret_crypto_missing`) naming
  the package and extra without storing anything. Must stay decryptable to
  compute and verify TOTP codes.
- `extension_trusted_signers.secret`: **encrypted at rest** (Round 54) for
  `key_type = 'hmac'` using the same `seal_secret()` / `unseal_secret()`
  mechanism because HMAC-SHA256 verification needs the shared secret to compute
  the MAC. Rows with `key_type = 'ed25519'` store public keys (not secrets) and
  remain unencrypted.
- Legacy plaintext rows in `user_mfa` and `extension_trusted_signers` are
  upgraded automatically by `seal_existing_plaintext_secrets()` inside
  `Database.migrate()`; schema version stays `32` because both tables are
  self-bootstrapping outside `MIGRATIONS`.
- `federation_identity/installation.key`: private signing seed file (mode
  `0600` inside a `0700` directory). Required to sign federation messages.
- `provider_secret_versions.ciphertext`: encrypted in SQLite via
  `EncryptedSQLiteSecretStore` using `INQORIS_SECRET_MASTER_KEY` or
  `EnvKeyManager` (`INQORIS_SECRET_KEY_V*`). Must be decryptable for provider
  calls.
- `federation_challenges.nonce`: short-lived plaintext nonce needed to match
  the signed challenge response.
- `workflow_execution_keys.key` and idempotency/dedupe keys
  (`agent_idempotency_keys`, extension `idempotency_keys`,
  `background_jobs.dedupe_key`): stored plaintext for lookup and replay checks
  (not bearer credentials).
- Environment or key-file values (`INQORIS_SECRET_KEY`, `GROQ_API_KEY`,
  `INQORIS_SECRET_MASTER_KEY`, `INQORIS_SECRET_KEY_V*`,
  `INQORIS_EXTENSION_TRUSTED_KEYS`): supplied by the operator at runtime.

### Quiet failures and redaction

- `src/chaosmind/collab/security.py` provides `redact_text()` and
  `redact_data()`, which mask known secret env values, `Bearer` tokens,
  common `key=value` / `key: value` assignments, and sensitive dictionary keys.
- `JsonFormatter` (`src/chaosmind/collab/logging_config.py`) redacts log
  messages, formatted exception tracebacks, and extra fields.
- `PlatformAPI` (`src/chaosmind/collab/api.py`) returns generic
  `"authentication failed"` / `"internal error"` messages for unexpected
  exceptions and redacts `PlatformError`, reconciliation, retry, and
  `WorkflowError` messages.
- `server.py` access logging (`chaosmind.access`) strips query strings and
  omits headers and request/response bodies.
- `execution_lifecycle.py`, `operation_workflows.py`, and `jobs.py` redact
  stored request/result/step/job error records.
- `federation_transport_server.py` no longer calls `traceback.print_exc()`.

### File permissions

- `secure_sqlite_path()` (`src/chaosmind/collab/db.py`) sets owner-only modes:
  `0600` on the SQLite database file plus `-wal` and `-shm` sidecar files when
  present, and `0700` on the parent data directory.
- Called from `Database.__init__`, `Database.migrate`, `backup_sqlite`, and
  `restore_sqlite`.
- On platforms where POSIX mode bits are unsupported (for example filesystems
  that reject `os.chmod`), `OSError` is caught and skipped silently.

### Still open

- **No KMS, Vault, or HSM:** secrets rely on local SQLite storage and operator
  environment variables only.
- **Env-var master key and local fallback key file:**
  `EncryptedSQLiteSecretStore` and `seal_secret()` read
  `INQORIS_SECRET_MASTER_KEY` (and `EnvKeyManager` reads
  `INQORIS_SECRET_KEY_V*`) from the process environment with no scheduled
  rotation or external key service. When no env key is set, `seal_secret()`
  creates a `0600` `.secret_master.key` file next to the SQLite database:
  this keeps raw SQLite bytes free of plaintext secrets, but does **not**
  protect against an attacker who can read the entire data directory. Operators
  should set `INQORIS_SECRET_MASTER_KEY` externally.
- **Changed or lost master key:** if `INQORIS_SECRET_MASTER_KEY`,
  `INQORIS_SECRET_KEY_V*`, or the local `.secret_master.key` file changes or is
  lost, reading a sealed secret fails loudly per request with `PlatformError`
  (`500`, `secret_unseal_error`: `"stored secret cannot be unsealed; check
  INQORIS_SECRET_MASTER_KEY, INQORIS_SECRET_KEY_V*, or the local
  .secret_master.key file"`). It does not silently accept/reject codes or
  silently drop trusted HMAC signers (`_trusted_keys_map()` re-raises
  `PlatformError`). Users with active TOTP remain unable to finish MFA login
  until the original key is restored (or an operator resets their MFA row);
  The owner can rotate the keys behind sealed secrets with
  `inqoris secrets rotate`; it re-seals every stored value under the current
  key, never prints a value, supports `--dry-run` to show the counts only,
  and exits non-zero if any value fails.
- **Per-process rate limiting:** rate-limit buckets live in memory per process
  with no shared cross-process backend.

## Readiness check

Run `inqoris doctor [--db PATH]` to check whether an install is ready to use.
It prints labelled lines and a final line. On an uninitialised database it
prints `database: not initialised; run: inqoris init --db PATH` and exits
non-zero. Use `inqoris init --db PATH` to create and migrate the database first.

- `database`: schema version matches the code version.
- `secrets`: sealed values can be unsealed with the current key.
- `key source`: environment or local key file.
- `email`: mail transport configured or missing.
- `rate limiter`: backend in use.
- `sandbox`: external workload sandbox enabled or off.

Each line is `ok`, `warn`, `fail`, or `skipped`. The final line is `ready` with exit code `0`
when no check fails, or `not ready` with exit code `1` when any check fails.


## Metrics

`GET /api/v1/metrics` (requires a valid session).

Returns counts only: `schema_version`, `package_version`, `uptime_seconds`,
`database` (`users`, `organizations`, `projects`, `workspaces`,
`executions` grouped by status, `verification_tokens_pending`,
`mfa_enrolled_users`), `rate_limiter` (`backend` as `sqlite` or `memory`,
plus current bucket row count), `sandbox` (`enabled`), and `email`
(`transport` as `outbox` or `smtp`). These are counts only: no per-request
telemetry and no history.

The same numbers are shown on the signed-in status page at `GET /status`,
which fetches `/api/metrics` with the session cookie and renders them.


## Housekeeping

Run `inqoris housekeeping [--db PATH] [--dry-run] [--keep-audit-days N]`.

It deletes expired or used verification and reset tokens, expired or revoked
sessions, stale rate-limit buckets, expired login attempts, and idempotency
keys past their window. It keeps audit and event history by default; pass
`--keep-audit-days N` to delete rows older than N days. It prints one line per
table and a final total. With `--dry-run` it changes nothing and says so. It
runs in one transaction. Exit code is 0 on success and 1 when the database is
missing or not initialised.

Warning: deleting audit history is not reversible.

Set `CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS` to a positive whole number of
seconds to run housekeeping on a schedule inside a long-running server. The
default is `0`, which turns scheduling off. When enabled, one background task
runs the shared housekeeping function at that interval. It logs one short line
per run, for example `housekeeping: deleted 5 rows`. `GET /api/metrics` gains
a `housekeeping` object with `enabled`, `last_run_at`, `last_deleted_total`
and `last_error`. `last_run_at` is null before the first run. The `/status`
page shows the same four values and uses `not available` for an absent one.

## Backup and restore

Back up the database:

`inqoris backup --out PATH [--db PATH] [--force]`

Restore from a backup:

`inqoris restore --from PATH [--db PATH] [--force]`

Backup uses the SQLite online backup API, not a file copy. Restore checks the
source is a SQLite file, has a `schema_migrations` table, and its highest
applied version is 32; otherwise it exits without touching the target. If the
target already has tables, restore refuses unless `--force`; with `--force` it
first writes a safety copy named `<db>.pre-restore-<UTC timestamp>`. The safety
copy is removed after a successful restore and is kept only when the restore
fails. Restore replaces the whole database, so stop the server first.


## Model provider keys

Provider API keys are read from environment variables only. They are never
stored in the database and are never logged.

## Backups and keys

Backups hold the database, including sealed secrets. They can only be unsealed
with the same master key, which is stored outside the backup. Keep the key
separate from the backup. Backups are not encrypted themselves.

## Security response headers

Every HTTP response carries these headers:

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: no-referrer`
- `Permissions-Policy: geolocation=(), microphone=(), camera=()`
- `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`

The maximum request body size defaults to 2 MiB and is set with
`CHAOSMIND_MAX_REQUEST_BYTES`. Authentication routes (login, registration,
password reset, email verification and MFA) use a stricter 64 KiB cap. JSON
array and object item counts default to 10000 and are set with
`CHAOSMIND_JSON_MAX_ITEMS`. JSON nesting depth defaults to 32 and is set with
`CHAOSMIND_JSON_MAX_DEPTH`. A too large body gets HTTP `413` and too deep or
too many JSON items get HTTP `400` with a short JSON error. HSTS is left to
the TLS reverse proxy.

`CHAOSMIND_ALLOWED_ORIGINS` must hold full exact origins and never a
wildcard.


## API description

`GET /api/v1/openapi.json` returns the OpenAPI 3.0.3 document. It needs no
session. It contains every served route with its methods, summaries, and
response codes. The document is built from the live route table, so it cannot
drift from the code.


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

Password reset is still operator-issued: an operator issues a single-use reset
token and delivers it to the user out of band (for example in person or over a
trusted channel). Password reset is not sent through the email verification
mail transport. `src/chaosmind/collab/auth.py` stores only the SHA-256 hash of
each token in the SQLite table `password_reset_tokens` (created on demand so
schema version stays `32`).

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
  Reset tokens are not emailed, so the operator must deliver the token out of
  band.

## Email verification

INQORIS sends email verification with the Python standard library only
(`smtplib`, `email.message`, `secrets`, `hashlib`, `json`). No third-party mail
package is required and no network call is made by default. Accounts can still
sign up and log in without verifying email; the account JSON now includes
`email_verified` (`false` until a successful confirm). Sign-up and the
signed-in request endpoint both issue a token and try to send a message
through the selected transport. A mail transport failure does not fail sign-up
or the request: the response reports `verification_sent: false` and a
`delivery_error` string. The server logs only the transport name and exception
class, never the token or the full message body.

Endpoints:

- `POST /api/v1/auth/email/verification/request` (Bearer session required):
  sends a new verification message to the signed-in account's email. Response
  has `verification_sent`, `transport`, `delivery_error`, `already_verified`,
  `expires_at`, `expires_in_seconds`, and `user`. A verified account gets
  `already_verified: true` and no new message.
- `POST /api/v1/auth/email/verification/confirm` with body `{"token": "..."}`:
  marks the account `email_verified: true` and returns
  `{"email_verified": true, "user": {...}}`. An unknown, used, or expired
  token returns the same `400` error message
  (`email verification token is invalid or expired`).

Token rules (same pattern as password reset):

- Token entropy: `EMAIL_VERIFICATION_TOKEN_BYTES` (default `32` random
  URL-safe bytes, from `secrets.token_urlsafe`).
- Storage: only the SHA-256 hash is stored in the SQLite table
  `email_verification_tokens`. The table and the `users.email_verified` column
  are created on demand in code, so schema version stays `32`.
- Expiry: `CHAOSMIND_EMAIL_VERIFICATION_TTL_SECONDS` (default `900` seconds).
- Row cap: `CHAOSMIND_EMAIL_VERIFICATION_MAX_RECORDS` (default `10000`);
  expired and used rows are pruned when a new token is issued.
- Single use: the first successful confirm marks the token used and clears
  other unused tokens for the account.

### Mail transport environment variables

One variable selects the transport:

- `CHAOSMIND_MAIL_TRANSPORT`: `outbox` (default) or `smtp`.

Outbox transport (default, offline):

- Location: `<data-dir>/mail_outbox.jsonl`. The data directory is the directory
  that holds the SQLite database file. For an in-memory database it is the
  local storage root.
- Format: one JSON object per line, one line per message, with exactly these
  fields: `to`, `subject`, `body`, and `timestamp` (ISO 8601 UTC). For example:
  `{"body": "Hello alice,\n\nUse this token ... Verification token: <TOKEN>...", "subject": "Verify your INQORIS email address", "timestamp": "2026-12-26T12:00:00+00:00", "to": "alice@example.com"}`
- A fresh install works offline with this default and makes no network call.
  The file contains message bodies, including verification tokens, so protect
  it like other local account data.

SMTP transport (opt-in only):

- Selected only when `CHAOSMIND_MAIL_TRANSPORT=smtp` and both
  `CHAOSMIND_MAIL_SMTP_HOST` and `CHAOSMIND_MAIL_SMTP_PORT` are set. It is
  never enabled by default. It is now tested against a local SMTP conversation
  (standard library only); it is not tested against a real provider.
- If `CHAOSMIND_MAIL_TRANSPORT=smtp` is set without valid host and port, no
  SMTP connection is made; delivery fails honestly and the response reports
  `verification_sent: false` with a `delivery_error`.
- `CHAOSMIND_MAIL_SMTP_HOST`: SMTP server host name (required for SMTP).
- `CHAOSMIND_MAIL_SMTP_PORT`: SMTP server port, `1` to `65535` (required for
  SMTP).
- `CHAOSMIND_MAIL_SMTP_FROM`: optional From address (default
  `noreply@inqoris.local`).
- `CHAOSMIND_MAIL_SMTP_USERNAME` and `CHAOSMIND_MAIL_SMTP_PASSWORD`: optional;
  SMTP login is attempted only when both are set.
- `CHAOSMIND_MAIL_SMTP_STARTTLS`: optional, default off; `1`, `true`, `yes`, or
  `on` enables STARTTLS.
- `CHAOSMIND_MAIL_SMTP_TIMEOUT_SECONDS`: optional, default `10`.

What is now proven over a real SMTP conversation: a verification email is
delivered over a live SMTP session, the recorded message has the expected
sender, recipient, subject and a working verification link, the message carries
the required RFC 5322 headers (From, To, Subject, Date, Message-ID), STARTTLS
is requested only when configured, a refused MAIL FROM makes the send fail
visibly and does not mark the email as delivered, and the outbox transport is
unchanged when SMTP is not configured. The harness binds only to 127.0.0.1.

What is still not proven: real provider delivery, real TLS certificate
validation against a public host, and bounce handling.

### Limitations of email verification

- **No paid mail service:** INQORIS uses only the standard-library SMTP client
  or the local outbox file. There is no hosted email provider, API key, or paid
  delivery service.
- **No delivery guarantee:** the outbox file stays on local disk and does not
  send mail to the internet. The SMTP path is tested against a local SMTP
  conversation only. It is not tested against a real provider, real TLS
  certificate validation against a public host, or bounce handling. There is no
  retry queue, SPF/DKIM/DMARC setup, or proof that a message reached an inbox.
- **No email step on sign-up or login:** existing accounts work as before and
  unverified accounts are not locked out. The verified flag is informative in
  this round.
- **Web UI email verification form:** after sign-up (`#register-form`), the
  auth panel stays open with a plain notice (`#verify-email-notice`) stating
  whether the verification email was sent and reveals `#verify-email-form`
  where the user pastes the token. On success (`POST /api/auth/email/verification/confirm`),
  the pending session signs the user in and opens the `Organizations` tab. A
  `Verify your email with a code` link on the sign-in card opens the same form
  later (without auto-signing in when no registration session is pending).
  Existing login and the HTTP/Python request/confirm routes remain available;
  unverified accounts can still sign in directly.
- **Web UI resend control:** the verification form includes a `Send a new link`
  control (`#resend-verify-email`) that calls
  `POST /api/auth/email/verification/request`. It always shows the same neutral
  result line (`#verify-email-result`) for a known and an unknown address, and
  it never shows a token or a link.

## Two-factor authentication

INQORIS supports TOTP (time-based one-time password) two-factor authentication
using only the Python standard library: `hmac`, `hashlib`, `base64`, `secrets`,
and `struct`. Codes are 6 digits, with a 30-second step, SHA-1 (the RFC 6238
default), and one step of clock drift in either direction. Secret, recovery
code, and challenge state live in the self-bootstrapping SQLite tables
`user_mfa`, `mfa_recovery_codes`, and `mfa_challenges` (created on demand so
schema version stays `32`). The workspace UI provides a Security tab and a
two-step sign-in form. There is still no MFA CLI subcommand; the HTTP routes
below and the Python `PlatformService` methods remain available.

### Workspace UI steps

1. Sign in and open the `Security` tab in the workspace. Click
   `Enable two-factor`. The panel shows the secret and the `otpauth://totp/...`
   URI as text. Add the URI or secret to an authenticator app.
2. Enter the current 6-digit code in `Code from authenticator app` and click
   `Confirm two-factor`. On success the panel shows the 10 recovery codes once
   with the line `Save these recovery codes now. They are shown once and will
   not be shown again.` Save the codes now. The secret and URI are cleared
   after confirmation.
3. Sign out and sign in again with username and password. The page switches
   to `Two-factor sign-in`; no session is created until the second step
   succeeds. Enter a 6-digit code and click `Verify code`. A wrong code shows
   `invalid mfa code` and keeps the form open for another try.
4. To use a recovery code instead, tick `Use a recovery code instead`. The
   hint changes to `Enter one recovery code from your saved list.` Enter one
   unused recovery code and click `Verify code`. The code works once.
5. Open the `Security` tab and use `Disable two-factor` with the current
   password and a valid 6-digit code or recovery code.

### HTTP steps for an operator or user

1. Sign in first (only needed while MFA is not active yet) and copy `token`:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"identifier":"alice","password":"<PASSWORD>"}'
```

2. Start enrollment with the bearer session token. This creates a pending
   secret; it does not activate MFA:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/auth/mfa/enroll \
  -H 'Authorization: Bearer <TOKEN>'
```

The response contains `secret` and `otpauth_uri`. Add `otpauth_uri` (or the
secret) to an authenticator app. Starting again while MFA is active returns
`409 mfa is already enabled`; starting again while pending replaces the
pending secret.

3. Confirm enrollment with a current 6-digit code. The response shows the 10
   recovery codes exactly once:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/auth/mfa/enroll/confirm \
  -H 'Authorization: Bearer <TOKEN>' \
  -H 'Content-Type: application/json' \
  -d '{"code":"123456"}'
```

On success the response has `mfa_enabled: true`, `recovery_codes` (10 codes),
and `recovery_code_count: 10`. Give the recovery codes to the account owner
and tell them to store them safely. A wrong code returns `401 invalid mfa
code` and leaves the pending secret inactive, so MFA is not enabled.

4. Sign in with password. For an account with active MFA, the password step
   returns no session. It returns a short-lived, single-use challenge:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"identifier":"alice","password":"<PASSWORD>"}'
```

Response body example (no `token`, no `session_id`, no `user`):

```json
{"mfa_required": true, "challenge": "<CHALLENGE>", "expires_at": "2026-12-26T21:00:00+00:00", "expires_in_seconds": 300, "max_attempts": 5}
```

5. Complete MFA sign-in with the challenge and a 6-digit TOTP code or one
   recovery code:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/auth/mfa/verify \
  -H 'Content-Type: application/json' \
  -d '{"challenge":"<CHALLENGE>","code":"123456"}'
```

A correct TOTP code or unused recovery code returns the normal session body
(`user`, `token`, `session_id`, `expires_at`) plus `mfa_verified: true` and
`mfa_method: "totp"` or `"recovery"`. A wrong code returns `401 invalid mfa
code` and does not consume the challenge. After `max_attempts` wrong codes the
challenge is invalidated and returns `401 mfa challenge is invalid or
expired`. Each challenge is single-use; a used, expired, or unknown challenge
returns `401 mfa challenge is invalid or expired`.

6. Disable MFA with the current session token, the account password, and a
   valid TOTP code or unused recovery code (both are required):

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/auth/mfa/disable \
  -H 'Authorization: Bearer <TOKEN>' \
  -H 'Content-Type: application/json' \
  -d '{"password":"<PASSWORD>","code":"123456"}'
```

On success the response is `{"mfa_disabled": true, "mfa_enabled": false}`.
MFA state, recovery codes, and any MFA challenges for that user are removed.

### Endpoints and defaults

- `POST /api/v1/auth/mfa/enroll` (authenticated): create pending secret and
  return `secret` plus `otpauth_uri`.
- `POST /api/v1/auth/mfa/enroll/confirm` (authenticated): body `{"code": "..."}`;
  activate MFA and return the 10 recovery codes once.
- `POST /api/v1/auth/mfa/verify` (no auth): body
  `{"challenge": "...", "code": "..."}`; code may be a TOTP code or a recovery
  code; returns a session on success.
- `POST /api/v1/auth/mfa/disable` (authenticated): body
  `{"password": "...", "code": "..."}`; needs both.
- All routes are also served under `/api/...` through the legacy prefix.
- Challenge TTL defaults to `300` seconds
  (`CHAOSMIND_MFA_CHALLENGE_TTL_SECONDS`); the wrong-attempt limit defaults to
  `5` (`CHAOSMIND_MFA_CHALLENGE_MAX_ATTEMPTS`); the challenge row cap defaults
  to `10000` (`CHAOSMIND_MFA_MAX_CHALLENGE_RECORDS`). Expired and used
  challenge rows are pruned when a new challenge is issued.
- Recovery codes: `10` single-use codes shown once at confirmation. Only their
  SHA-256 hashes are stored in `mfa_recovery_codes`. A recovery code is marked
  used in the same transaction that accepts it and creates the session; a
  second use fails. Codes are accepted case-insensitively and with or without
  the hyphen.
- TOTP codes are checked with `hmac.compare_digest` over the current step and
  one step either side.
- Accounts without active MFA keep the existing login contract: a correct
  password returns a session token directly.
- Wrong-password login still returns `401 invalid credentials`. The durable
  per-account login lockout still applies (`429 rate_limited`). MFA failures
  never say whether the account exists.
- Password reset with MFA active sets the new password, revokes sessions,
  clears lockout, keeps the active TOTP secret and recovery codes unchanged,
  and clears any MFA challenge in flight. The next sign-in with the new
  password still requires MFA.

### Limitations of TOTP MFA

- **Stored secret with no KMS or Vault:** TOTP secrets (`user_mfa.secret` and
  `user_mfa.pending_secret`) are encrypted at rest with Fernet (`enc:v1:`) via
  `seal_secret()` / `unseal_secret()` (requiring the optional `cryptography`
  extra; legacy plaintext rows are upgraded by
  `seal_existing_plaintext_secrets()` inside `Database.migrate()`). Keys come
  from `EnvKeyManager` (`INQORIS_SECRET_KEY_V*` or `INQORIS_SECRET_MASTER_KEY`),
  falling back to a local `0600` `.secret_master.key` file beside the database.
  There is no KMS, Vault, HSM, or automatic secret rotation.
- **SHA-1 only:** TOTP uses SHA-1 because it is the RFC 6238 default for
  authenticator app compatibility. There is no SHA-256 or SHA-512 option.
- **No SMS and no hardware keys:** MFA is TOTP authenticator apps plus recovery
  codes only. There is no SMS delivery and no WebAuthn/FIDO2 hardware security
  key support.
- **No self-service recovery:** there is no self-service account recovery,
  no emailed password reset, and no operator CLI subcommand for MFA.
  Enrollment, confirmation, verify, and disable are available in the workspace
  Security tab and sign-in flow, through the HTTP routes, and through the
  Python `PlatformService` methods.

## API keys
Keys can also be managed from the signed-in web page: open the API keys section, create, view and revoke keys. The key is shown once on creation. Revoked keys stay in the list with status revoked.

A fresh database migrates to schema version 33.



Programmatic, revocable keys let a customer or script call the API without a
browser session. The key is printed exactly once at creation; only its hash and
a short prefix are stored.

Create a key:

```
inqoris apikey create --db PATH --user EMAIL --name NAME [--scope read|write] [--expires-days N]
```

List keys (never prints a key):

```
inqoris apikey list --db PATH
```

Revoke a key immediately (idempotent):

```
inqoris apikey revoke --db PATH --prefix PREFIX
inqoris apikey revoke --db PATH --name NAME
```

Scopes:

- `read`: may use read routes; refused on write routes with HTTP 403.
- `write`: may use the routes a signed-in owner may use, with the same
  ownership checks as the session path.

Use the key in the `Authorization: Bearer` header, the same as a session.
Expired, revoked or unknown keys are refused with HTTP 401 and do not fall
through to any other identity.

The key is rate limited under the existing limiter, keyed per credential so one
noisy key cannot exhaust the host budget. Create, revoke and failed use write
audit entries. The plaintext key never appears in logs or audit.

## Release checks

`.github/workflows/guards.yml` runs on every `push` to `main` and every
`pull_request` to scan tracked files for secret patterns (printing only file and
line, never matched values) and build the wheel to reject forbidden suffixes
(`.db`, `.sqlite`, `.pyc`, `.key`, `.pem`, `.env`) or paths (`data/`,
`backups/`, `research/`).
`.github/workflows/install.yml` runs on every `push` to `main` and every
`pull_request` to prove a real wheel installs, passes `inqoris doctor`, and
serves `/api/v1/health`.


## JSON request body limits

Request bodies are limited to 2 MiB by default (CHAOSMIND_MAX_REQUEST_BYTES);
authentication routes use a 64 KiB cap. JSON nesting defaults to 32 levels
(CHAOSMIND_JSON_MAX_DEPTH) and JSON item counts default to 10000
(CHAOSMIND_JSON_MAX_ITEMS). Deeper or larger JSON is refused with HTTP 400
and code `json_too_deep` or `json_too_many_elements`.

## Rate limiter

The rate limiter is per process on a shared SQLite file. Multi-host
deployments need a shared backend; multi-host is NOT VERIFIED.

## Reverse proxy and HTTPS

Bind the app to localhost. Terminate TLS at the reverse proxy. Set secure
cookies and forwarded headers (X-Forwarded-Proto). The app itself does not
terminate TLS.

## Upgrading

Supported order:
1. Stop the running server.
2. Back up the database with `inqoris backup --out <file>`.
3. Install the new version (`pip install --upgrade inqoris...`).
4. Start the server again.

Proven on 2026-12-28: upgraded an rc8 database with real data (user `alice`, organization `OrgA`, workspace `WS1`, project `Proj1`, one investigation record `Op1` with lifecycle `concluded` and status `completed`, one API key `inq_UKrQnkT5...`) to rc9. After upgrade, `/api/v1/health` returned schema version 33, the user signed in, all records were present, and `GET /api/v1/auth/me` with the API key returned 200. `inqoris backup --out` succeeded on the upgraded database.

Downgrade is not supported. Pointing the older rc8 binary at the upgraded database reported `ready` and served health in this test, but this is not a supported path.

See docs/OPERATOR_DRILL_0.1.0rc9.md for the published-release operator drill.

See docs/RELEASE_GATE_0.1.0.md for the 0.1.0 release gate decision.

## Plans and pricing

The paid plan is defined by a single row in the `plans` table of the SQLite database. This row is the only place where the plan price and its enforced limits live.

- Show the plan: `inqoris plan show` or `inqoris plan show --json`.
- Change the plan: `inqoris plan set --price 25 --name "Starter"` (and `--description`, `--currency`, `--period`, `--introductory`/`--no-introductory`, `--max-api-keys`, `--max-seats`, `--max-operations-per-month`).
- Validation: the price must be a positive number, the currency a three-letter code, and the billing period `month` or `year`. Bad input prints a clear error and changes nothing.
- The plan is also readable without authentication at `GET /api/v1/plans`.
- Usage for the signed-in owner is shown on the signed-in page and at `GET /api/usage` (seats used/limit, operations this month used/limit).
- Raise a limit with `inqoris plan set --max-seats N` or `inqoris plan set --max-operations-per-month N`.
- No payment is taken in the product. There is no payment provider, no card fields and no billing code. See `docs/MONETISATION.md`.

## Leads

Read landing-page sign-ups with `inqoris leads list` or `inqoris leads list --json`. The output shows email, time and consent version, plus a count.

## Payment in test mode

The product has no live payment. The only payment path is TEST MODE.

- Show a subscription: `inqoris subscription show --org NAME` (or `--json`).
- Activate in test mode: `inqoris subscription activate --org NAME --test-mode`. The `--test-mode` flag is required; without it the command refuses to run.
- Cancel: `inqoris subscription cancel --org NAME`.
- List: `inqoris subscription list` (or `--json`).
- An organisation with a test-mode active subscription reports `subscription_status = test_mode_active` and `test_mode = true` in `GET /api/usage` and on the signed-in page.
- No card data is taken or stored. No payment provider or network call is used.

## Execution retry for unknown outcomes (Round 118)

Command:

```
inqoris execution retry --id <execution id> --confirm
```

`inqoris executions retry --id <execution id> --confirm` is the same command.
Without `--id`, the command prints an error and exits. Without `--confirm`,
an `unknown` execution is not retried.

The command moves an `unknown` execution to `failed` (with an
`INTERRUPTED` failure code) and then retries it through the normal retry path.
It writes one audit record (`execution.unknown_retried` or `execution.retried`).
Only owners and admins may run it through the API.

The command does not delete data. It increments `attempt_count` by one and may
run the operation again. If the retry succeeds, the execution becomes
`succeeded` and stores a new result.
