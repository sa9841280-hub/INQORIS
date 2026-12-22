# INQORIS Phase 15.1 Report: Integration Readiness and Repository Integrity

This report covers Phase 15.1. It uses five labels: VERIFIED BY SOURCE INSPECTION, VERIFIED BY COMMAND, VERIFIED BY EXECUTED TEST, REPORTED and NOT VERIFIED. A deterministic test adapter is not language-model research. No external language-model provider was called in this work.

## 1. Baseline at the start of Phase 15.1

- The repository is `AR TOOLS GLOBAL/CHAOSMIND` on branch `main`. The starting HEAD was `3baf2e6` "Add INQORIS Phase 15 multi-agent engine with tests". [VERIFIED BY COMMAND]
- At the start, the working tree had eight modified tracked files and 1126 untracked files, of which 228 were under `scratchpad/`. [VERIFIED BY COMMAND]
- The eight modified tracked files were `.github/workflows/tests.yml`, `README.md`, `SECURITY.md`, `architecture/DIAGNOSTIC_EVIDENCE_LAYER_V2.md`, `docs/GETTING_STARTED.md`, `src/chaosmind/evidence_v2/evidence.py`, `src/chaosmind/hypotheses/posterior.py` and `src/chaosmind/reproducibility/seeding.py`. [VERIFIED BY COMMAND]
- HEAD was 40 commits ahead of `origin/main`. No push, tag, release or deploy was done at any point in this phase. [VERIFIED BY COMMAND]
- The Phase 15 report at `docs/PHASE_15_REPORT.md` states that a clean checkout was never tried. This report confirms that finding and proves why it failed. [VERIFIED BY SOURCE INSPECTION]
- The sibling folder `../CHAOSMIND_AUTONOMOUS` was not touched. `CHAOSMIND_Complete_Project_Guide_Dec_2026.pdf` was not opened for write, renamed or deleted. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY COMMAND]
- INQORIS stays the product name. The `chaosmind` Python namespace, the `chaosmind` command name, `CHAOSMIND_*` variables and `chaosmind_platform.db` were not renamed. [VERIFIED BY SOURCE INSPECTION]

## 2. Repository integrity: what HEAD was actually missing

- A clean export of `3baf2e6` held 306 files. Importing `chaosmind.cli` from that export failed with `ModuleNotFoundError: No module named 'chaosmind.unified'`. [VERIFIED BY COMMAND]
- The missing packages were never committed: `unified`, `core`, `models`, `sandbox`, `parsing`, `ingestion`, `domains`, `trust`, `analysis`, `benchmarks`, `paths.py`, `reproducibility/ledger.py` and the tests that cover them. The Phase 15 engine could not run from its own commit. [VERIFIED BY COMMAND]
- Adding the untracked source, tests, scripts, demos and container files to a temporary export of `3baf2e6` made import, CLI startup and all 66 Phase 15 tests pass. [VERIFIED BY EXECUTED TEST]
- 470 such files were committed as `02e7807`. The commit adds 39964 lines and deletes nothing. It changes no tracked file. [VERIFIED BY COMMAND]
- `scratchpad/` was excluded on purpose. It holds throwaway `.db` files, `.db-wal` files and generated federation `installation.key` private keys. It had 228 unreviewed files. [VERIFIED BY COMMAND]
- `.gitignore` now ignores `scratchpad/`, `*.db-wal` and `*.db-shm`, so those generated keys and databases cannot be committed by accident. Before this change, `git status` listed them as untracked. [VERIFIED BY COMMAND]
- `research/`, `docs/` and the untracked `architecture/` documents other than ADR-014 were not committed. They are reports and notes, not code needed to run the product. They remain on disk, unchanged. [VERIFIED BY COMMAND]

## 3. Repository integrity: the eight pre-existing modified files

