# Phase 14 Handoff

- Date: 2026-12-21
- Code HEAD for the Phase 13.1 work: `4c15fde66d811a4d70f1898dc5ba10c2f4535eff`
  (this handoff commit adds only the two documents listed under "New commits").

## State at HEAD after Phase 13.1

- Branch: `main`.
- Phase 13.1 is complete.
- Last full-suite run at HEAD `4c15fde`:
  `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`
  - Final lines: `Ran 1342 tests in 174.821s` and `OK (skipped=56)`.
  - Exit code: 0. Failures: 0. Errors: 0. Skips: 56.
- No failure is in the trust or security group.
- The working tree has many untracked test files. The status count was 561
  before the two Phase 13.1 documents were added, and 561 after the
  documentation commit. It did not change the working tree baseline.
- No push, release or deployment was done.

## Phase 13.1 records

### Trust test fixture fix

- Commit `4c15fde66d811a4d70f1898dc5ba10c2f4535eff`:
  "Make trust fixtures time-relative and prove approval expiry is enforced".
- The 17 failing trust tests failed because the approval fixture expiry date
  had passed. The trust code correctly rejected the expired approval. The
  fixture now uses times relative to the current clock. Two tests prove the
  fixture is valid and that an expired approval is rejected.

### Migration 18 backfill verdict

- The backfill rule is correct for all reachable data.
- At schema version 17, the only value `src` can write to
  `investigations.status` is `'completed'`. The column default is also
  `'completed'`. Rows with `status='concluded'` or `status='draft'` cannot
  exist.
- The step 13.1-4 cases 1 and 3 used wrong expectations. The backfill rule
  stays as it is. Migration 18 has no change.
- The case 3 finding is real and goes to Phase 14 (see open item 1). It is not
  fixed in Phase 13.1.

## New commits from Phase 13.1

- `4c15fde66d811a4d70f1898dc5ba10c2f4535eff` — Make trust fixtures
  time-relative and prove approval expiry is enforced.
- Next commit (this handoff) — Record investigation metadata storage decision
  and Phase 14 handoff. It adds `architecture/ADR-013-INVESTIGATION_METADATA_STORAGE.md`
  and `PHASE_14_HANDOFF.md`.

## Open items for Phase 14

Status values are PLANNED or UNKNOWN only. No item is VERIFIED.

1. `run_investigation` writes `status='completed'` and leaves
   `lifecycle_state` at the column default `'draft'`. A completed
   investigation shows lifecycle `draft` (finding from step 13.1-4B).
   Status: PLANNED.
2. `lifecycle_state` and `status` can disagree. No writer updates both, and no
   database constraint links them. Status: PLANNED.
3. Migration 18 has no down path. The migration SQL alone is not idempotent.
   It is guarded by the `schema_migrations` version check in
   `Database.migrate()`. Status: UNKNOWN.
4. Evidence, hypotheses, experiments and validation results stay in JSON, as
   recorded in `architecture/ADR-013-INVESTIGATION_METADATA_STORAGE.md`.
   Status: PLANNED.
5. `investigation_knowledge_links` still serves autonomous investigations
   only. Status: PLANNED.
6. No CLI or UI exists for the new investigation routes. Status: PLANNED.
7. No load, concurrency or browser tests exist. Status: PLANNED.
8. Backups manifest reconciliation: 2 untracked files are unaccounted for,
   from Phase 10.7C. Status: UNKNOWN.
9. Governance items P-01 to P-10 in DOC-06 are nominally open. Status:
   UNKNOWN.
10. 56 skipped tests exist; the reason for each skip is not yet reviewed.
    Status: UNKNOWN.
11. Nothing was pushed, released or deployed. Remote push, release and
    deployment need Austin's explicit approval. Status: UNKNOWN.

## Do not touch

- `../CHAOSMIND_AUTONOMOUS` (branch `autonomous-overnight`).
- The 8 pre-existing modified tracked files:
  - `.github/workflows/tests.yml`
  - `README.md`
  - `SECURITY.md`
  - `architecture/DIAGNOSTIC_EVIDENCE_LAYER_V2.md`
  - `docs/GETTING_STARTED.md`
  - `src/chaosmind/evidence_v2/evidence.py`
  - `src/chaosmind/hypotheses/posterior.py`
  - `src/chaosmind/reproducibility/seeding.py`
- The 561-status working tree. It stays at 561 entries after the two
  documents are committed. Do not clean it up.
- Any database that is not a disposable temporary copy. In particular, do not
  use `scratchpad/*.db` for migrations or write tests. They are at schema
  version 14.
