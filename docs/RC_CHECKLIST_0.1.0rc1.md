# Release Candidate Checklist: INQORIS 0.1.0rc1

Target release candidate date: `2026-12-28`
Target public release date: `2027-01-02`
Status recorded at code commit: `1909bf7` (`main`, 101 commits ahead of `origin/main`, not pushed); the Round 41 documentation update sits on top of this commit
Current facts for this tree: version `0.1.0rc1`, SQLite schema version `32`, full suite `2021` tests with `56` skipped and exit `0`, TOTP two-factor authentication added in Round 38 and its workspace UI browser-verified in Round 39, email verification with an offline outbox default and opt-in SMTP added in Round 40, local secret storage hardened with hashed job lease tokens, quiet failures, and owner-only SQLite/data-dir permissions in Round 41; Round 37 browser verification on `c6ea3bf` PASSED on real headless Chrome for all 7 workspace areas and all 16 existing tabs, and Round 39 PASSED all 6 MFA UI steps including the new Security tab.

## RC readiness checklist

- [x] **Full suite green on final code commit:** `Ran 2021 tests in 498.726s`, `OK (skipped=56)`, exit `0` (`m_suite45.log`, deleted after reading, Round 41, run with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, `PYTHONPATH=src`, `C:\Program Files\Git\usr\bin` on `PATH`; code/test commit `1909bf7`, Round 41 documentation update on top). Round 40 recorded `Ran 2017 tests in 485.748s`, `OK (skipped=56)`, exit `0` at `97e685a`.
- [x] **Schema version current and tested:** Schema version `32` in this tree, with atomic migration 32 (`5f72581`), `_ensure_table` alignment (`987144c`), and populated `workflow_execution_keys.id` (`45f5070`).
- [x] **Version current and consistent:** `0.1.0rc1` in `pyproject.toml`, package imports, `src/chaosmind/collab/server.py`, and `README.md`.
- [x] **Wheel build verified:** Round 37 clean-copy build from `c6ea3bf` produced `inqoris-0.1.0rc1-py3-none-any.whl` (`625401` bytes) and `inqoris-0.1.0rc1.tar.gz`, then installed and exercised in the browser pass. Round 35 recorded SHA-256 values for `7a79c1c`: wheel `625045` bytes `0f1e6117cfc88c94dcfc70c592d33a1a0af862736cfabf89ada55284dc52d2e6`, sdist `802604` bytes `16d449620f3df28b020a7c7a22918d8faeda1610f60d62b3318e7519356f39bf`, built with isolated `setuptools 84.2.1` (`setuptools>=77`). Earlier packaging verification: `docs/PACKAGING_VERIFICATION_2026-12-26.md`.
- [x] **Wheel install verified:** Installed into fresh temp run venvs in Rounds 35 and 37 (`pip install --no-deps <wheel>`), `pip show inqoris` showed `0.1.0rc1` from `site-packages`, and the server and browser checks ran from that install. Earlier checks: imports, `inqoris --help`, live server `/api/v1/health` and `/` (`docs/PACKAGING_VERIFICATION_2026-12-26.md`).
- [x] **Editable install verified:** `pip install -e .` in a fresh temp venv (`EDITABLE_PIP_EXIT:0`), import from `%TEMP%` (`EDITABLE_IMPORT_EXIT:0`), static UI reachable (`EDITABLE_STATIC_EXIT:0`) (`docs/PACKAGING_VERIFICATION_2026-12-26.md`).
- [x] **End-to-end journey verified:** `python scripts/e2e_journey.py` (`E2E_EXIT=0`, real `workflow.code.review` finding and Markdown report) and `node scripts/ui_check.mjs` (`UI_EXIT=0`) (`docs/E2E_JOURNEY_2026-12-26.md`).
- [x] **Browser verification from installed wheel:** PASSED in Round 35 (`UI_EXIT=0`; `BROWSER_PATH_EXIT=0`), Round 37 (`BROWSER_EXIT=0`, all 7 areas and all 16 then-existing tabs PASS), and Round 39 (`BROWSER_EXIT=0`, all 6 MFA UI steps PASS) with real headless Chrome, installed wheel, and clean copy. Steps are listed one per row below, each marked VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy). Round 35 evidence: `docs/CLEAN_COPY_VERIFICATION_2026-12-27.md#browser-verification`.
- [x] **Push-readiness audit completed:** Read-only scan of `origin/main..HEAD` at 79 local commits found 0 real secrets, 0 blobs > 1 MB, 0 binaries, and 0 tracked junk (`docs/PUSH_READINESS_AUDIT_2026-12-26.md`). The range is now 101 local commits at `1909bf7` before the Round 41 paperwork commit; see the publication plan for the pre-push state.
- [x] **`.gitignore` gaps and owned doc paths fixed:** Added missing ignore rules, redacted personal paths in `docs/OPERATIONS.md` and `docs/BASELINE_ASSESSMENT_2026-12-26.md`, and added `[project.urls]` (`6dc871d`).
- [x] **Docs truth reconciled:** Updated `README.md`, `docs/GETTING_STARTED.md`, `docs/PUBLIC_API_REFERENCE.md`, and `docs/PROJECT_STATE.md` (`4051f67`); release notes written in `docs/RELEASE_NOTES_0.1.0rc1.md`; publication plan added in `docs/PUBLICATION_PLAN_0.1.0rc1.md` (Round 36).
- [x] **Version consistency verified:** `0.1.0rc1` matches across `pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/__init__.py` (re-export), `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py` (`INQORISPlatform/0.1.0rc1`), and `README.md` (`VERSION_SMOKE_OK`).
- [x] **Licence verified:** `LICENSE` is Apache-2.0, `pyproject.toml` uses PEP 639 `license = "Apache-2.0"` and `license-files = ["LICENSE"]`, wheel bundles `licenses/LICENSE`, and `pip show inqoris` reports `License-Expression: Apache-2.0`.
- [x] **No `501 not_implemented` routes:** The three inherited investigation routes now enforce auth/scope and return `422 capability_unavailable` (`UNIMPLEMENTED_OPERATIONS = {}`, `0f34f5b`).
- [x] **Rate limiter bounded and thread-safe:** `OrderedDict` idle sweep, `max_buckets=10_000`, `time.monotonic`, single lock (`0dcfa3b`).
- [x] **Structured HTTP access logging and TLS proxy docs added:** `chaosmind.access` logger with `CHAOSMIND_ACCESS_LOG` plus nginx/Caddy examples (`cd2d559`).
- [x] **Durable per-account login lockout added:** SQLite `login_attempts` table, defaults `5` failures / `300s` lock / `10_000` rows, `429 rate_limited` (`42c51a6`, `tests.test_phase19_5_21_login_lockout`).
- [x] **Operator-issued single-use password reset added:** SQLite `password_reset_tokens` table (SHA-256 hashes, schema stays `32`), `PASSWORD_RESET_TOKEN_BYTES=32`, `DEFAULT_PASSWORD_RESET_TTL_SECONDS=900`, CLI `inqoris auth issue-reset-token` / `reset-password`, `POST /api/v1/auth/reset-password`, lockout cleared and sessions revoked (Round 32, `tests.test_phase19_5_22_password_reset`).
- [x] **TOTP two-factor authentication added:** standard-library RFC 6238 TOTP (6 digits, 30-second step, SHA-1, one step drift, `hmac.compare_digest`) with self-bootstrapping tables `user_mfa`, `mfa_recovery_codes`, `mfa_challenges` (schema stays `32`). `POST /api/v1/auth/mfa/enroll`, `/enroll/confirm`, `/verify`, `/disable`; 10 single-use SHA-256 recovery codes shown once; single-use sign-in challenge with 5 wrong-attempt cap; disable needs password plus code; password reset keeps the active secret and clears in-flight challenges. TOTP secret is stored as plain Base32 text in SQLite (no encryption, KMS, or Vault); no SMS or hardware keys. Round 39 added the workspace Security tab (enable, confirm with recovery codes shown once, disable) and the two-step sign-in form with recovery-code option; server values are rendered as text and secrets are cleared after use or sign-out. Tests: `tests.test_phase19_5_26_mfa_totp` (8 tests; Round 38, commit `ab70647`) and `tests.test_phase19_5_27_mfa_ui` (3 tests; Round 39, commit `2e1c9f2`). Browser-verified in Round 39 (6 steps PASS).
- [x] **Email verification and offline mail transport added (Round 40, `97e685a`):** standard-library mail module `src/chaosmind/collab/mail.py` with `outbox` default (one JSON line per message to `<data-dir>/mail_outbox.jsonl` with `to`, `subject`, `body`, `timestamp`) and opt-in `smtp` (`CHAOSMIND_MAIL_TRANSPORT=smtp` plus `CHAOSMIND_MAIL_SMTP_HOST` and `CHAOSMIND_MAIL_SMTP_PORT`; never enabled by default, not tested against a live server). Self-bootstrapping `email_verification_tokens` table and on-demand `users.email_verified` column keep schema at `32`; 32-byte URL-safe token stored only as SHA-256 hash, single use, `900`-second TTL, `10000` row cap; `POST /api/v1/auth/email/verification/request` and `/confirm`; used, unknown, and expired tokens return the same `400` message; account JSON shows `email_verified`; sign-up and login still work without an email step; mail failures do not fail sign-up or request and return `verification_sent: false` with `delivery_error`. Proven by `tests.test_phase19_5_28_email_verification` (8 tests, focused `Ran 8 tests in 2.235s`, `OK`; focused auth/API set `Ran 59 tests in 27.781s`, `OK`). No paid mail service and no delivery guarantee.
- [x] **Local secret storage hardened and quiet failures verified (Round 41, `1909bf7`):** hashed `background_jobs.lease_token` with SHA-256 on write, kept raw token in worker memory only, checked via `hmac.compare_digest` in `_lease_matches()`, and hid `lease_token` from `_row()` (`None`; schema stays `32`). Added `redact_text()` / `redact_data()` in `src/chaosmind/collab/security.py` and applied them across `JsonFormatter`, `PlatformAPI`, `execution_lifecycle.py`, `operation_workflows.py`, and `jobs.py`; removed `traceback.print_exc()` from `federation_transport_server.py`. Added best-effort owner-only permissions (`secure_sqlite_path()` setting `0600` on SQLite DB/`-wal`/`-shm` and `0700` on parent data dir, silent `OSError` skip where unsupported) called from `Database.__init__`, `Database.migrate`, `backup_sqlite`, and `restore_sqlite`. Proven by `tests.test_phase19_5_29_secret_storage` (4 tests, including real HTTP access log and error response known-key absence checks) and full suite `Ran 2021 tests in 498.726s`, `OK (skipped=56)`, exit `0`. See `docs/OPERATIONS.md#secret-storage`.
- [x] **CLI version output added:** `inqoris --version`, `inqoris -V`, and `inqoris version` print only the package version (`0.1.0rc1`, read from `chaosmind.__version__`) and exit `0` (Round 34, `tests.test_phase19_5_23_cli_version`).
- [x] **Changelog file (`CHANGELOG.md`):** Created at repo root with `## 0.1.0rc1, 2026-12-28 (release candidate, not published)` linking `docs/RELEASE_NOTES_0.1.0rc1.md`.
- [x] **Dead references to untracked files removed from active tracked docs:** Removed `research/FINAL_REMEDIATION_COMPLETION_DECISION.md` from `README.md`, `SECURITY.md`, and `docs/GETTING_STARTED.md` (replaced with tracked docs); replaced `research/PHASE_6_7_FINAL_REPORT.md` in `README.md`.
- [ ] **Docker image and Compose verification:** Open; the owner has not approved installing Docker on this machine (`docker: not found`), so the image and Compose stack stay NOT VERIFIED.
- [ ] **Other browsers verified:** Open / NOT VERIFIED. Round 35 used installed headless Chrome only; Firefox, Safari, and Edge were not tested.
- [ ] **Mobile/responsive layout verified:** Open / NOT VERIFIED. Only the desktop headless Chrome viewport used by the Round 35 driver was exercised.
- [x] **Other workspace tabs verified in browser:** VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy), Round 37: all 16 then-existing tabs loaded in desktop headless Chrome with zero JavaScript console errors. See the Round 37 table below. Round 39 added and browser-verified the new Security tab.
- [ ] **PostgreSQL backend verified:** Open / NOT VERIFIED. Not implemented: `src/chaosmind/collab/db_config.py` raises `NotImplementedError`; SQLite only.
- [ ] **S3 storage backend verified:** Open / NOT VERIFIED. Requires optional `boto3`, credentials, and a bucket; local filesystem storage only.
- [ ] **Live Groq provider verified:** Open / NOT VERIFIED. Groq adapter tests run offline only; live inference requires an API key and network access.
- [x] **Personal email review in `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md`:** Closed in Round 43. That file is tracked and now has the owner email redacted to `[owner email redacted]` (and local user paths redacted).
- [ ] **Tag `v0.1.0rc1` and push to `origin`:** Open. Marked NOT RUN until Austin approves push.