- A clean export of HEAD after `02e7807` and `8f18748` failed three tests with `TypeError: EvidenceRecord.__init__() got an unexpected keyword argument 'file_path'`. [VERIFIED BY EXECUTED TEST]
- Root cause: the committed `src/chaosmind/evidence_v2/evidence.py` had no location fields, but the committed tests `tests/test_line_evidence.py` and `tests/test_static_reasoning.py` expect them. The worktree copy had the fields. The tests and the code were committed at different times. [VERIFIED BY SOURCE INSPECTION]
- The eight modified files were committed as `468d1e1` (302 insertions, 61 deletions). The changes are: optional `file_path`, `line_number` and `line_range` on `EvidenceRecord`; a zero-prior guard in `posterior_update`; canonical `config_fingerprint` serialization that rejects non-finite values; a CI default of `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`; and documentation that matches the code. [VERIFIED BY COMMAND, VERIFIED BY SOURCE INSPECTION]
- The working tree now has no modified tracked files. [VERIFIED BY COMMAND]
- Two earlier local commits, `3a13fe7` and `dfde50e`, were replaced by `02e7807` and `8f18748` with the same content, because the new test file `tests/test_phase15_1_integrity.py` had landed in the wrong commit. Both replaced commits were local and unpushed. `3baf2e6` was not changed. [VERIFIED BY COMMAND]
- Nothing was lost: the tree at `468d1e1` equals the tested worktree, and all earlier commits are still reachable. [VERIFIED BY COMMAND]

## 4. Finding D: the `base.py` commit boundary

- `src/chaosmind/collab/base.py` has exactly one commit in its history, `3baf2e6`. It was untracked before that commit. [VERIFIED BY COMMAND]
- The file is 446 lines. Only two of them are Phase 15 code: the import of `ensure_agent_schema` and the call to it in `PlatformBase.__init__`. The other 444 lines are pre-existing platform code: database setup, storage setup, roles, clock, ids, jobs, audit helpers and permission checks. [VERIFIED BY COMMAND, VERIFIED BY SOURCE INSPECTION]
- The file could not be left out of the Phase 15 commit. `src/chaosmind/collab/service.py` line 7 imports `PlatformBase` from it, and that file is tracked, so the engine could not import without it. [VERIFIED BY SOURCE INSPECTION]
- Decision: the boundary is not corrected. Correcting it would need a rewrite of an unpushed commit and would make `3baf2e6` unimportable. The alternative, removing `base.py` from `3baf2e6`, would break `service.py`. The file is kept whole, and this section records the exact split. [VERIFIED BY COMMAND]
- Nothing was lost. The 444 platform lines are also present in no other commit, so keeping them is the only way to keep them. [VERIFIED BY COMMAND]
- The same reasoning applies to the collab package as a whole: 99 source files were untracked at HEAD, and `02e7807` now carries them. [VERIFIED BY COMMAND]

## 5. Finding A: evidence classification and adversarial contradictions

- The defect was in `DeterministicSpecialistAdapter._analyst`. For a claim with exactly one evidence item, the code copied that item into `evidence_support` without reading its direction. [VERIFIED BY SOURCE INSPECTION]
- Effect: a claim whose only evidence is recorded as `contradicts` produced an analyst finding classed `supported`. The same claim also produced a researcher finding classed `contradicted`, so one claim appeared in two opposite buckets. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- `_experimenter` had the same defect: its finding put every evidence item of the claim, including contradicting ones, in `evidence_support`. [VERIFIED BY SOURCE INSPECTION]
- The analyst shared-evidence finding always said evidence "supports more than one claim", even when the item contradicted one of them. [VERIFIED BY SOURCE INSPECTION]
- Fix 1: the single-evidence branch now reads `direction`. A contradicting single observation goes to `evidence_contradict`, the statement says it "cannot be accepted", and the finding is classed `contradicted`. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- Fix 2: the experimenter finding now files each item under its own recorded direction. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- Fix 3: the shared-evidence finding now tracks the direction of each shared item. A support-only item goes to the support list, a contradict-only item goes to the contradict list, and an item used both ways goes to neither list. The statement says the item "is used by more than one claim", not that it supports all of them. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- Adversarial tests were added in `tests/test_phase15_1_integrity.py`, class `EvidenceDirectionTests`: a contradicting single observation is never support; ambiguous shared evidence is never listed as support; missing evidence is never reported as support; mixed evidence stays a human decision. Each test also asserts that no finding puts the same reference in both lists. [VERIFIED BY EXECUTED TEST]
- No conclusion without evidence can now be classed `supported` for these shapes: the finding needs a non-empty support list, and the synthesis code returns `insufficient_evidence` when both lists are empty. [VERIFIED BY SOURCE INSPECTION]
- One related semantic limit stays: the critic decides whether a statement already acknowledges a conflict by searching the text for words such as "contradict", "conflict" and "mixed". A claim id that contains one of those words suppresses the conflicting-evidence challenge. This is a text heuristic, not a logic check. It was observed in testing and is reported, not fixed in this phase. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]

