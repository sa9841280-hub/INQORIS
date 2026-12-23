# INQORIS Project State

- Repository: INQORIS collaborative platform
- Branch: main
- Current HEAD: bbbb66dbdfe4f16dc6fd839c6f47edd6d0a52f72
- origin/main: f706bc52fb228e4b371fdccfa58257ee1f7e9f32
- Local ahead: 16 commits
Written at commit bbbb66dbdfe4f16dc6fd839c6f47edd6d0a52f72
- Untracked files: 428 docs/research files preserved, not committed
- Latest accepted milestone: Phase 19.4 PASS WITH LIMITATIONS (idempotency part)
- Part B accepted: recovery, reconciliation, retry limits
- Part B wired: 3 routes with required auth (reconcile, recover, retry)
- run_execution_with_retry_limit has no production caller yet (defined in workflow_execution.py, not invoked from any run path)
- Active milestone: Phase 19.4 (Execution Reliability Closure)
- Pending milestones: none
- Blockers: none
- Known limitations: repo is public, 428 untracked research files, no cloud KMS, SQLite-only secret store, minute-based rate windows, single-machine concurrency, 56 skipped tests, no live provider
- Schema version: 27
- Test totals: 1768 tests ran (full regression), 56 skipped; 8 APITests passing
- Owner approvals outstanding: approval for live provider integration and optional KMS replacement
- Next actions: implement recovery and unknown-outcome reconciliation, add failure taxonomy, seek owner approval
