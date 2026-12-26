# Release Candidate Checklist: INQORIS 0.1.0rc1

Target release candidate date: `2026-12-28`
Target public release date: `2027-01-02`
Status recorded at code commit: `7a79c1c` (`main`, 91 commits ahead of `origin/main`, not pushed)
Current facts for this tree: version `0.1.0rc1`, SQLite schema version `32`, full suite `1996` tests with `56` skipped and exit `0`, browser verification from the installed release candidate PASSED on real headless Chrome. Round 36 adds only documentation on top of `7a79c1c`.

## RC readiness checklist

- [x] **Full suite green on final code commit:** `Ran 1996 tests in 469.153s`, `OK (skipped=56)`, exit `0` (`m_suite39.log`, deleted after reading, Round 35, run with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, `PYTHONPATH=src`, `C:\Program Files\Git\usr\bin` on `PATH`; code commit `0ad1457`, finalized in `7a79c1c`; Round 36 changes no code and no tests).
- [x] **Schema version current and tested:** Schema version `32` in this tree, with atomic migration 32 (`5f72581`), `_ensure_table` alignment (`987144c`), and populated `workflow_execution_keys.id` (`45f5070`).
- [x] **Version current and consistent:** `0.1.0rc1` in `pyproject.toml`, package imports, `src/chaosmind/collab/server.py`, and `README.md`.
- [x] **Wheel build verified:** Clean-copy Round 35 `inqoris-0.1.0rc1-py3-none-any.whl` (`625045` bytes, SHA-256 `0f1e6117cfc88c94dcfc70c592d33a1a0af862736cfabf89ada55284dc52d2e6`) and sdist `inqoris-0.1.0rc1.tar.gz` (`802604` bytes, SHA-256 `16d449620f3df28b020a7c7a22918d8faeda1610f60d62b3318e7519356f39bf`), built with isolated `setuptools 84.2.1` (`setuptools>=77`). Earlier packaging verification: `docs/PACKAGING_VERIFICATION_2026-12-26.md`.
- [x] **Wheel install verified:** Installed into a fresh temp run venv in Round 35 (`pip install --no-deps <wheel>`), `pip show inqoris` showed `0.1.0rc1` from `site-packages`, and the server and browser checks ran from that install. Earlier checks: imports, `inqoris --help`, live server `/api/v1/health` and `/` (`docs/PACKAGING_VERIFICATION_2026-12-26.md`).
- [x] **Editable install verified:** `pip install -e .` in a fresh temp venv (`EDITABLE_PIP_EXIT:0`), import from `%TEMP%` (`EDITABLE_IMPORT_EXIT:0`), static UI reachable (`EDITABLE_STATIC_EXIT:0`) (`docs/PACKAGING_VERIFICATION_2026-12-26.md`).
- [x] **End-to-end journey verified:** `python scripts/e2e_journey.py` (`E2E_EXIT=0`, real `workflow.code.review` finding and Markdown report) and `node scripts/ui_check.mjs` (`UI_EXIT=0`) (`docs/E2E_JOURNEY_2026-12-26.md`).
- [x] **Browser verification from installed wheel:** PASSED in Round 35 with real headless Chrome, installed wheel, and clean copy (`UI_EXIT=0`; `BROWSER_PATH_EXIT=0`). Steps are listed one per row below, each marked VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy). Evidence: `docs/CLEAN_COPY_VERIFICATION_2026-12-27.md#browser-verification`.
- [x] **Push-readiness audit completed:** Read-only scan of `origin/main..HEAD` at 79 local commits found 0 real secrets, 0 blobs > 1 MB, 0 binaries, and 0 tracked junk (`docs/PUSH_READINESS_AUDIT_2026-12-26.md`). The range is now 91 local commits before the Round 36 paperwork commit; see the publication plan for the pre-push state.
- [x] **`.gitignore` gaps and owned doc paths fixed:** Added missing ignore rules, redacted personal paths in `docs/OPERATIONS.md` and `docs/BASELINE_ASSESSMENT_2026-12-26.md`, and added `[project.urls]` (`6dc871d`).
- [x] **Docs truth reconciled:** Updated `README.md`, `docs/GETTING_STARTED.md`, `docs/PUBLIC_API_REFERENCE.md`, and `docs/PROJECT_STATE.md` (`4051f67`); release notes written in `docs/RELEASE_NOTES_0.1.0rc1.md`; publication plan added in `docs/PUBLICATION_PLAN_0.1.0rc1.md` (Round 36).
- [x] **Version consistency verified:** `0.1.0rc1` matches across `pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/__init__.py` (re-export), `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py` (`INQORISPlatform/0.1.0rc1`), and `README.md` (`VERSION_SMOKE_OK`).
- [x] **Licence verified:** `LICENSE` is Apache-2.0, `pyproject.toml` uses PEP 639 `license = "Apache-2.0"` and `license-files = ["LICENSE"]`, wheel bundles `licenses/LICENSE`, and `pip show inqoris` reports `License-Expression: Apache-2.0`.
- [x] **No `501 not_implemented` routes:** The three inherited investigation routes now enforce auth/scope and return `422 capability_unavailable` (`UNIMPLEMENTED_OPERATIONS = {}`, `0f34f5b`).
- [x] **Rate limiter bounded and thread-safe:** `OrderedDict` idle sweep, `max_buckets=10_000`, `time.monotonic`, single lock (`0dcfa3b`).
- [x] **Structured HTTP access logging and TLS proxy docs added:** `chaosmind.access` logger with `CHAOSMIND_ACCESS_LOG` plus nginx/Caddy examples (`cd2d559`).
- [x] **Durable per-account login lockout added:** SQLite `login_attempts` table, defaults `5` failures / `300s` lock / `10_000` rows, `429 rate_limited` (`42c51a6`, `tests.test_phase19_5_21_login_lockout`).
- [x] **Operator-issued single-use password reset added:** SQLite `password_reset_tokens` table (SHA-256 hashes, schema stays `32`), `PASSWORD_RESET_TOKEN_BYTES=32`, `DEFAULT_PASSWORD_RESET_TTL_SECONDS=900`, CLI `inqoris auth issue-reset-token` / `reset-password`, `POST /api/v1/auth/reset-password`, lockout cleared and sessions revoked (Round 32, `tests.test_phase19_5_22_password_reset`).
- [x] **CLI version output added:** `inqoris --version`, `inqoris -V`, and `inqoris version` print only the package version (`0.1.0rc1`, read from `chaosmind.__version__`) and exit `0` (Round 34, `tests.test_phase19_5_23_cli_version`).
- [x] **Changelog file (`CHANGELOG.md`):** Created at repo root with `## 0.1.0rc1, 2026-12-28 (release candidate, not published)` linking `docs/RELEASE_NOTES_0.1.0rc1.md`.
- [x] **Dead references to untracked files removed from active tracked docs:** Removed `research/FINAL_REMEDIATION_COMPLETION_DECISION.md` from `README.md`, `SECURITY.md`, and `docs/GETTING_STARTED.md` (replaced with tracked docs); replaced `research/PHASE_6_7_FINAL_REPORT.md` in `README.md`.
- [ ] **Docker image and Compose verification:** Open; the owner has not approved installing Docker on this machine (`docker: not found`), so the image and Compose stack stay NOT VERIFIED.
- [ ] **Other browsers verified:** Open / NOT VERIFIED. Round 35 used installed headless Chrome only; Firefox, Safari, and Edge were not tested.
- [ ] **Mobile/responsive layout verified:** Open / NOT VERIFIED. Only the desktop headless Chrome viewport used by the Round 35 driver was exercised.
- [ ] **Other workspace tabs verified in browser:** Open / NOT VERIFIED. The browser path exercised login, Projects, and Executions only; Discover, Organizations, Autonomous, Knowledge, Templates, Relationships, Reviews, Network, Federation, Search, Reports, AI Assist, Invitations, and Notifications were not clicked through.
- [ ] **PostgreSQL backend verified:** Open / NOT VERIFIED. Not implemented: `src/chaosmind/collab/db_config.py` raises `NotImplementedError`; SQLite only.
- [ ] **S3 storage backend verified:** Open / NOT VERIFIED. Requires optional `boto3`, credentials, and a bucket; local filesystem storage only.
- [ ] **Live Groq provider verified:** Open / NOT VERIFIED. Groq adapter tests run offline only; live inference requires an API key and network access.
- [ ] **Personal email review in `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md`:** Open. Audit flagged `sa9841280@gmail.com` in 6 lines of that tracked file. (That file is untracked today and stays unpublished unless the owner decides otherwise.)
- [ ] **Tag `v0.1.0rc1` and push to `origin`:** Open. Marked NOT RUN until Austin approves push.

