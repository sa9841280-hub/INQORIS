# Project State

## Wired State

- Phase 19.4 Part B: 3 routes + 3 handlers in `src/chaosmind/collab/api.py`
  - `POST /api/workflow-executions/reconcile` → `_h_reconcile_execution`
  - `POST /api/workflow-executions/recover` → `_h_run_recovery`
  - `POST /api/workflow-executions/retry` → `_h_retry_execution`
- `run_execution_with_retry_limit()` in `src/chaosmind/collab/workflow_execution.py`
- Retry limit enforced through API: 3 allowed, 4th returns 400 with failure_code
- Auth: all 3 routes require token (401/403 without)

## Test Results

- Full suite: 1768 tests, OK (skipped=56)
- APITests: 8/8 passing
- Log: /tmp/phase194_partB_wired.log

## Git

- HEAD: de7d25955a7835ae8363f8f8cf2af549b84a72ed
- Ahead of origin/main: 14
- Written at commit de7d25955a7835ae8363f8f8cf2af549b84a72ed