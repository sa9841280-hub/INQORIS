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

## Browser verification

Round 35 verified the web app in a real browser from the installed release candidate. Source fix verified at commit `0ad1457` (`main`, 91 commits ahead of `origin/main` when tested; not pushed). This section and the related doc updates are part of the same release commit.

### What was run

All work ran outside the repo in `<temp>` (`/tmp/inqoris_r35_verify`, Windows temp path):

```bash
# 1. Clean export from the commit (not the working tree)
mkdir -p <temp>/clean <temp>/work <temp>/analysis/sample_pkg <temp>/analysis/out
git archive HEAD | tar -x -C <temp>/clean
# sample tree: __init__.py, lib.py (def add(left, right)), app.py
#   from lib import add
#   <blank>
#   def main():
#       return add(1)     # line 4

# 2. Build wheel and sdist in the clean copy
cd <temp>/clean
python -m venv <temp>/buildvenv
<temp>/buildvenv/Scripts/python.exe -m pip install -q --upgrade pip setuptools wheel build
<temp>/buildvenv/Scripts/python.exe -m build --outdir dist

# 3. Install wheel into a fresh run venv
python -m venv <temp>/runvenv
<temp>/runvenv/Scripts/python.exe -m pip install -q --no-deps <temp>/clean/dist/inqoris-0.1.0rc1-py3-none-any.whl
<temp>/runvenv/Scripts/python.exe -m pip show inqoris
# Name: inqoris, Version: 0.1.0rc1, Location: <temp>\runvenv\Lib\site-packages

# 4. Start the server from the installed wheel with a fresh SQLite DB on a free port
cd <temp>/work
CHAOSMIND_ANALYSIS_ROOTS=<temp>/analysis \
  <temp>/runvenv/Scripts/python.exe -m chaosmind.cli serve \
  --db <temp>/work/platform.db --storage <temp>/work/uploads \
  --host 127.0.0.1 --port <free-port>

# 5. Chrome headless (installed Chrome, remote debugging port, temp profile)
"C:/Program Files/Google/Chrome/Application/chrome.exe" --headless=new \
  --remote-debugging-port=<cdp-port> --user-data-dir=<temp>/chrome-profile \
  --no-first-run --disable-gpu --no-sandbox --disable-dev-shm-usage about:blank

# 6. Existing UI check from the clean copy, external mode
cd <temp>/clean
node scripts/ui_check.mjs --cdp http://127.0.0.1:<cdp-port> --url http://127.0.0.1:<free-port> \
  --project <project-id> --user uicheck --password password123 --screenshot <temp>/uicheck.png
# -> UI_EXIT=0 (exit 0)

# 7. Full browser path driver (dependency-free Node 24 script, CDP via built-in WebSocket + fetch)
node <temp>/browser_path.mjs --url http://127.0.0.1:<free-port> \
  --cdp http://127.0.0.1:<cdp-port> \
  --analysis <temp>/analysis/sample_pkg --out <temp>/analysis/out \
  --user browser_user --password password123
# -> BROWSER_PATH_EXIT=0
```

- **Chrome driver:** installed `C:/Program Files/Google/Chrome/Application/chrome.exe` in headless mode with `--remote-debugging-port`, driven over Chrome DevTools Protocol (CDP) by a dependency-free Node 24 script using built-in `WebSocket` and `fetch` (same approach as `scripts/ui_check.mjs`). No Docker, Playwright, Puppeteer, or npm dependency was installed.
- **Artifacts from this clean copy:** wheel `inqoris-0.1.0rc1-py3-none-any.whl` `625045` bytes, SHA-256 `0f1e6117cfc88c94dcfc70c592d33a1a0af862736cfabf89ada55284dc52d2e6`; sdist `inqoris-0.1.0rc1.tar.gz` `802604` bytes, SHA-256 `16d449620f3df28b020a7c7a22918d8faeda1610f60d62b3318e7519356f39bf`.
- **Server data setup:** registered `uicheck` + project + succeeded `workflow.code.review` run + failed row with HTML-like request key through HTTP, then seeded the browser driver's own user through HTTP before signing in through the real login form.

### Results

**Existing `scripts/ui_check.mjs` (from the clean copy, against the installed server): PASS, `UI_EXIT=0`.**
Key output: `ROW_COUNT=2`; columns `["id","operation","status","attempt","created","failure code","action"]`; operations `["workflow.execution","workflow.code.review"]`; `DETAIL_LABELS=["id","operation","status","attempts","failure code","error","parent"]`; `DETAIL_STEP_COUNT=2` with `DETAIL_STEP_NAMES=["review","report"]`; `ESCAPE_IMAGES=0`, `ESCAPE_AS_TEXT=true`; retry attempts `0 / 1` -> `1 / 1`, `DETAIL_RELOADED_AFTER_RETRY=true`; `FORM_OPERATIONS=["code.review.report","code.review.static","workflow.code.review","workflow.execution"]`; root `dc2cfea9-f09b-4b39-95a1-8dac8cb1e6fb` and child `f43ba5c8-e7f7-4bb1-95e3-4ef455ec77bf` with `CHILD_PARENT_LINE` and `CHILDREN_COUNT=1`; `OLD_SENTENCE_GONE=true`; `LINEAGE_SHOWN=true`; screenshots written outside the repo.

