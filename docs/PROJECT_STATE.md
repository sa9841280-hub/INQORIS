# INQORIS Project State

- Repository: INQORIS collaborative platform
- Branch: main
- Current HEAD: 3b811608a26bc9a45f27d11584465194aad512e4
- origin/main: f706bc52fb228e4b371fdccfa58257ee1f7e9f32
- Local ahead: 42 commits (origin/main..HEAD: 34 commits up to f3f43b3 plus 1 code commit 8697ea7 plus 1 docs commit 8205374 plus 1 worker commit cc959b2 plus 1 docs commit f036f05 plus 1 operations commit 8735cda plus 1 docs commit 144be74 plus 1 CLI commit e4fc0bc plus 1 web workspace commit 3b81160 = 42 ahead, 0 behind)
- Written at commit 3b81160
- Untracked files: 428 docs/research files preserved, not committed
- Active milestone: Phase 19.5.4 workspace executions UI
- Schema version: 32
- Baseline assessment: see `docs/BASELINE_ASSESSMENT_2026-12-26.md` (recorded at commit `987144c`).
- Test totals: full regression: Ran 1847 tests in 349.123s, OK (skipped=56); post-commit full regression: Ran 1847 tests in 346.178s, OK (skipped=56); Phase 19.5.3 operations module: Ran 9 tests in 2.266s, OK; Phase 19.5.3 worker module: Ran 8 tests in 3.584s, OK; Phase 19.5.3 e2e module: Ran 13 tests in 3.194s, OK; CLI module: Ran 9 tests in 2.197s, OK; workspace UI module: Ran 5 tests in 5.938s, OK
- Owner approvals outstanding: none for this turn
- Known limitations: repo is public, 428 untracked docs/research files, SQLite-only secret store, single-machine concurrency, 56 skipped tests, no live provider, worker uses local SQLite threads only (no external queue)
- Next actions: none; HTTP routes unchanged; injected test runners skip operation validation; the worker is the asynchronous path; the CLI executions group and the web Executions section use the executions API

Status words: lifecycle API wired, HTTP run route synchronous, background worker is the asynchronous path, workflow.execution operation contract wired, executions CLI and web Executions section wired

The retry limit is now a single atomic limit in workflow_executions.attempt_count vs max_attempts, decided and written in one db.immediate_transaction(). No second limit disagrees. The workflow_execution_keys gate remains for its existing callers separate from the execution path.