Ticked: **24** | Open: **7** (total: **31**).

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

## Browser-verified steps (Round 37)

All rows below are **VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy)**. The run exported `git archive HEAD` from `c6ea3bf` to a temp folder outside the repo, built the wheel from that clean copy, installed it in a fresh venv, started the server from that install with a fresh SQLite DB on a free local port (`CHAOSMIND_LOGIN_LOCKOUT_SECONDS=3` for the lockout window), and drove installed headless Chrome (`C:/Program Files/Google/Chrome/Application/chrome.exe`) over CDP with dependency-free Node 24. Temp copy, venvs, server, Chrome, DB, and logs were deleted after the run.

| Browser area | Result | Exact on-screen evidence |
| --- | --- | --- |
| 1. Login and logout, including wrong-password message | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Wrong password showed `invalid credentials`; valid login showed `Signed in as alice` and workspace heading `Public project discovery`; logout showed `whoami`: `Not signed in`. |
| 2. Password reset with operator-issued token through the UI | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | CLI `inqoris auth issue-reset-token --user reset_user --db <temp-db>` issued a token; filled through the new `Reset password` form; UI message `Password reset. Sign in with your new password.`; login with new password showed `Signed in as reset_user`; logout showed `Not signed in`. |
| 3. Login lockout and recovery after window | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Five failures each showed `invalid credentials`; next attempt showed `too many failed login attempts; try again later`; correct password after the 3-second window showed `Signed in as lock_user`; logout showed `Not signed in`. |
| 4. Organizations and teams: create org, add member | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Created `Browser Org 1798319682103` (`Created in Round 37 browser pass`); org list showed it with `slug: browser-org-1798319682103 · your role: owner`; invitation token shown; after member accepted, org detail Members showed `Alice Owner (@alice) — owner` and `Bob Member (@bob) — contributor`. |
| 5. Notifications: trigger one and confirm it appears | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Notifications list showed `You were invited to join a organization as contributor` / `from alice · 2026-12-26T21:14:42.625567+00:00 · unread` / `Mark read`; accepting showed `Invitation accepted.` and `No pending invitations for your email.`; inviter notification showed `bob accepted your organization invitation`. |
| 6. AI Assist: honest message when no live provider configured | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Selected adapter `local` and clicked `Run advisory assistance`; output showed `No live AI provider is configured. No AI answer was generated (model adapter unavailable).`; no live AI claim. |
| 7. All other workspace tabs load without a JS console error | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | All 16 tabs loaded: Discover (`Public project discovery`), Projects (`Your projects`), Executions (`Executions`), Organizations (`Organizations`), Autonomous (`Autonomous investigation control centre`), Knowledge (`Knowledge exploration`), Templates (`Investigation templates`), Relationships (`Relationship explorer`), Reviews (`Knowledge reviews`), Network (`Knowledge network`), Federation (`Federation identity`), Search (`Global search`), Reports (`Report centre`), AI Assist (`AI assistance (advisory)`), Invitations (`Invitations`), Notifications (`Notifications 1`); zero JavaScript console errors on every tab. |