Ticked: **20** | Open: **9** (total: **29**).

## Browser-verified steps (Round 35)

All rows below are **VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy)**. The run exported `git archive HEAD` to a temp folder, built the wheel from that clean copy, installed it in a fresh venv, started the server from that install with a fresh SQLite DB on a free local port, and drove installed headless Chrome (`C:/Program Files/Google/Chrome/Application/chrome.exe`) over CDP with dependency-free Node 24 (`WebSocket` + `fetch`). Evidence: `docs/CLEAN_COPY_VERIFICATION_2026-12-27.md#browser-verification`.

| Step | Result | Evidence |
| --- | --- | --- |
| 1. App loads, signs in, shows workspace | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Login form submitted; `whoami="Signed in as browser_user"`; 16 workspace tabs visible. |
| 2. Project created from UI | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Project `Browser Sample Project 1798316186931` shown in UI and present in API project list. |
| 3. Operations list shows all four operations by name | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Select options: `code.review.report`, `code.review.static`, `workflow.code.review`, `workflow.execution`. |
| 4. Start `code.review.report` from the UI on the sample project | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Filled project id, operation, and request JSON in the UI form; message `Started run 28964551-8d38-4e53-93b7-b08db279a754.` |
| 5. Run reaches finished state and report is visible with finding at `app.py:4` | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Status `succeeded`; `#execution-detail-report` showed rendered report with `- File: app.py:4`. |
| 6. Empty required field shows a clear message and does not break the page | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Start a run message `Enter a project id to start a run.`; empty project name blocked with `Please fill out this field.`; page stayed functional. |
| 7. Existing `scripts/ui_check.mjs` from the clean copy | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | `UI_EXIT=0`: rows, operation column, steps `review,report`, Retry failed-only, HTML escaped as text, form operations, parent/child lineage. |