**Full browser user path: PASS, `BROWSER_PATH_EXIT=0`.**

| Step | Result | Evidence |
| --- | --- | --- |
| App loads, signs in, shows workspace | PASS | `STEP_1_LOAD=PASS`; login form submitted; `whoami="Signed in as browser_user"`; 16 workspace tabs listed (`STEP_1_SIGNIN=PASS`). |
| Project created from UI | PASS | `STEP_2_CREATE_PROJECT=PASS`, project `"Browser Sample Project 1798316186931"`, id `12efddfff03f73841c0ea26258e93691`; name visible in UI and project present in API list. |
| Operations list shows all four by name | PASS | `STEP_3_OPERATIONS=PASS names=["code.review.report","code.review.static","workflow.code.review","workflow.execution"]`. |
| Start `code.review.report` from the UI on the sample project | PASS | Filled project id, operation `code.review.report`, and request JSON (static review result + `out_dir` + title) in the UI form; `STEP_4_START_REPORT=PASS execution=28964551-8d38-4e53-93b7-b08db279a754 message="Started run 28964551-8d38-4e53-93b7-b08db279a754."`. |
| Run finished and report visible in UI with finding at `app.py:4` | PASS | `STEP_5_FINISHED_REPORT=PASS status=succeeded finding="- File: app.py:4"`; detail panel `#execution-detail-report` showed rendered Markdown report (`# Browser Code Review`, findings 1, high 1, File: app.py:4); proven in UI text and API detail `report_text`. |
| Deliberate empty required field error path | PASS | Empty project id in Start a run shows `"Enter a project id to start a run."`; empty project name is blocked by `required` (`validationMessage="Please fill out this field."`, `formValid=false`); page remains functional (`page_functional=true`, `STEP_6_ERROR_PATH=PASS`). |

### Defects found and fixed

Three real UI defects blocked the path (all fixed in `0ad1457` and covered by new `tests/test_phase19_5_24_execution_report_ui.py`):

1. **The Start a run form could not supply operation request data.** It always sent `request: {}`, so `code.review.report`/`code.review.static` always failed validation. Added `Request (JSON)` textarea `#execution-create-request` (default `{}`), parsed as a JSON object, with clear error message `Request must be a valid JSON object.` on invalid input.
2. **Created executions stayed `queued`; the UI had no run action.** After `POST /api/projects/{id}/executions`, the form now calls `POST /api/executions/{id}/run`, then refreshes the execution list and detail panel.
3. **Execution results and reports were not visible in the UI.** `GET /api/executions/{id}` now returns `output` (parsed `result_json`, without adding the reserved `result` key) and `report_text` (report file content only when `report_path` is inside `CHAOSMIND_ANALYSIS_ROOTS` and at most 1,000,000 bytes). The execution detail panel shows a `Report` heading and `pre#execution-detail-report` value rendered as text (no `innerHTML`).

Focused tests after the fix (repo): `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_24_execution_report_ui tests.test_phase19_5_10_workspace_operation_ui tests.test_phase19_5_4_workspace_executions_ui tests.test_phase19_5_7_code_review_operation -q` -> `Ran 36 tests in 20.300s`, `OK`.

### NOT verified

- Only the installed Chrome path was exercised; Firefox, Safari, Edge, and mobile/responsive layouts were not tested.
- The share/import/export and other workspace tabs were not clicked through; only the login, Projects, and Executions paths required by the journey were exercised.
- Real secrets, password reset, login lockout, organizations, federation, network, AI Assist, notifications, and other non-journey UI views were not exercised in the browser.
- Docker image/Compose, PostgreSQL backend, S3 storage backend, and live Groq provider were not verified.
- The temp folder, both venvs, the server process, Chrome, and the Chrome profile were deleted after the run; artifacts and logs were outside the repo and removed.
- Nothing was pushed or tagged.

## NOT verified

- `inqoris --version` in the clean-copy run above (flag did not exist then). **Fixed in Round 34** in commit `fix: add CLI version flag and version subcommand`: `inqoris --version`, `inqoris -V`, and `inqoris version` now print `0.1.0rc1` and exit `0`.
- Docker image build/runtime and Docker Compose stack.
- PostgreSQL backend (still raises `NotImplementedError`), S3 storage backend, and live external model provider (Groq).
- `scripts/ui_check.mjs` (node UI check) was not run in the Round 30 clean-copy round; it was run in Round 35 against the installed wheel (see **Browser verification**).
- Editable install (`pip install -e .`) was not repeated this round; it was verified in Round 27.
- Nothing was pushed or tagged.