Routes wired (all under new /api/executions prefix, not overloading /api/workflow-executions/*):
- POST /api/projects/(project)/executions: create execution (201 on success, 200 on duplicate key+request, 409 on different request with same key, 400 invalid request)
- POST /api/executions/(execution_id)/run: run execution (200 on success, 409 on lost race, 404 unknown)
- GET /api/executions/(execution_id): get execution (200, 404 unknown)
- GET /api/projects/(project)/executions?status=&limit=: list executions (200, 400 unknown status)
- POST /api/executions/(execution_id)/retry: retry execution (409 on status/limit refusal, 404 unknown)
- POST /api/projects/(project)/executions/reconcile: reconcile executions (reports stale running rows, returns count of rows changed)
- POST /api/projects/(project)/executions/recover: recover stale executions (returns count of rows changed)

Error mapping (once in one small helper):
- PlatformError and validation -> 400
- ConflictError -> 409
- not-found -> 404
- permission failure -> 403
- missing or bad token -> 401
- No raw traceback in any response. No new auth mechanism.

Runner contract proved:
- run_execution loads request_json and calls run_domain_workflow(domain, **request).
- request keys must be keyword names of run_domain_workflow: parts, seed, n_candidates, budget, tolerance, strategy.
- parts is a list of objects with id and optional title, description, depends_on, variable_names, objective_indexes. A parts entry with no id raises KeyError('id') in the planner and is recorded as a failed execution row.
- {} auto-splits by objectives and succeeds for domain software_debugging.
- A successful lifecycle run saves a problem_workflows row for the returned workflow_id.

Background execution worker (src/chaosmind/collab/execution_worker.py):
- Polls workflow_executions for queued rows, oldest first, optional project scope.
- Claims with claim_execution; a lost claim is skipped. Runs with run_execution (real run_domain_workflow). Heartbeats while a job runs.
- Job timeout records failed with failure_code="timeout" and message "execution exceeded job time limit of N seconds". Worker stays alive and takes the next job.
- Restart recovery calls recover_stale_executions once on start. A stale running row becomes unknown with reason "stale heartbeat"; unknown rows are never retried automatically. Failed rows are not retried automatically; retry stays a manual API call.
- stop() stops polling, lets running jobs finish or hit the limit, leaves no row running. SIGINT and SIGTERM use the same stop path.
- Config env vars: CHAOSMIND_WORKER_THREADS (default 2), CHAOSMIND_WORKER_POLL_INTERVAL (0.5), CHAOSMIND_WORKER_JOB_TIMEOUT (300), CHAOSMIND_WORKER_STALE_SECONDS (300), CHAOSMIND_WORKER_HEARTBEAT_INTERVAL (1.0), CHAOSMIND_WORKER_PROJECT (optional). DB path: CHAOSMIND_DB_PATH (default chaosmind_platform.db) or --db.
- Run: PYTHONPATH=src python -m chaosmind.collab.execution_worker --threads 2 --once [--project <id>]; CLI subcommand: python -m chaosmind.cli worker --once.
- Observability: one log line per state change on stderr with execution id, status, attempt, elapsed; stats() returns claimed, succeeded, failed, timed_out, skipped, recovered. The three outcome counters (succeeded, failed, timed_out) are read from the claimed rows when stats() is called, so a caller that sees a final row always sees that row counted; claimed, skipped and recovered stay in memory. A timed out row is a failed row with failure_code timeout.
- The HTTP run route is still synchronous; the worker is the asynchronous path. The route behaviour is unchanged.

Operation framework (src/chaosmind/collab/operations.py):
- Operation contract: name (string), validate(request) -> list of human readable error strings (empty list means valid), run(context, request) -> result dict.
- Registry: register(operation), get(name) (raises LookupError and lists known names), names() -> sorted list.
- Registered operation: workflow.execution. It wraps the existing run_domain_workflow(domain, **request) path.
- validate rejects: non-object request; request keys not in parts, seed, n_candidates, budget, tolerance, strategy; parts that is not a list; a part that is not an object; a part with no non-empty string id; seed, n_candidates, budget or tolerance that is not an integer (bool rejected); strategy that is not a string. {} is valid (runner auto-splits by objectives).
- run_execution resolves workflow.execution, validates the real path (runner is None) before any claim, records an invalid request as failed through the same failure fields (KeyError type, error message lists the validation errors, status compares-and-sets from queued/running so one caller wins and no row goes to running), and runs valid requests through operation.run. HTTP routes, status codes and error mapping are unchanged.
- Injected test runners (runner is not None) keep the direct legacy path and skip operation validation, so existing lifecycle and worker tests stay unchanged.
- Operation tests: tests/test_phase19_5_3_operations.py, 9 tests: registry lookup error and known names, names(), unknown key naming, bad parts and missing id, valid {} and parts, real run through operation, invalid request fails before runner, worker drains queued row, numeric and strategy type checks.

Phase 19.5.1 accepted: execution lifecycle service layer implemented, tested, not wired.
Phase 19.5.2: HTTP API for execution lifecycle wired, 20 API tests added. Routes use prefix /api/executions and /api/projects/(project)/executions. Phase 19.5.2 is wired and tested; the CLI executions group and the web Executions section now use it.
Phase 19.5.3: 13 end-to-end tests added in tests/test_phase19_5_3_execution_e2e.py; 8 worker tests added in tests/test_phase19_5_3_execution_worker.py; 9 operation tests added in tests/test_phase19_5_3_operations.py; 9 CLI tests added in tests/test_phase19_5_3_execution_cli.py. Suite: Ran 1847 tests in 349.123s, OK (skipped=56). Post-commit suite: Ran 1847 tests in 346.178s, OK (skipped=56).
Phase 19.5.4: 5 workspace Executions UI tests added in tests/test_phase19_5_4_workspace_executions_ui.py; the web page lists executions and retries failed rows.