## 6. Finding A, second defect: the stored result was not deterministic

- The full suite failed once on `test_same_inputs_on_the_same_database_give_the_same_digest` after the first round of fixes. This was a real defect, not a test problem. [VERIFIED BY EXECUTED TEST]
- Cause: `needs_human` in the stored result was built in database row order. Rows are read with `ORDER BY created_at, id`, `created_at` has one-second resolution, and ids are generated, so the order changed between runs. [VERIFIED BY SOURCE INSPECTION]
- Measurement before the fix: 40 repeated runs with the same inputs on one database gave 4 mismatches. The differing key was `needs_human` only. [VERIFIED BY COMMAND]
- Fix: `needs_human` is sorted by claim id and statement before it is stored. No other output changed. [VERIFIED BY SOURCE INSPECTION]
- Measurement after the fix: the same 40 repeated runs gave 0 mismatches. [VERIFIED BY COMMAND]
- Regression test: `StoredResultOrderTests.test_repeated_identical_runs_store_the_same_result` runs the same inputs five times and compares the full stored result, not only the digest. [VERIFIED BY EXECUTED TEST]

## 7. Finding B: adapter timeout handling

- The old implementation called `adapter.execute(brief)` and compared elapsed time after the call returned. A blocking adapter was detected afterwards, never interrupted. A hung adapter held the run open with no limit. [VERIFIED BY SOURCE INSPECTION]
- The old parallel path also used `with ThreadPoolExecutor(...)`, which waits for every submitted future at exit, so a hung adapter blocked the run twice: once in `future.result()` and again when leaving the block. [VERIFIED BY SOURCE INSPECTION]
- New behaviour in `_execute_tasks`: all prepared tasks are submitted to one pool, and each outcome is collected with `future.result(timeout=remaining)`, where `remaining` is the task timeout measured from batch start. [VERIFIED BY SOURCE INSPECTION]
- If a future does not finish in time, it is cancelled and the task gets a `timeout` outcome with error code `task_timeout`. When the batch ends, the pool is shut down with `shutdown(wait=False, cancel_futures=True)`. [VERIFIED BY SOURCE INSPECTION]
- Result: the run no longer waits for a slow adapter. A test with a 4 second adapter and a 1 second task timeout returned in under 2.5 seconds, marked the researcher task `timeout`, failed the run, left the critic and synthesizer blocked, and stored no finding from the late output. [VERIFIED BY EXECUTED TEST]
- Limit that cannot be fixed in Python: a running thread cannot be killed. A non-cooperative adapter thread can keep running after the scheduler stops waiting. Its output is discarded and never stored, and the task is already closed as `timeout`, so it cannot affect the result. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- Second limit: those worker threads are not daemon threads in `concurrent.futures`, so a still-running adapter can delay interpreter exit by its own run time. The scheduler does not wait for it, but the process exit can. [VERIFIED BY SOURCE INSPECTION]
- Third limit: run timeout is still checked between scheduling batches, not during a batch. A batch is now bounded by the largest task timeout in that batch. [VERIFIED BY SOURCE INSPECTION]
- The documentation and this report do not claim hard cancellation. The code comment states the limit in the same place as the implementation. [VERIFIED BY SOURCE INSPECTION]

## 8. Finding C: provider reporting

