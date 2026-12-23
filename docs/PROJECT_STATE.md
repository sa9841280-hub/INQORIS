# INQORIS Project State

- Repository: INQORIS collaborative platform
- Branch: main
- Current HEAD: 5968babb1dc810c5b919df870a97d056043a5b6e
- origin/main: f706bc52fb228e4b371fdccfa58257ee1f7e9f32
- Local ahead: 24 commits (0 behind, 24 ahead)
Written at commit 5968babb1dc810c5b919df870a97d056043a5b6e
- Untracked files: 428 docs/research files preserved, not committed
- Active milestone: Phase 19.5.1 (Execution Lifecycle Service Layer)
- Schema version: 28
- Test totals: 1783 tests ran (full regression), 56 skipped; 0 failures, 0 errors
- Owner approvals outstanding: none for this turn
- Known limitations: repo is public, 428 untracked docs/research files, SQLite-only secret store, single-machine concurrency, 56 skipped tests, no live provider, no routes yet, no background worker
- Next actions: none; lifecycle service layer is complete and tested

Status words: implemented, tested, not yet wired.

The retry limit is now a single atomic limit in workflow_executions.attempt_count vs max_attempts, decided and written in one db.immediate_transaction(). No second limit disagrees. The workflow_execution_keys gate remains for its existing callers separate from the execution path.

Routes and background worker are not wired. Concurrency guarantee is now proven by the new atomic-retry tests (15 test methods).

This record is in the commit directly on top of 5968babb1dc810c5b919df870a97d056043a5b6e.

Ahead count arithmetic: git rev-list --left-right --count origin/main...HEAD gives 0 (behind) and 24 (ahead). Plus 1 for this record commit = 25 total commits ahead after this commit.
