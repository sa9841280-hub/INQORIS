# INQORIS Project State

- Repository: INQORIS collaborative platform
- Branch: main
- Current HEAD: 9aea43b
- origin/main: f706bc52fb228e4b371fdccfa58257ee1f7e9f32
- Local ahead: 33 commits (0 behind, 33 ahead)
- Written at commit 9aea43b
- Untracked files: 428 docs/research files preserved, not committed
- Active milestone: Phase 19.5.2 (Execution Lifecycle HTTP API)
- Schema version: 28
- Test totals: 1783 + 20 new tests = 1803 tests ran (full regression), 56 skipped; 1 pre-existing failure in test_phase19_4_part_b.test_recovery_changes_db_state (passes in isolation, test-ordering issue)
- Owner approvals outstanding: none for this turn
- Known limitations: repo is public, 428 untracked docs/research files, SQLite-only secret store, single-machine concurrency, 56 skipped tests, no live provider, no routes yet, no background worker
- Next actions: none; lifecycle API is wired and synchronous in the request, no background worker

Status words: lifecycle API wired, runner is synchronous in the request, no background worker

The retry limit is now a single atomic limit in workflow_executions.attempt_count vs max_attempts, decided and written in one db.immediate_transaction(). No second limit disagrees. The workflow_execution_keys gate remains for its existing callers separate from the execution path.

Routes wired (all under new /api/executions prefix, not overloading /api/workflow-executions/*):
- POST /api/projects/(project)/executions: create execution (201 on success, 200 on duplicate key+request, 409 on different request with same key)
- POST /api/executions/(execution_id)/run: run execution (200 on success, 409 on lost race, 404 unknown)
- GET /api/executions/(execution_id): get execution (200, 404 unknown)
- GET /api/projects/(project)/executions?status=&limit=: list executions (200, 400 unknown status)
- POST /api/executions/(execution_id)/retry: retry execution (409 on status/limit refusal, 404 unknown)
- POST /api/projects/(project)/executions/reconcile: reconcile executions (reports stale running rows)
- POST /api/projects/(project)/executions/recover: recover stale executions (returns count of rows changed)

Error mapping (once in one small helper):
- PlatformError and validation -> 400
- ConflictError -> 409
- not-found -> 404
- permission failure -> 403
- missing or bad token -> 401
- No raw traceback in any response. No new auth mechanism.

Phase 19.5.1 accepted: execution lifecycle service layer implemented, tested, not wired.
Phase 19.5.2: HTTP API for execution lifecycle wired, runner is synchronous in the request, no background worker. 20 new API tests added. Routes use prefix /api/executions and /api/projects/(project)/executions. Suite: Ran 1803 tests, 56 skipped, 1 failure (pre-existing test-ordering issue in test_phase19_4_part_b, passes in isolation). E2E blocked: lifecycle wired, real workflow run blocked: the real runner needs a model or network, neither is available here. Phase 19.5.2 is wired, tested, not yet used by any client.
