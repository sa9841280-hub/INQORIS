# INQORIS Project State

- Repository: INQORIS collaborative platform
- Branch: main
- Current HEAD: 8697ea7ae70a84fc15a1a67c377055393653ba38
- origin/main: f706bc52fb228e4b371fdccfa58257ee1f7e9f32
- Local ahead: 35 commits (origin/main..HEAD: 34 commits up to f3f43b3 plus 1 code commit 8697ea7 = 35 ahead, 0 behind)
- Written at commit 8697ea7
- Untracked files: 428 docs/research files preserved, not committed
- Active milestone: Phase 19.5.3 (Execution Lifecycle End-to-End Tests)
- Schema version: 28
- Test totals: full regression: Ran 1816 tests in 358.997s, OK (skipped=56); Phase 19.5.3 module: Ran 13 tests in 3.194s, OK
- Owner approvals outstanding: none for this turn
- Known limitations: repo is public, 428 untracked docs/research files, SQLite-only secret store, single-machine concurrency, 56 skipped tests, no live provider, no background worker
- Next actions: none; lifecycle API is wired and tested, no client uses it yet

Status words: lifecycle API wired, runner is synchronous in the request, no background worker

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

Phase 19.5.1 accepted: execution lifecycle service layer implemented, tested, not wired.
Phase 19.5.2: HTTP API for execution lifecycle wired, 20 API tests added. Routes use prefix /api/executions and /api/projects/(project)/executions.
Phase 19.5.3: 13 end-to-end tests added in tests/test_phase19_5_3_execution_e2e.py (HTTP API -> service -> real run_domain_workflow). E2E result: create 201, run 200, final status succeeded, workflow_id set, problem_workflows row exists. Suite: Ran 1816 tests in 358.997s, OK (skipped=56). Phase 19.5.2 is wired and tested and no client uses it yet.