### Round 37 UI defects fixed

Both defects were fixed in commit `c6ea3bf` and covered by new `tests/test_phase19_5_25_workspace_auth_ai_ui.py` (2 tests):

1. **No password reset form in the UI:** the auth panel had only login and register forms, so an operator-issued reset token could not be used by a user. Added `#reset-password-form` (`token`, `new_password`, `#reset-message`) and a submit handler calling `POST /api/auth/reset-password`, showing `Password reset. Sign in with your new password.` on success.
2. **AI Assist showed raw skipped JSON with `ai_generated: true` when no live provider existed:** selecting the `local` adapter printed a raw payload that could read as an AI answer. The renderer now shows `No live AI provider is configured. No AI answer was generated (model adapter unavailable).` for a skipped result, and labels non-live adapter output as advisory, not a live AI answer.

## Browser-verified steps (Round 39)

All rows below are **VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy)**. The run exported `git archive HEAD` from `2e1c9f2` to a temp folder outside the repo, built the wheel from that clean copy, installed it in a fresh venv, started the server from that install with a fresh SQLite DB on a free local port, and drove installed headless Chrome (`C:/Program Files/Google/Chrome/Application/chrome.exe`) over CDP with dependency-free Node 24. The Node script computed the TOTP code from the secret shown on screen (HMAC-SHA1, 6 digits, 30 seconds). Secret values and recovery codes are not printed here. Temp copy, venvs, server, Chrome, DB, and logs were deleted after the run.