- Before this phase, `provider_note` was a fixed sentence: "Only deterministic adapters ran in this environment. No language-model provider was called." It was printed even when a custom provider adapter ran. The report line "Determined by: deterministic specialist adapters" was fixed text for the same reason. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- Now `_provider_note` reads the provider and determinism flag of every contribution, as recorded by the adapter identity at registration. Nothing is inferred from an adapter name. [VERIFIED BY SOURCE INSPECTION]
- If every contribution reports provider `deterministic` and determinism true, the note keeps the original honest sentence. [VERIFIED BY EXECUTED TEST]
- Otherwise the note names each provider, its task count and what the adapter reports, for example "fake-provider (1 task(s); adapter reports non-determinism)", and ends with "No determinism claim is verified here; each adapter identity reports its own flag." [VERIFIED BY EXECUTED TEST]
- The report line now reads "Determined by: " followed by the same note, so the report cannot contradict the result. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- Tests: `ProviderReportingTests` covers a deterministic-only run, a custom non-deterministic adaptive provider, and a custom adapter that reports determinism. The last case confirms the engine quotes the report and does not promote it to a verified fact. [VERIFIED BY EXECUTED TEST]
- One existing assertion was changed: the report test compared a hard-coded "deterministic specialist adapters" sentence. It now compares the report line against the result's own `provider_note`, which is a stronger check and follows the real text. No assertion was removed. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]

## 9. Finding E: the missing ADR-014

- `src/chaosmind/collab/agent_schema.py` line 10 refers to `architecture/ADR-014-AGENT-SCHEMA-BOOTSTRAP.md`. The file did not exist. A search for "ADR-014" found only that reference and the Phase 15 report note. [VERIFIED BY COMMAND]
- `architecture/` held ADR-013 and three design documents. ADR-013 was used as the format model. [VERIFIED BY COMMAND]
- ADR-014 was created with 96 lines. It records the context, the decision to use a separate `agent_schema_migrations` table at version 1, the reasons, the consequences, the tables and triggers that the bootstrap creates, the code locations, and the conditions that would justify a change. [VERIFIED BY SOURCE INSPECTION]
- The document describes the implemented code, not a plan: table names, the single call site in `base.py`, the lazy import that avoids a cycle, and the fact that the platform schema stays at 24. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- A clean checkout confirms agent schema version 1 and these tables: `agent_challenges`, `agent_execution_events`, `agent_findings`, `agent_messages`, `agent_run_evidence`, `agent_runs`, `agent_schema_migrations`, `agent_task_dependencies`, `agent_tasks`, `agents`. [VERIFIED BY EXECUTED TEST]

## 10. Finding F: the 56 skipped tests

- The full suite reports `OK (skipped=56)`. The skip count is unchanged from the Phase 15 baseline. [VERIFIED BY EXECUTED TEST]
- Skipped tests are skipped by explicit environment gates, not by silence. The reasons and counts: [VERIFIED BY EXECUTED TEST]

| Reason string | Count | What it gates |
| --- | --- | --- |
| `Docker backend unavailable` | 25 | Real container isolation, image pinning, resource limits, host filesystem isolation, timeout cleanup, fail-closed paths |
| `dynamic fixture execution requires CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1` | 18 | Diagnosis fixtures that execute repository code |
| `symlinks are not available for this user` | 7 | Symlink escapes in filesystem and path safety tests |
| `symlinks not available` | 1 | The same symlink capability, second reason string |
| `real local model tests require CHAOSMIND_RUN_REAL_MODEL=1 and a reachable model` | 2 | A real local model adapter |
| `optional: set CHAOSMIND_DEFECTS4J_DIR to a Defects4J Lang-63 checkout` | 2 | An external benchmark dataset |
| `FIFO creation is not supported on this platform` | 1 | Named pipe rejection on Windows |
| Total | 56 | |

