# Clean Copy Verification — 2026-12-27

- **Commit tested:** `2955793` (`main`, 88 commits ahead of `origin/main`, not pushed)
- **Mode:** Read-only verification from an exported clean copy outside the repo. Only this report was added to the repo.
- **Working tree not used:** the clean copy was exported with `git archive HEAD`; no untracked file or local change could enter it.

## What was tested

| Step | Command | Result |
| --- | --- | --- |
| 1. Clean export | `git archive HEAD \| tar -x -C <temp>/clean` | PASS — **896** files, equal to `git ls-tree -r --name-only HEAD \| wc -l` (`896`). |
| 2. Build wheel and sdist (build isolation ON) | `<temp>/buildvenv/Scripts/python.exe -m build --outdir <temp>/dist` run from `<temp>/clean` | PASS — exit `0`, `setuptools 84.2.1`, `build 1.6.1`; no warnings. |
| 3. Install wheel and smoke checks | `<temp>/installvenv/Scripts/python.exe -m pip install --no-deps <wheel>` | PASS — install exit `0`; import, `inqoris --help`, static UI, `pip show` all pass (see below). |
| 4. End-to-end journey from installed wheel | `<temp>/installvenv/Scripts/python.exe e2e_journey.py` (script copied from clean copy into `<temp>/work`, no `src` sibling) | PASS — `E2E_EXIT=0` (see below). |
| 5. Full suite from clean copy | `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .` with `C:\Program Files\Git\usr\bin` on `PATH`, cwd `<temp>/clean` | PASS — `Ran 1989 tests in 462.737s`, `OK (skipped=56)`, `EXIT:0`; log written outside repo and deleted. |
| 6. Test change review | `git log --oneline origin/main..HEAD -- tests/` and `git diff origin/main..HEAD --stat -- tests/` | PASS — 55 test files changed; no weakening found (see below). |
| 7. Shipped facts | Python snippets from the installed wheel and clean `pyproject.toml` | PASS — schema `32`, version `0.1.0rc1`, 4 operations (see below). |
| 8. Cleanup | removed `<temp>` (clean copy, dist, both venvs, logs) | PASS — repo `git status --porcelain`: 0 tracked modified, 428 untracked; no `dist`, `build`, `egg-info`, or `m_suite37.log` left. |

The clean-copy import check printed `chaosmind.__file__` inside `<temp>/clean/src/chaosmind/__init__.py`, so the suite ran from the exported commit only.

## Artifacts

- Wheel: `inqoris-0.1.0rc1-py3-none-any.whl` — `624399` bytes — SHA-256 `8bce2fa5a59fec6f9f3e3ad69312358f3f1d31a826046c32ffe1caf90b6160fc`
- Sdist: `inqoris-0.1.0rc1.tar.gz` — `799256` bytes — SHA-256 `428fb9ad7ee0c002fdc513303446ee2b2691a133e5454cc14f5d19997b94708e`

## Installed-wheel smoke checks

- `python -c "import chaosmind, inqoris; ..."` (from `<temp>/work`): `chaosmind 0.1.0rc1` from `<temp>/installvenv/Lib/site-packages/chaosmind/__init__.py`; `inqoris 0.1.0rc1` from `<temp>/installvenv/Lib/site-packages/inqoris/__init__.py` (exit `0`).
- `inqoris --help`: exit `0`; lists commands `list-tasks, run-task, run, report, order-bias, domains, inspect-domain, models, cross-domain, solve, workflow, debug, serve, experiment, agent, executions, worker, auth`.
- `inqoris --version`: **FAIL (gap)** — exit `2`; argparse prints `error: the following arguments are required: command` because `src/chaosmind/cli.py` has no `--version` flag. Not fixed in this round (report-only round). Version is confirmed by package imports, `pip show`, and `pyproject.toml`.
- Static UI files inside installed package: `['app.js', 'index.html', 'styles.css']` (exit `0`).
- `pip show inqoris`: `Name: inqoris`, `Version: 0.1.0rc1`, `License-Expression: Apache-2.0`, `Location: <temp>\installvenv\Lib\site-packages`.

## End-to-end journey (installed wheel)

Command (from `<temp>/work`, outside the repo and with no `src` folder beside the script):
`<temp>/installvenv/Scripts/python.exe e2e_journey.py` — exit `0`.

