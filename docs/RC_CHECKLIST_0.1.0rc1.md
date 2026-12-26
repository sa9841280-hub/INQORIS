# Release Candidate Checklist: INQORIS 0.1.0rc1

Target release candidate date: `2026-12-28`
Target public release date: `2027-01-02`
Status recorded at commit: `42c51a6` (`main`, 86 commits ahead of `origin/main`, not pushed)

## RC readiness checklist

- [x] **Full suite green on final commit:** `Ran 1996 tests in 469.153s`, `OK (skipped=56)`, exit `0` (`m_suite39.log`, deleted after reading, Round 35, run with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, `PYTHONPATH=src`, `C:\Program Files\Git\usr\bin` on `PATH`; code commit `0ad1457`, followed by a docs-only amend).
- [x] **Schema version current and tested:** Schema version `32` with atomic migration 32 (`5f72581`), `_ensure_table` alignment (`987144c`), and populated `workflow_execution_keys.id` (`45f5070`).
- [x] **Wheel build verified:** `inqoris-0.1.0rc1-py3-none-any.whl` (`618400` bytes, `207` files, SHA-256 `d0651282f36d24c1d4ef2a281a41934b87b6fa6183f1dc6e9ff4da923e8239d6`), built with isolated `setuptools==84.2.1` (`setuptools>=77`), zero warnings (`docs/PACKAGING_VERIFICATION_2026-12-26.md`).
- [x] **Wheel install verified:** Installed into fresh temp venv (`PIP_INSTALL_EXIT:0`), imports from `site-packages` (`IMPORT_EXIT:0`), `inqoris --help` (`CLI_HELP_EXIT:0`), `pip show inqoris` (`PIP_SHOW_EXIT:0`), live server `/api/v1/health` and `/` (`SERVER_SMOKE_EXIT:0`) (`docs/PACKAGING_VERIFICATION_2026-12-26.md`).
- [x] **Editable install verified:** `pip install -e .` in fresh temp venv (`EDITABLE_PIP_EXIT:0`), import from `%TEMP%` (`EDITABLE_IMPORT_EXIT:0`), static UI reachable (`EDITABLE_STATIC_EXIT:0`) (`docs/PACKAGING_VERIFICATION_2026-12-26.md`).
- [x] **End-to-end journey verified:** `python scripts/e2e_journey.py` (`E2E_EXIT=0`, real `workflow.code.review` finding and Markdown report) and `node scripts/ui_check.mjs` (`UI_EXIT=0`) (`docs/E2E_JOURNEY_2026-12-26.md`).
- [x] **Push-readiness audit completed:** Read-only scan of `origin/main..HEAD` found 0 real secrets, 0 blobs > 1 MB, 0 binaries, and 0 tracked junk (`docs/PUSH_READINESS_AUDIT_2026-12-26.md`).
- [x] **`.gitignore` gaps and owned doc paths fixed:** Added missing ignore rules, redacted personal paths in `docs/OPERATIONS.md` and `docs/BASELINE_ASSESSMENT_2026-12-26.md`, and added `[project.urls]` (`6dc871d`).
- [x] **Docs truth reconciled:** Updated `README.md`, `docs/GETTING_STARTED.md`, `docs/PUBLIC_API_REFERENCE.md`, and `docs/PROJECT_STATE.md` (`4051f67`); release notes written in `docs/RELEASE_NOTES_0.1.0rc1.md`.
- [x] **Version consistency verified:** `0.1.0rc1` matches across `pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/__init__.py` (re-export), `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py` (`INQORISPlatform/0.1.0rc1`), and `README.md` (`VERSION_SMOKE_OK`).
- [x] **Licence verified:** `LICENSE` is Apache-2.0, `pyproject.toml` uses PEP 639 `license = "Apache-2.0"` and `license-files = ["LICENSE"]`, wheel bundles `licenses/LICENSE`, and `pip show inqoris` reports `License-Expression: Apache-2.0`.
- [x] **No `501 not_implemented` routes:** The three inherited investigation routes now enforce auth/scope and return `422 capability_unavailable` (`UNIMPLEMENTED_OPERATIONS = {}`, `0f34f5b`).
- [x] **Rate limiter bounded and thread-safe:** `OrderedDict` idle sweep, `max_buckets=10_000`, `time.monotonic`, single lock (`0dcfa3b`).
- [x] **Structured HTTP access logging and TLS proxy docs added:** `chaosmind.access` logger with `CHAOSMIND_ACCESS_LOG` plus nginx/Caddy examples (`cd2d559`).
- [x] **Durable per-account login lockout added:** SQLite `login_attempts` table, defaults `5` failures / `300s` lock / `10_000` rows, `429 rate_limited` (`42c51a6`, `tests.test_phase19_5_21_login_lockout`).
- [x] **Operator-issued single-use password reset added:** SQLite `password_reset_tokens` table (SHA-256 hashes, schema stays `32`), `PASSWORD_RESET_TOKEN_BYTES=32`, `DEFAULT_PASSWORD_RESET_TTL_SECONDS=900`, CLI `inqoris auth issue-reset-token` / `reset-password`, `POST /api/v1/auth/reset-password`, lockout cleared and sessions revoked (Round 32, `tests.test_phase19_5_22_password_reset`).
- [x] **CLI version output added:** `inqoris --version`, `inqoris -V`, and `inqoris version` print only the package version (`0.1.0rc1`, read from `chaosmind.__version__`) and exit `0` (Round 34, `tests.test_phase19_5_23_cli_version`).
- [x] **Browser verification from installed wheel:** Clean copy exported with `git archive HEAD`, wheel built and installed in a fresh venv, server started on a fresh DB/free port, driven with installed headless Chrome over CDP (Node 24 built-in WebSocket, no new dependencies). Existing `scripts/ui_check.mjs --cdp ...` from the clean copy passed (`UI_EXIT=0`); full browser path passed: load/sign-in/workspace, project created from UI, all four operations listed, `code.review.report` started from the UI, run `succeeded` with report visible in the UI containing finding `- File: app.py:4`, and empty required field error message shown without breaking the page. Found and fixed UI defects (request JSON field, auto-run after create, result/report display in detail panel) with new tests `tests.test_phase19_5_24_execution_report_ui` (Round 35, `docs/CLEAN_COPY_VERIFICATION_2026-12-27.md#browser-verification`).
- [x] **Changelog file (`CHANGELOG.md`):** Created at repo root with `## 0.1.0rc1, 2026-12-28 (release candidate, not published)` linking `docs/RELEASE_NOTES_0.1.0rc1.md`.
- [x] **Dead references to untracked files removed from active tracked docs:** Removed `research/FINAL_REMEDIATION_COMPLETION_DECISION.md` from `README.md`, `SECURITY.md`, and `docs/GETTING_STARTED.md` (replaced with tracked docs); replaced `research/PHASE_6_7_FINAL_REPORT.md` in `README.md`.
- [ ] **Docker image and Compose verification:** Open; the owner has not approved installing Docker on this machine (`docker: not found`), so the image and Compose stack stay NOT VERIFIED.
- [ ] **Personal email review in `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md`:** Open. Audit flagged `sa9841280@gmail.com` in 6 lines of that tracked file.
- [ ] **Tag `v0.1.0rc1` and push to `origin`:** Open. Marked NOT RUN until Austin approves push.

Ticked: **20** | Open: **3** (total: **23**).

## Gate list for 2 January public release (`2027-01-02`)

### Must be true before `git push origin main` and GitHub release
1. Review and, if desired, redact `sa9841280@gmail.com` in `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md`.
2. Keep the 428 untracked files out of the release push (verify `git status --porcelain` shows 0 tracked modified before pushing).
3. Confirm `.github/workflows/tests.yml` passes on GitHub after pushing (Ubuntu runners have `openssl` preinstalled).
4. Review and approve the `v0.1.0rc1` tag and `git push origin main` commands below.

### Needs Austin's explicit approval
- Pushing local commits to `origin/main` and creating/pushing tag `v0.1.0rc1` (or `v0.1.0`).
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

## Release steps (NOT RUN yet)

Do **not** run any step below until Austin approves pushing.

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