- Skips per module: `tests.test_sandbox` 25, `tests.test_diagnosis` 18, `tests.test_security_remediation` 4, `tests.test_filesystem_safety` 3, `tests.test_reference_map` 2, `tests.test_phase2_model_integration` 2, `tests.test_phase7_3_3_adapter` 1, `tests.test_paths` 1. The total is 56. [VERIFIED BY COMMAND]
- Relevance to Phase 15.1: none of the 56 tests covers the agent engine. They cover sandbox isolation, dynamic diagnosis fixtures, symlink containment, a real local model, an external benchmark and a FIFO. [VERIFIED BY EXECUTED TEST]
- Security note: the sandbox tests are skipped because no Docker backend is available on this machine. The product refuses to execute code in that state, which is the fail-closed behaviour those tests exist to check. The skip is an environment limit, not a pass. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- The 18 dynamic fixture tests stay off by design. The CI workflow now sets `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS: "0"` explicitly, so the safe default is visible in CI rather than implied. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY COMMAND]

## 11. Finding F: clean-checkout verification

- Verification method: `git archive HEAD | tar -x -C <temp dir>`, then run the suite in the temp directory with `PYTHONPATH=src`. This is the committed tree only, with no worktree files, no ignored files and no untracked files. [VERIFIED BY COMMAND]
- At `3baf2e6`: 306 files, import failed with `ModuleNotFoundError: No module named 'chaosmind.unified'`. [VERIFIED BY COMMAND]
- At `8f18748`: 778 files, import and CLI worked, 75 Phase 15 tests passed, but the full suite failed with 3 errors from the missing `EvidenceRecord` location fields. [VERIFIED BY EXECUTED TEST]
- At `468d1e1`: 778 files. `import chaosmind.cli` succeeded. `python -m chaosmind.cli --help` printed the `inqoris` usage line with the `agent` subcommand. `python -m chaosmind.cli agent --help` printed 24 agent actions. A fresh `PlatformService` created agent schema version 1 and all ten agent tables. [VERIFIED BY COMMAND]
- At `468d1e1`, the Phase 15 suites ran with `PYTHONPATH=src python -m unittest tests.test_phase15_agents tests.test_phase15_orchestration tests.test_phase15_e2e tests.test_phase15_1_integrity`: `Ran 75 tests in 23.920s`, `OK`, exit code 0. [VERIFIED BY EXECUTED TEST]
- At `468d1e1`, the full suite ran with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`: `Ran 1541 tests in 256.010s`, `OK (skipped=56)`, exit code 0. [VERIFIED BY EXECUTED TEST]
- Dependency installation: `pyproject.toml` declares `dependencies = []`. The product uses the Python standard library only, so a clean checkout needs no package install and no provider credential. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY COMMAND]
- Migration state on a fresh database: platform schema 24, agent schema 1, idempotent second bootstrap. This was already covered by the Phase 15 tests and is unchanged by this phase. [VERIFIED BY EXECUTED TEST]

## 12. Implementation and changed-file summary

- `src/chaosmind/collab/agent_adapters.py`: the analyst single-evidence branch reads the evidence direction and files a contradicting observation under `evidence_contradict`; the analyst shared-evidence finding files each shared item by direction; the experimenter finding files each item by direction. 72 changed lines. [VERIFIED BY COMMAND]
- `src/chaosmind/collab/agent_orchestration.py`: `_timeout_outcome` helper, bounded `future.result(timeout=...)` collection, `cancel_futures` shutdown, and a comment that states the thread limit. 48 changed lines. [VERIFIED BY COMMAND]
- `src/chaosmind/collab/agent_synthesis.py`: `_provider_note` built from adapter identity flags, `needs_human` sorted by content, report "Determined by" line taken from the note. 57 changed lines. [VERIFIED BY COMMAND]
- `tests/test_phase15_1_integrity.py`: new file, 315 lines, 9 tests in three classes: evidence direction, stored result order, bounded timeout, provider reporting. [VERIFIED BY COMMAND, VERIFIED BY EXECUTED TEST]
- `tests/test_phase15_orchestration.py`: one assertion changed from a hard-coded report sentence to a comparison with `provider_note`. 3 changed lines. [VERIFIED BY COMMAND]
- `architecture/ADR-014-AGENT-SCHEMA-BOOTSTRAP.md`: new file, 96 lines. [VERIFIED BY COMMAND]
- `.gitignore`: `scratchpad/`, `*.db-wal`, `*.db-shm` added. 6 lines. [VERIFIED BY COMMAND]
- `docs/PHASE_15_1_REPORT.md`: this report. [VERIFIED BY COMMAND]
- No file was deleted. No test was removed. No assertion was weakened. [VERIFIED BY COMMAND, VERIFIED BY SOURCE INSPECTION]

## 13. Test results with exact commands

- Focused Phase 15 run in the worktree before the commits: `PYTHONPATH=src python -m unittest tests.test_phase15_agents tests.test_phase15_orchestration tests.test_phase15_e2e tests.test_phase15_1_integrity`. Result: `Ran 75 tests in 22.687s`, `OK`, exit code 0. [VERIFIED BY EXECUTED TEST]
- Worktree full suite before the commits: `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`. Result: `Ran 1541 tests in 255.766s`, `OK (skipped=56)`, exit code 0. [VERIFIED BY EXECUTED TEST]
- Clean-checkout Phase 15 run at `468d1e1`: `Ran 75 tests in 23.920s`, `OK`, exit code 0. [VERIFIED BY EXECUTED TEST]
- Clean-checkout full suite at `468d1e1`: `Ran 1541 tests in 256.010s`, `OK (skipped=56)`, exit code 0. [VERIFIED BY EXECUTED TEST]
- A failing full-suite run happened between the two: `Ran 1540 tests in 258.224s`, `FAILED (failures=1, skipped=56)`. It was the `needs_human` ordering defect in section 6. It was fixed and the suite was rerun, not skipped. [VERIFIED BY EXECUTED TEST]
- Growth in test count: 1532 at `3baf2e6` (Phase 15 report), 1541 now. The difference of 9 is the new `test_phase15_1_integrity.py` module. [VERIFIED BY COMMAND, VERIFIED BY EXECUTED TEST]
- Determinism measurement: 40 repeated identical runs on one database gave 4 mismatches before the fix and 0 after. The helper script is temporary and is not committed. [VERIFIED BY COMMAND]

## 14. Commits created in this phase

- `02e7807` "Add the platform source tree that HEAD was missing": 470 files, 39964 insertions, 0 deletions, 0 modified tracked files. [VERIFIED BY COMMAND]
- `8f18748` "Fix evidence direction, bound adapter timeouts and report providers truthfully": 7 files, 552 insertions, 45 deletions. [VERIFIED BY COMMAND]
- `468d1e1` "Commit the worktree fixes that the committed tests already relied on": 8 files, 302 insertions, 61 deletions. [VERIFIED BY COMMAND]
- The report commit that follows this section adds only `docs/PHASE_15_1_REPORT.md`. [REPORTED]
- HEAD is 43 commits ahead of `origin/main` before the report commit. [VERIFIED BY COMMAND]
- `3baf2e6` was not amended, rebased or changed. All 40 earlier commits are unchanged. [VERIFIED BY COMMAND]
- No push, tag, release, deploy or remote change was made. [VERIFIED BY COMMAND]
- The working tree has no modified tracked files after `468d1e1`. [VERIFIED BY COMMAND]

## 15. Remaining limitations and risks

- A non-cooperative adapter thread cannot be stopped in Python. The scheduler stops waiting and discards the output, but the thread runs to its own end. A provider transport must enforce its own deadline, and `LLMAdapterInterface` passes the timeout to the transport. [VERIFIED BY SOURCE INSPECTION]
- Process exit can be delayed by a still-running adapter thread, because `concurrent.futures` worker threads are not daemon threads. This phase did not change that. [VERIFIED BY SOURCE INSPECTION]
- Run timeout is checked between batches. A batch is bounded by its largest task timeout, so the overshoot is bounded, not zero. [VERIFIED BY SOURCE INSPECTION]
- The critic's conflict acknowledgement is a keyword search on the statement. It can be suppressed by a word in a claim id. This is a heuristic weakness in challenge selection, not in classification. [VERIFIED BY SOURCE INSPECTION]
- The deterministic adapter is rule-based test output. Nothing here is language-model research, and agreement between deterministic agents is not independent verification. This did not change. [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- `research/` and `docs/` remain untracked. The historical reports and backups are preserved on disk but are still outside version control, so a clone still does not contain them. [VERIFIED BY COMMAND]
- The sandbox isolation tests cannot run on this machine because Docker is not available. Their pass state is unknown here. [NOT VERIFIED]
- `tests/test_phase15_1_integrity.py` measures a wall-clock bound under 2.5 seconds for a 4 second adapter. On a very slow or heavily loaded machine that margin could be too small. It passed on this machine in the worktree and in the clean checkout. [REPORTED]
- The clean checkout was verified on Windows with CPython from PATH. It was not verified on Linux, on another Python version, or with a package install. [NOT VERIFIED]
- No real provider was integrated and no paid dependency was added. This was out of scope by instruction. [VERIFIED BY SOURCE INSPECTION]

## 16. Recommended next milestone

- Recommended: commit `research/` and `docs/` in one clearly labelled archive commit, so a clone contains the project's own evidence history. They are 428 files of reports and notes and no code. [VERIFIED BY COMMAND]
- After that: decide on real provider integration as its own phase, with a cost limit, a deadline enforced by the transport and an explicit "model output is not verified" label. [REPORTED]
- Defer Phase 16 capability work until the two items above are decided, because both change the baseline that new features would sit on. [REPORTED]

## Blocked, unknown and owner decisions

BLOCKED:

- No work item is blocked. Every acceptance criterion was checked in this work. [VERIFIED BY COMMAND]
- Push, tag, release and deploy remain outside the authorized scope and were not done. [VERIFIED BY COMMAND]

UNKNOWN:

- Whether the 25 Docker sandbox tests pass on a machine with a working container backend is unknown. Docker is not available here. [NOT VERIFIED]
- Whether the 18 dynamic fixture diagnosis tests pass when enabled is unknown. They run repository code and are off by default. [NOT VERIFIED]
- Whether the whole suite passes on Linux or on another Python version is unknown. Only Windows with the local CPython was run. [NOT VERIFIED]
- Whether a real language-model provider would meet the adapter contract in practice is unknown. No provider was called. [NOT VERIFIED]
- Whether the two earlier failed agent runs reported in the Phase 15 report had other effects is unknown. They are user-reported history. [REPORTED]

OWNER DECISIONS:

- Decide whether to commit `research/` and `docs/` as an archive commit, which would make a clone self-contained. [VERIFIED BY COMMAND]
- Decide whether to accept the 444 non-Phase-15 lines of `base.py` inside `3baf2e6` as recorded, or to authorize a history rewrite of an unpushed commit to split it. [VERIFIED BY SOURCE INSPECTION]
- Decide whether to add a real provider behind `LLMAdapterInterface`, and with which cost and deadline limits. [VERIFIED BY SOURCE INSPECTION]
- Decide whether the critic should stop using keyword matching to decide that a finding acknowledges a conflict, and use a structural field instead. [VERIFIED BY SOURCE INSPECTION]
- Decide when to push the 43 commits that are ahead of `origin/main`. [VERIFIED BY COMMAND]

## How to verify this report

- Commit shape: `git show --stat 02e7807 8f18748 468d1e1`. [VERIFIED BY COMMAND]
- Branch position: `git rev-list --count origin/main..HEAD`, which returned 43 before the report commit. [VERIFIED BY COMMAND]
- Clean checkout: `git archive HEAD | tar -x -C /tmp/inq && cd /tmp/inq && PYTHONPATH=src python -m chaosmind.cli --help`. [VERIFIED BY COMMAND]
- Phase 15 tests: `PYTHONPATH=src python -m unittest tests.test_phase15_agents tests.test_phase15_orchestration tests.test_phase15_e2e tests.test_phase15_1_integrity`. Expected: 75 tests, OK. [VERIFIED BY EXECUTED TEST]
- Full suite: `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`. Expected: 1541 tests, OK, 56 skipped. [VERIFIED BY EXECUTED TEST]
- Determinism: run the same orchestration twice on one database and compare the stored result, including `needs_human`. [VERIFIED BY COMMAND]