Results:
- `POST /api/v1/auth/register` -> `201` (`e2e_user`, id `ac4f612739005caa565881f50971d9f2`).
- `POST /api/v1/auth/login` -> `200` (`has_token: true`).
- `POST /api/v1/projects` -> `201` (`e2e-journey-project`).
- `GET /api/v1/operations` -> `200` (`code.review.report`, `code.review.static`, `workflow.code.review`, `workflow.execution`).
- `POST /api/v1/projects/{id}/executions` -> `201` (`workflow.code.review`, `queued`); `run` -> `200` (`succeeded`); steps `review` + `report` both `succeeded`; children `0`.
- Stored result: `findings: 1`, `files_analyzed: 3`, `by_severity: {high: 1, low: 0, medium: 0}`, `report_path_exists: true`, `report_sha256: 56d52427ad5d60a9efe3c040d716863b2db9273e9550ed722c655df7b75590b2`.
- Report excerpt:
  ```markdown
  # E2E Journey Code Review

  ## Summary

  - files analyzed: 3
  - findings: 1
  - analysis: analyze_program
  - by severity: high 1, medium 0, low 0
  - provenance files: 3

  ## Findings

  ### 1. [HIGH] cross_file_call_binding

  - File: app.py:4
  - Message: cross-module call cannot bind to the imported signature: missing required argument 'right'
  ```

## Test-file change summary

- Commands: `git log --oneline origin/main..HEAD -- tests/`; `git diff origin/main..HEAD --stat -- tests/` -> **55 files changed, 9022 insertions(+), 58 deletions(-)**. 32 files are new test modules; 23 are existing test files.
- `test_phase10_2.py`, `test_phase10_3.py`, `test_phase10_4.py`, `test_phase10_6d.py`, `test_phase12_migration_integrity.py`, `test_phase13_migration_18.py`, `test_phase13_migration_19.py`, `test_phase13_migration_20.py`, `test_phase14_execution.py`, `test_phase14_experiments.py`, `test_phase14_lifecycle.py`, `test_phase14_validation.py`, `test_phase15_agents.py`, `test_phase16_extensions.py`, `test_phase3_platform.py`, `test_phase4_platform.py`, `test_phase5_platform.py`, `test_phase6_autonomous.py`, `test_phase7_knowledge_evolution.py`, `test_phase9_2.py`: schema version literal updated from `24` to the current version (`32`); assertions kept.
- `test_phase9_1.py`: schema version literal updated from `24` to `32`, plus 85 added lines of rate limiter tests (no assertion removed besides the version literal).
- `test_phase16_public_api.py`: expectations for the three formerly-501 investigation routes changed to `404`/`422 capability_unavailable` checks (`assertNotEqual(501, ...)` plus specific status/code assertions) and 6 new scope/capability tests added. The old `501`/`not_implemented` assertions were replaced, not dropped.
- `test_phase18_1.py`: two job idempotency/recovery tests added (44 lines).
- Checks for weakening: `git diff origin/main..HEAD -- tests/` shows **0 removed `def test_`** and **0 added `unittest.skip` / `skipIf` / `skipUnless`** lines. No deleted assertion was left unreplaced; the only removed assertions were the schema version literals and the two 501 expectations in `test_phase16_public_api.py`. **No weakening found.**

## Shipped facts

- Schema version: `PlatformService(...).db.schema_version()` -> `32` (from installed wheel).
- Version: `pyproject.toml` -> `0.1.0rc1`; `chaosmind.__version__` and `inqoris.__version__` -> `0.1.0rc1`.
- Operations registry: `GET /api/v1/operations` (authenticated probe user, installed wheel) -> `200` and `['code.review.report', 'code.review.static', 'workflow.code.review', 'workflow.execution']`.

## Differences from working-tree results

- Full suite count and skips match the working-tree run at `2955793` (`1989` tests, `56` skipped); time was `462.737s` here versus `484.874s` in the repo.
- Wheel size and SHA-256 differ from the Round 27 artifact (`618400` bytes, SHA-256 `d0651282...`) because the password reset code from Round 32 is now included.
- E2E report content matches (`app.py:4`, one high finding), with a new temp `root:` line and different `report_sha256` due to the new timestamp and path.
- `inqoris --version` was found missing (exit `2`) in this clean-copy run; fixed in Round 34 (see below).

## NOT verified

- `inqoris --version` in the clean-copy run above (flag did not exist then). **Fixed in Round 34** in commit `fix: add CLI version flag and version subcommand`: `inqoris --version`, `inqoris -V`, and `inqoris version` now print `0.1.0rc1` and exit `0`.
- Docker image build/runtime and Docker Compose stack.
- PostgreSQL backend (still raises `NotImplementedError`), S3 storage backend, and live external model provider (Groq).
- `scripts/ui_check.mjs` (node UI check) was not run this round.
- Editable install (`pip install -e .`) was not repeated this round; it was verified in Round 27.
- Nothing was pushed or tagged.
