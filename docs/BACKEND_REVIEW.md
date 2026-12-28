# Backend lifecycle review

This document is based on reading the source code in this repository. It is a
review only. It does not change code.

## 1. Database connection

- `src/chaosmind/collab/db.py:53` class `Database`.
- `src/chaosmind/collab/db.py:60-70` opens one SQLite connection with
  `sqlite3.connect(..., check_same_thread=False, timeout=30.0)`, enables foreign
  keys, and tries WAL mode.
- `src/chaosmind/collab/db.py:72-75` runs `migrate()` during construction.
- `src/chaosmind/collab/db.py:130-148` provides `transaction()` and
  `immediate_transaction()`. Both use one in-process `RLock`.
- `src/chaosmind/collab/db.py:168-173` `close()` closes the connection.
- `src/chaosmind/collab/base.py:52-62` `PlatformService.__init__` creates the
  `Database` or a backend from `db_config.py`, then runs agent and extension
  schema setup.

## 2. Service start and stop

- `src/chaosmind/collab/server.py:225` `create_server(...)`.
- `src/chaosmind/collab/server.py:232-233` creates `PlatformService`, which
  opens the database.
- `src/chaosmind/collab/server.py:243-245` calls `svc.jobs.start_workers(1)`.
- `src/chaosmind/collab/server.py:247-285` creates the HTTP server and an
  optional housekeeping thread.
- `src/chaosmind/collab/server.py:300` `serve(...)` calls `create_server`,
  then `httpd.serve_forever()`.
- `src/chaosmind/collab/server.py:328-340` on stop sets the housekeeping stop
  event, joins the thread, closes the HTTP server, stops the transport server,
  and calls `svc.close()`.
- `src/chaosmind/collab/base.py:95-101` `PlatformService.close()` stops the
  background job manager and closes the database.

## 3. Worker behaviour

### On start

- `src/chaosmind/collab/execution_worker.py:427` `start()` spawns worker
  threads.
- `src/chaosmind/collab/execution_worker.py:415-425` `_spawn_threads(...)` calls
  `_recover_on_start()` once, then starts the configured thread count.
- `src/chaosmind/collab/execution_worker.py:248-265` `_recover_on_start()` calls
  `recover_stale_executions(...)` and counts recovered executions.
- `src/chaosmind/collab/execution_lifecycle.py:514-532`
  `recover_stale_executions(...)` marks `running` executions with a heartbeat
  older than the cutoff as `unknown` and writes `error_json` with reason
  `stale heartbeat`.

### On an interrupted run

- `src/chaosmind/collab/execution_worker.py:338-404` `_execute_job(...)` runs the
  operation. A heartbeat thread updates `heartbeat_at` while the job runs.
- If the process is killed, the row can remain `running` with a stale
  heartbeat.
- `src/chaosmind/collab/jobs.py:228-258` `recover_abandoned(...)` handles the
  background job queue. A `running` job with an expired lease and old heartbeat
  is moved to `queued`, `cancelled`, or `failed`.

### After a restart

- The worker calls recovery before it claims new work.
- Recovered execution rows become `unknown`, not `failed`.
- `src/chaosmind/collab/execution_lifecycle.py:484-512` `retry_run(...)` refuses
  to retry an execution whose status is `unknown`. Only `failed` executions may
  be retried.

## 4. Transaction and retry boundaries

- `src/chaosmind/collab/db.py:130-148` `transaction()` commits at the end of the
  block and rolls back on exception.
- `src/chaosmind/collab/db.py:140-148` `immediate_transaction()` starts
  `BEGIN IMMEDIATE`, so writers take the SQLite write lock first.
- `src/chaosmind/collab/execution_lifecycle.py:382` `claim_execution(...)` updates
  a queued row to `running` in one immediate transaction.
- `src/chaosmind/collab/execution_lifecycle.py:396-406` `record_success(...)` and
  `record_failure(...)` update the row after the operation finishes.
- `src/chaosmind/collab/execution_lifecycle.py:484-512` `retry_run(...)` checks
  status, attempt count, and max attempts inside one immediate transaction, then
  calls `run_execution(...)` outside that transaction.
- `src/chaosmind/collab/workflow_execution.py:137-190` `recover_executions(...)`
  marks stale in-progress keys as `abandoned`.

## 5. Where data can be lost or doubled

- A process crash during `operation.run(...)` can leave the execution as
  `running`. Recovery later marks it `unknown`. The operation may have already
  written partial data, and the row cannot be retried automatically.
- `src/chaosmind/collab/execution_lifecycle.py:449-483` `run_execution(...)`
  records success only after `operation.run(...)` returns. If the process dies
  after the operation's side effects but before `record_success(...)`, the work
  is done but the status stays `running`.
- Background jobs use a lease. `src/chaosmind/collab/jobs.py:228-258`
  recovery can requeue a job if its lease expired. If the old process is still
  running, two workers can run the same job unless the lease check prevents it.
- `src/chaosmind/collab/jobs.py:92-114` deduplication relies on a unique
  constraint. If the constraint is missing or the database is restored from an
  old backup, duplicate jobs can be inserted.
- `src/chaosmind/collab/base.py:64-76` schema setup and `ensure_agent_schema`
  run during service construction. A failure part way through construction can
  leave a half-initialised database file.

## 6. Findings

- HIGH: An interrupted execution becomes `unknown` and cannot be retried.
  Status: FIXED in Round 118. `retry_unknown_execution(..., confirm=True)` moves
  an unknown row to failed and retries it; plain `retry_run` still refuses
  unknown. Source: `src/chaosmind/collab/execution_lifecycle.py`.
- HIGH: A crash after side effects but before `record_success(...)` leaves
  completed work marked as unfinished.
  Status: FIXED in Round 118 for the double-write case: `record_success` and
  `record_failure` are idempotent no-ops on finished rows and use one immediate
  transaction. Remaining window: a crash between the side effect and the
  success write still needs the operator retry path above. Source:
  `src/chaosmind/collab/execution_lifecycle.py`.
- MEDIUM: Background job recovery requeues by lease expiry. A slow job can be
  recovered while it is still running.
  Status: FIXED in Round 118 by lease fencing: a claimed job carries a lease
  token and aborts before running or writing when another worker owns it.
  Source: `src/chaosmind/collab/jobs.py`.
- MEDIUM: The in-process `RLock` only serialises one process. Multiple
  processes can write at the same time and rely on SQLite locking.
  Source: `src/chaosmind/collab/db.py:130-148`.
- LOW: Housekeeping and worker threads are daemon threads. A fast shutdown can
  end them before they finish.
  Source: `src/chaosmind/collab/server.py:247-285` and
  `src/chaosmind/collab/server.py:328-340`.
- LOW: `recover_abandoned(...)` and `_recover_on_start()` ignore exceptions.
  Source: `src/chaosmind/collab/execution_worker.py:248-265` and
  `src/chaosmind/collab/jobs.py:47-50`.

## 7. Top three items to fix

1. Add an explicit reconcile or retry path for `unknown` executions, with a
   clear operator decision, so interrupted work is not stranded.
2. Make operation success recording idempotent and closer to the side effects,
   or record a "completed" marker before external effects, to avoid lost
   completions.
3. Add lease fencing or a worker token check before a requeued background job
   runs, to prevent two workers from executing the same job.
PY