### Round 35 UI defects fixed

All three defects were fixed in commit `7a79c1c` (verified code state `0ad1457`, finalized as `7a79c1c`) and covered by new `tests/test_phase19_5_24_execution_report_ui.py`:

1. **Start a run could not supply request data:** the form always sent `request: {}`. Fixed with a `Request (JSON)` field (`#execution-create-request`) and JSON-object validation message `Request must be a valid JSON object.`
2. **Created executions stayed `queued` with no run action:** the form now calls `POST /api/executions/{id}/run` after create, then refreshes the list and detail panel.
3. **Execution results and reports were not visible in the UI:** `GET /api/executions/{id}` now returns parsed result as `output` and safe `report_text` (only inside `CHAOSMIND_ANALYSIS_ROOTS`, at most 1,000,000 bytes); the detail panel renders `#execution-detail-report` as text.

## Gate list for 2 January public release (`2027-01-02`)

### Must be true before `git push origin main` and GitHub release
1. Review and, if desired, redact `sa9841280@gmail.com` in `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md`.
2. Keep the 428 untracked files out of the release push (verify `git status --porcelain` shows 0 tracked modified before pushing; untracked files are 365 under `research/` and 63 under `docs/`).
3. Confirm `.github/workflows/tests.yml` passes on GitHub after pushing (Ubuntu runners have `openssl` preinstalled).
4. Re-check or refresh the push-readiness audit for the final commit range (the existing audit covers 79 local commits; this range is 91 plus the Round 36 paperwork commit).
5. Review and approve the `v0.1.0rc1` tag and `git push origin main` commands below.

### Needs Austin's explicit approval
- Pushing local commits to `origin/main` and creating/pushing tag `v0.1.0rc1`.
- Installing or running Docker to verify `Dockerfile` and `docker-compose.yml`.
- Any spending (hosting, managed PostgreSQL, S3, domain, TLS certificates).
- Enabling or testing a live external model provider (Groq API key and network).
- Enabling live payments / billing integration (target `2027-01-26`).

### Stays open and documented as a limitation for `0.1.0rc1`
- SQLite-only database (PostgreSQL raises `NotImplementedError`).
- Local filesystem storage only (S3 requires optional `boto3` and credentials).
- Plain-HTTP main server (TLS must be terminated by a reverse proxy).
- External workload sandbox disabled (static Python AST analysis only).
- Per-process in-memory rate limiting (no shared backend).
- Env-var key manager and local SQLite secret store (no KMS/Vault).
- No email verification, MFA, or SSO. Password reset uses operator-issued single-use tokens delivered out of band (added in Round 32); there is no email delivery and no public reset-request route.
- No billing, plans, or metering code.
- Three investigation routes return `422 capability_unavailable` (no backing store).
- Historical `docs/PHASE_16_REPORT.md` retains Phase 16 `501` text.
- Benchmark alias modules (`bugs_in_py.py`, `bugsinpy.py`, `bugsinpy_adapter.py`) kept on purpose for import compatibility.
- Browser verification covers only installed headless Chrome on desktop; other browsers, mobile/responsive layouts, and non-journey workspace tabs are not verified.
- Docker image and Compose, PostgreSQL, S3, and live Groq remain NOT VERIFIED.

## Release steps (NOT RUN yet)

Do **not** run any step below until Austin approves pushing. See `docs/PUBLICATION_PLAN_0.1.0rc1.md`.

1. Confirm clean tracked state and final commit:
   ```bash
   git status --short
   git rev-parse --short HEAD
   git rev-list --count origin/main..HEAD
   ```
2. Build final release artifacts outside the repo:
   ```bash
   python -m build --outdir /tmp/inqoris_release_0.1.0rc1
   ```
3. Verify SHA-256 of the built wheel and sdist and smoke-test install in a clean venv.
4. Create annotated release-candidate tag (NOT RUN):
   ```bash
   git tag -a v0.1.0rc1 -m "INQORIS 0.1.0rc1 release candidate"
   ```
5. Push branch and tag to `origin` (NOT RUN):
   ```bash
   git push origin main
   git push origin v0.1.0rc1
   ```
6. Watch `.github/workflows/tests.yml` go green on GitHub for both Python 3.10 and 3.12.
7. Draft the GitHub pre-release for `v0.1.0rc1` using `docs/RELEASE_NOTES_0.1.0rc1.md`, attach the wheel/sdist and their SHA-256 checksums, and mark it as a pre-release.