| Step | Result | Exact on-screen evidence |
| --- | --- | --- |
| 1. Sign in without MFA works as before | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Password sign-in showed `Signed in as mfauser` and heading `Public project discovery`. |
| 2. Enable two-factor: secret and URI shown, confirm with a code, 10 recovery codes shown once | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Security tab `Enable two-factor` showed a 32-character secret and `otpauth://totp/...` URI as text (issuer `INQORIS`); confirmation code succeeded; `#mfa-recovery-codes` showed 10 codes with `Save these recovery codes now. They are shown once and will not be shown again.` and message `Two-factor enabled. Save these recovery codes now; they are shown once and will not be shown again.`; secret and URI were cleared after confirmation. |
| 3. Sign out, then sign in again: page asks for a code and no session is created before it | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | After sign-out `whoami` showed `Not signed in`; password sign-in hid `#login-form`, showed `Two-factor sign-in` with hint `Enter the 6-digit code from your authenticator app.`, left no session token in browser storage, and DB sessions stayed `2` before and `2` after the password step; workspace stayed hidden. |
| 4. Wrong code shows an error and the correct code then signs in | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Wrong code showed `invalid mfa code`, kept the code form open with no session; correct TOTP code signed in with `Signed in as mfauser` and heading `Public project discovery`. |
| 5. Recovery code sign-in works once | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | Ticking `Use a recovery code instead` changed the hint to `Enter one recovery code from your saved list.`; one recovery code signed in with `Signed in as mfauser`; a second use of the same recovery code showed `invalid mfa code`. |
| 6. Disable with password and code, then sign in with no code step | VERIFIED BY EXECUTED TEST (real Chrome, installed wheel, clean copy) | `Disable two-factor` with password and current code showed `Two-factor disabled.`; after sign-out, password sign-in showed `Signed in as mfauser` with the two-factor form hidden and the workspace visible. Zero JavaScript console errors across the run. |

