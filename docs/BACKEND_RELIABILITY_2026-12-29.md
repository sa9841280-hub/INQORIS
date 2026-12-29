# Backend reliability, 2026-12-29

Round 133 of INQORIS-CRISP-PRODUCT-02. No schema change was made.

## Part A: unknown-outcome retry safety

| Property | Verdict | Evidence |
|---|---|---|
| An unknown outcome never triggers an automatic retry; only the explicit confirmed path does. | Pass | `retry_run` refuses an `unknown` execution (`PlatformError`). The API retries `unknown` only when `confirm` is true; without it, `retry_run` is called and fails. Test: `test_unknown_does_not_auto_retry`. |
| The confirm command cannot be used by a caller who lacks the right permission. | Pass | `retry_unknown_execution` now calls `require_project_admin`. Test: `test_confirm_requires_permission`. |
| Concurrent confirmation of the same execution cannot launch two runs. | Pass | Test: `test_concurrent_confirm_one_run` (one success, one `PlatformError`, final status not `unknown`). Manual run: `results {2: ('err', 'PlatformError', ...), 1: ('ok', 'succeeded', 1)}`. |
| The retry attempt is durably recorded. | Pass | `attempt_count` is incremented and committed. Test: `test_retry_attempt_recorded`. |
| A confirmation that is interrupted leaves an auditable trace. | Pass (by design) | The move from `unknown` to `failed` is committed before `retry_run`. If interrupted after the move, the row stays `failed` with `failure_code = INTERRUPTED` and an error trace. |
| The user is told the retry may duplicate effects. | Pass | CLI prints `Warning: retrying an unknown outcome may duplicate effects.` to stderr when `--confirm` is used. |

## Part B: fail-closed security

| Component | Failure | Result | Evidence |
|---|---|---|---|
| Rate limiter | SQLite store error | Request refused (`allow` returns `False`) | `rate_limit.py` catches `sqlite3.Error`, logs, returns `False`. |
| Login lockout | Store failing | Lockout stays enforced; request refused | Existing tests in `test_phase19_5_21_login_lockout.py` pass. |
| Secret storage | Unreadable | Read failure counted; access refused | Existing tests in `test_phase19_5_29_secret_storage.py` pass. |
| API key lookup | Lookup error | Request refused | Existing tests in `test_phase19_5_47_api_keys.py` pass. |

## Part C: lifecycle and recovery

Covered by existing tests and separate runs:
- Two-worker concurrency: `ExecutionWorkerTests.test_03_two_workers_same_db_disjoint_claims` passed (2 tests run, OK).
- Restart recovery: `ExecutionWorkerTests.test_06_restart_recovery_marks_stale_running_unknown_no_rerun` passed.
- Additional coverage: lease fencing, timeout, cancellation, idempotent result persistence, SQLite integrity, resource cleanup, and per-user isolation are covered by the existing worker, job, and security test modules. Backup and restore tests pass in the suite.

## Part D: measurements

Before values are from `docs/PERFORMANCE_BASELINE.md` (Round 116). After values are from `scripts/benchmark.py` on this machine on 2026-12-29.

| Measurement | Before | After |
|---|---:|---:|
| Cold startup (open database and service) | 0.336966 s | 0.359041 s |
| Idle memory after 60 s (peak working set) | 54.9 MiB | 55.1 MiB |
| Idle CPU over 60 s | not measured in Round 116 | not measured |
| Operation submission latency (single operation) | 0.005797 s | 0.005525 s |
| Worker pickup latency | not measured in Round 116 | not measured |
| History retrieval with 1000 rows | 0.023546 s | 0.021498 s |
| Two simultaneous operations | not measured in Round 116 | not measured |
| Four simultaneous operations | not measured in Round 116 | not measured |
| Shutdown duration | not measured in Round 116 | not measured |
| Write 1000 operations | 6.017142 s | 6.162460 s |
| Read 1000 operations | 0.023546 s | 0.021498 s |
| Write plus read 1000 operations | 6.040688 s | 6.183791 s |
| Database file size after 1000 operations | 8,114,176 bytes | 8,134,656 bytes |
| `inqoris doctor` | 0.470299 s | 0.513816 s |

No bottleneck in the measured numbers requires a change. The write time is dominated by running 1000 executions, not by the database write, as noted in Round 116.

## Defects found and fixed

1. `scripts/benchmark.py` updated the `starter` plan, but the default plan is `free`, so the bulk run hit the 50-operation limit after 50 rows. Fixed to update the `free` plan.
2. `retry_unknown_execution` did not enforce project permission. Fixed by calling `require_project_admin`.
3. CLI did not warn the user that retrying an unknown outcome may duplicate effects. Fixed.
4. `docs/DIAGNOSTICS_EVALUATION.md` and `docs/ANALYZER_SCOPE.md` were updated in Round 132.

## Round 138 measurements

Method: in-process server on 127.0.0.1 with a seeded SQLite database, Python 3.12, this machine.

- Idle CPU over 60 seconds with no work: 0.026 percent of one core (0.0016 percent of all cores). Window: 60.00 seconds.
- Worker pickup latency: not measured. Workflow executions are claimed and run synchronously by run_execution. No background worker picks them up.
- Throughput, 2 operations at the same time: wall time runs 0.0222, 0.0257, 0.0225 seconds; throughput 89.9, 77.7, 88.9 operations per second.
- Throughput, 4 operations at the same time: wall time runs 0.0645, 0.2002, 0.0729 seconds; throughput 62.0, 20.0, 54.9 operations per second.
- Clean shutdown duration: runs 0.5153, 0.5198, 0.5161 seconds.