### Round 39 UI notes

No UI defect was found in the browser pass. New `tests/test_phase19_5_27_mfa_ui.py` (3 tests) asserts the new ids, the login switch on `mfa_required`, the versioned MFA routes, text-only insertion, and recovery-code entry reaching `/mfa/verify`.

## Gate list for 2 January public release (`2027-01-02`)

### Must be true before `git push origin main` and GitHub release
1. Confirm `[owner email redacted]` and local user paths remain absent from tracked files (cleaned in Round 43, including tracked `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md`).
2. Keep the 428 untracked files out of the release push (verify `git status --porcelain` shows 0 tracked modified before pushing; untracked files are 365 under `research/` and 63 under `docs/`).
3. Confirm `.github/workflows/tests.yml` passes on GitHub after pushing the Round 48 fixes (not yet pushed). Run `52058977172` on `3f8af34` **failed** (`test (3.10)` `FAILED (failures=3, errors=11, skipped=50)`; `test (3.12)` cancelled): 11 `ModuleNotFoundError: No module named 'cryptography'` (workflow lacked a `pip install` step for the optional `crypto` extra), `test_srclayout_metadata` (`None != 'srclayout'` on Python 3.10 with neither `tomllib` nor `tomli`), and 2 Linux symlink failures (`test_internal_symlink_is_accepted`, `test_broken_symlink_is_reported_as_missing` returning `'path_rejected'` because `safety.py` opened the un-resolved symlink path with `O_NOFOLLOW`). Round 48 (`f66e450`, local, not pushed) added `python -m pip install -e ".[crypto]"` to `.github/workflows/tests.yml`, added a stdlib `_parse_pyproject_minimal()` Python 3.10 fallback in `src/chaosmind/ingestion/project.py`, and changed `src/chaosmind/analysis/safety.py` to `lstat`/`open` the containment-checked `real_full` path while keeping `O_NOFOLLOW`. Local full suite after fix: `Ran 2021 tests in 502.345s`, `OK (skipped=56)`, exit `0`.
4. Re-check or refresh the push-readiness audit for the final commit range (the existing audit covers 79 local commits; this range is 101 at `1909bf7` plus the Round 41 paperwork commit).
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
- Env-var key manager (`INQORIS_SECRET_MASTER_KEY` / `INQORIS_SECRET_KEY_V*`) and local SQLite secret store (no KMS/Vault; best-effort `0600`/`0700` file/dir permissions and redacted error/log paths added in Round 41). TOTP MFA secrets (`user_mfa`) and extension HMAC signer secrets (`extension_trusted_signers.secret`) are stored as plain text in SQLite with no encryption, KMS, or Vault.
- No SSO/OAuth. TOTP MFA is available in the workspace Security tab and sign-in flow, and through the HTTP/Python APIs (no SMS, no hardware security keys; no self-service recovery; Round 38 backend, Round 39 UI browser-verified). Email verification is HTTP/Python API only (Round 40): it uses the local outbox file by default or operator-configured SMTP; there is no paid mail service, no delivery guarantee, no live SMTP test, and no email verification UI. Password reset still uses operator-issued single-use tokens delivered out of band (added in Round 32) and is not emailed; there is no public reset-request route.
- No billing, plans, or metering code.
- Three investigation routes return `422 capability_unavailable` (no backing store).
- Historical `docs/PHASE_16_REPORT.md` retains Phase 16 `501` text.
- Benchmark alias modules (`bugs_in_py.py`, `bugsinpy.py`, `bugsinpy_adapter.py`) kept on purpose for import compatibility.
- Browser verification covers only installed headless Chrome on desktop; other browsers and mobile/responsive layouts are not verified. All 16 workspace tabs loaded without JavaScript console errors in Round 37.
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
