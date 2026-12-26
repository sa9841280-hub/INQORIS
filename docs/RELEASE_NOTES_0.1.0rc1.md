# INQORIS 0.1.0rc1 Release Notes

Target release candidate date: `2026-12-28`
Target public release date: `2027-01-02`
Source commit documented here: `97e685a` (branch `main`, 99 commits ahead of `origin/main`, not pushed; Round 40 documentation update on top)
Current facts for this tree: version `0.1.0rc1`, SQLite schema version `32`, full suite `Ran 2017 tests in 485.748s`, `OK (skipped=56)`, exit `0`.

## What this release is

INQORIS is an open, model-independent problem-solving platform written in Python using only the standard library for core runtime. This is a pre-release candidate (`0.1.0rc1`).

- Python package name: `inqoris` (`pyproject.toml`)
- Version: `0.1.0rc1` (`pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py`, `README.md`)
- Licence: Apache License, Version 2.0 (`LICENSE`, PEP 639 `License-Expression: Apache-2.0`)
- Legacy command and import compatibility: `chaosmind` CLI alias and `chaosmind` Python import namespace remain present alongside `inqoris`.
- Requires Python 3.10 or newer (`pyproject.toml`).

## What works and was proven

Every item below cites the repo document or command that proved it.

- **End-to-end user journey from a clean database:** `python scripts/e2e_journey.py` registered a user, signed in, created a project, listed operations, created and ran `workflow.code.review` on a 3-file sample Python package, polled to `succeeded`, fetched steps (`review`, `report`) and children (`0`), detected a real cross-module argument-count defect at `app.py:4`, and wrote a Markdown report with SHA-256 provenance (`E2E_EXIT=0`). See [docs/E2E_JOURNEY_2026-12-26.md](E2E_JOURNEY_2026-12-26.md).
- **Operations registry:** Four registered operations returned by `GET /api/v1/operations`: `code.review.report`, `code.review.static`, `workflow.code.review`, and `workflow.execution`. See [docs/OPERATIONS.md](OPERATIONS.md) and [docs/E2E_JOURNEY_2026-12-26.md](E2E_JOURNEY_2026-12-26.md).
- **HTTP API and web UI:** Versioned `/api/v1/...` and legacy `/api/...` routes with OpenAPI 3.0.3 generation (`GET /api/v1/openapi.json`), project workspaces, Executions tab, Retry on failed rows only, text escaping, parent/child lineage display, a Start a run form with request JSON, automatic run after create, and report text visible in the execution detail panel. Proven by `node scripts/ui_check.mjs` (`UI_EXIT=0`), `tests.test_phase19_5_24_execution_report_ui`, and Round 35 browser verification from the installed wheel (`docs/CLEAN_COPY_VERIFICATION_2026-12-27.md#browser-verification`).
- **Async execution and background worker recovery:** `async: true` queueing (`202`), atomic claiming, heartbeats, timeout handling, restart recovery (`unknown` state for stale running rows), DB-derived worker outcome counts, and supervised `inqoris worker start|status|stop`. Proven by `tests.test_phase19_5_9_async_execution`, `tests.test_phase19_5_3_execution_worker`, `tests.test_phase19_5_11_worker_service`, `tests.test_phase19_5_12_migration_recovery`, and `tests.test_phase19_5_16_worker_timeout_determinism` in the full suite. See [docs/BASELINE_ASSESSMENT_2026-12-26.md](BASELINE_ASSESSMENT_2026-12-26.md).
- **Execution lineage:** `parent_execution_id` (migration 31), cycle and depth-8 checks, same-project enforcement, and `GET /api/executions/{id}/children`. Proven by `tests.test_phase19_5_15_execution_lineage` and `scripts/ui_check.mjs`. See [docs/PUBLIC_API_REFERENCE.md](PUBLIC_API_REFERENCE.md).
- **SQLite schema version 32 and key table fixes:** Atomic Python migration 32 rebuilds `workflow_execution_keys` to `REAL NOT NULL` time columns inside the same `BEGIN IMMEDIATE` transaction as `schema_migrations` (`5f72581`). `workflow_execution._ensure_table` matches migration 32 (`987144c`). `start_execution` populates `workflow_execution_keys.id` with `str(uuid.uuid4())` on every insert (`45f5070`). Proven by `tests.test_phase19_5_17_execution_key_times` and `tests.test_phase19_5_20_execution_key_id`.
- **Structured HTTP access logging:** JSON lines emitted after response send on named logger `chaosmind.access` (controlled by `CHAOSMIND_ACCESS_LOG`, default `True` in `serve()`, `False` in `create_server()`). Strips query strings and never logs headers, cookies, tokens, passwords, or request bodies. Reverse-proxy TLS guidance is in [docs/OPERATIONS.md](OPERATIONS.md). Proven by `tests.test_phase19_5_19_server_access_log` (`Ran 5 tests in 5.825s`, `OK`).
- **Bounded, thread-safe rate limiter:** `OrderedDict` token bucket in `src/chaosmind/collab/rate_limit.py` with amortized O(1) idle eviction, hard cap `max_buckets=10_000`, `time.monotonic`, and a single lock. Proven by `tests.test_phase9_1` and `tests.test_phase16_security` (`Ran 37 tests in 5.970s`, `OK`).
- **Wheel build, wheel install, and editable install:** Clean-copy Round 35 built `inqoris-0.1.0rc1-py3-none-any.whl` (`625045` bytes, SHA-256 `0f1e6117cfc88c94dcfc70c592d33a1a0af862736cfabf89ada55284dc52d2e6`) and sdist `inqoris-0.1.0rc1.tar.gz` (`802604` bytes, SHA-256 `16d449620f3df28b020a7c7a22918d8faeda1610f60d62b3318e7519356f39bf`) with isolated `setuptools 84.2.1` (`setuptools>=77`), containing `chaosmind`, `inqoris`, all 3 static UI files (`app.js`, `index.html`, `styles.css`), and `licenses/LICENSE`. The wheel was installed in a fresh temp venv in Round 35 and used for the server and browser checks. Earlier packaging verification (`docs/PACKAGING_VERIFICATION_2026-12-26.md`) covered wheel install, `pip install -e .`, `inqoris --help`, and live server smoke checks.
- **Durable per-account login lockout:** SQLite table `login_attempts` (SHA-256 hashed account keys, created on demand so schema version stays `32`). Defaults: `CHAOSMIND_LOGIN_MAX_FAILURES=5`, `CHAOSMIND_LOGIN_LOCKOUT_SECONDS=300`, `CHAOSMIND_LOGIN_MAX_LOCK_RECORDS=10000`. Locked accounts (known or unknown) return `429 rate_limited` without revealing account existence, clear on successful login, recover from clock skew with a warning on `chaosmind.auth`, and prune expired/oldest rows (`42c51a6`). Proven by `tests.test_phase19_5_21_login_lockout` and the focused auth/API set (`Ran 90 tests in 37.794s`, `OK`).
- **Operator-issued single-use password reset:** Password reset stays operator-issued and is not sent through the mail transport. `PlatformService.issue_password_reset_token` (CLI `inqoris auth issue-reset-token --user <name>`) creates a 32-byte URL-safe token, stores only its SHA-256 hash in the self-bootstrapping SQLite table `password_reset_tokens` (schema stays `32`), and expires after `900` seconds. `PlatformService.reset_password` / `POST /api/v1/auth/reset-password` / CLI `inqoris auth reset-password` accepts the token and a new password, rejects bad, used and expired tokens with the same `400` error, refuses a weak password without consuming the token, clears account login lockout, and revokes all existing sessions. Proven by `tests.test_phase19_5_22_password_reset` (Round 32).
- **TOTP two-factor authentication (Round 38, `ab70647`):** standard-library RFC 6238 TOTP (6 digits, 30-second step, SHA-1 default, one step of clock drift, `hmac.compare_digest`) using only `hmac`, `hashlib`, `base64`, `secrets`, and `struct`. Self-bootstrapping SQLite tables `user_mfa`, `mfa_recovery_codes`, and `mfa_challenges` keep schema version at `32`. Added `POST /api/v1/auth/mfa/enroll` (pending secret plus `otpauth://` URI), `/enroll/confirm` (activates MFA and returns 10 single-use SHA-256-hashed recovery codes once), `/verify` (single-use short-lived sign-in challenge accepting TOTP or recovery code; wrong code keeps the challenge alive; bounded wrong attempts invalidate it), and `/disable` (requires current password plus valid code). Accounts without MFA keep the existing login response. Password reset keeps the active TOTP secret and clears in-flight challenges. TOTP secret is stored as plain Base32 text in SQLite; there is no encryption, KMS, or Vault, and no SMS or hardware security key. Round 39 adds the workspace UI: a Security tab with Enable two-factor (secret and `otpauth://` URI shown as text), Confirm two-factor with 10 recovery codes shown once and a save-now warning, Disable two-factor with password plus code, and a two-step sign-in form that switches on the MFA challenge and offers `Use a recovery code instead`. All server values are inserted as text, secrets are cleared after use or sign-out, and nothing is logged. Proven by `tests.test_phase19_5_26_mfa_totp` (8 tests) and `tests.test_phase19_5_27_mfa_ui` (3 tests, focused `Ran 3 tests in 3.479s`, `OK`; focused UI/auth set `Ran 71 tests in 41.031s`, `OK`), and browser-verified in Round 39 from the installed wheel (`BROWSER_EXIT=0`, 6 steps PASS: sign-in, enable with secret/URI and 10 recovery codes, no session before MFA code, wrong code then correct code, one-time recovery code, disable then password-only sign-in).
- **Email verification with offline mail transport (Round 40, `97e685a`):** standard-library mail module `src/chaosmind/collab/mail.py` with two transports selected by `CHAOSMIND_MAIL_TRANSPORT` (`outbox` default; `smtp` opt-in only when `CHAOSMIND_MAIL_SMTP_HOST` and `CHAOSMIND_MAIL_SMTP_PORT` are set; never enabled by default, no network calls by default, and not tested against a live server). Outbox writes one JSON line per message to `<data-dir>/mail_outbox.jsonl` with exactly `to`, `subject`, `body`, and `timestamp`. Self-bootstrapping SQLite table `email_verification_tokens` and on-demand `users.email_verified` column keep schema at `32`; 32-byte URL-safe token stored only as SHA-256 hash, single use, `900`-second default TTL, `10000` row cap. `POST /api/v1/auth/email/verification/request` (signed-in) and `/confirm` (token in body); used, unknown, and expired tokens return the same `400` message. Account JSON now includes `email_verified`; sign-up and login stay unchanged with no email step and no lockout; a mail transport failure is caught and reported as `verification_sent: false` with `delivery_error`, and neither the token nor the message body is logged. No paid mail service and no delivery guarantee; the outbox file is local and the SMTP path is untested against a live server. Proven by `tests.test_phase19_5_28_email_verification` (8 tests, focused `Ran 8 tests in 2.235s`, `OK`; focused auth/API set `Ran 59 tests in 27.781s`, `OK`).
- **Browser verification from the installed wheel (Round 35):** Clean copy exported from `git archive HEAD` (Round 35 code, finalized in `7a79c1c`), wheel built and installed in a fresh temp venv, server started from that install on a fresh SQLite DB and free local port with `CHAOSMIND_ANALYSIS_ROOTS`. Installed headless Chrome was driven over CDP by a dependency-free Node 24 script (built-in `WebSocket` + `fetch`; no Docker/Playwright/npm dependencies). Existing `scripts/ui_check.mjs` passed (`UI_EXIT=0`), and the full browser path passed (`BROWSER_PATH_EXIT=0`): app load/sign-in/workspace, project creation from the UI, all four operation names listed, `code.review.report` started from the UI and finished `succeeded`, rendered report visible in the execution detail panel with finding `- File: app.py:4`, and empty required field error message shown while the page stayed functional. Three UI defects were found and fixed in `7a79c1c`: the Start a run form always sent an empty request (added `Request (JSON)` field with validation), created executions were never run from the UI (now calls `/run` after create), and execution results/reports were not exposed or shown (`GET /api/executions/{id}` now returns `output` and safe `report_text`; detail panel renders `#execution-detail-report` as text). New tests: `tests.test_phase19_5_24_execution_report_ui`. See [docs/CLEAN_COPY_VERIFICATION_2026-12-27.md](CLEAN_COPY_VERIFICATION_2026-12-27.md#browser-verification).
- **Full automated test suite on `97e685a` (Round 40):** `Ran 2017 tests in 485.748s`, `OK (skipped=56)` with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, `PYTHONPATH=src`, and `C:\Program Files\Git\usr\bin` on `PATH` (exit code `0`). Round 39 recorded `Ran 2009 tests in 477.616s`, `OK (skipped=56)`, exit `0` at `2e1c9f2`.
- **Publication plan:** [docs/PUBLICATION_PLAN_0.1.0rc1.md](PUBLICATION_PLAN_0.1.0rc1.md) lists the exact unpublished tag/push commands, the 91 local commits, the tracked file list, the untracked files that stay out, and the owner approvals still needed.

## How to install

### Option 1: Wheel install (verified in Rounds 26, 27, and 35)

See [docs/PACKAGING_VERIFICATION_2026-12-26.md](PACKAGING_VERIFICATION_2026-12-26.md) and [docs/CLEAN_COPY_VERIFICATION_2026-12-27.md](CLEAN_COPY_VERIFICATION_2026-12-27.md#browser-verification).

```bash
python -m venv .venv
# activate .venv, then:
pip install inqoris-0.1.0rc1-py3-none-any.whl
inqoris --help
inqoris serve --host 127.0.0.1 --port 8000
```

### Option 2: From source (verified editable install in Round 27)

See [docs/GETTING_STARTED.md](GETTING_STARTED.md).

```bash
git clone https://github.com/sa9841280-hub/INQORIS.git INQORIS
cd INQORIS
python -m venv .venv
# activate .venv, then:
pip install -e .
inqoris list-tasks
```

For production-style self-hosting, bind `inqoris serve --host 127.0.0.1` behind a TLS-terminating reverse proxy as described in [docs/OPERATIONS.md](OPERATIONS.md).

## What does NOT work or is not proven

Stated plainly without softening (see [docs/BASELINE_ASSESSMENT_2026-12-26.md](BASELINE_ASSESSMENT_2026-12-26.md)):

- **Docker image and Compose are not verified:** `Dockerfile` and `docker-compose.yml` were not built or run. Docker is not installed or approved on this machine.
- **Other browsers and mobile layout are not verified:** Round 37 verified all 16 then-existing workspace tabs and 7 auth/workspace areas in installed headless Chrome on desktop; Round 39 added the Security tab and browser-verified the 6 MFA UI steps in installed headless Chrome on desktop; Firefox, Safari, Edge, and mobile/responsive layouts were NOT tested in a browser.
- **PostgreSQL backend is not implemented:** `src/chaosmind/collab/db_config.py` raises `NotImplementedError` for PostgreSQL. Only SQLite is supported.
- **S3 storage backend is not verified:** requires optional `boto3` (not in runtime dependencies), credentials, and an external bucket. Only local filesystem storage works out of the box.
- **Live external model provider is not verified:** Groq adapter tests run offline only; live inference requires an external API key and network access.
- **External workload sandbox is disabled:** `DockerSandbox.run` and `AuthorizationGate.authorize` fail closed with no independently enforced isolation boundary (`src/chaosmind/sandbox/docker.py`). Static Python AST analysis is the only supported target inspection mode.
- **Three inherited investigation routes do not store data:** `POST /investigations/{id}/evidence`, `POST /investigations/{id}/findings`, and `GET /investigations/{id}/findings` enforce auth (`401`), project visibility (`404`), and write role (`403` on `POST`), then refuse with `422 capability_unavailable`. No route returns `501 not_implemented`.
- **Auth account features still missing or limited:** password reset is operator-issued only (single-use token created from the CLI and delivered out of band; it is not emailed through the mail transport), and there is still no SSO/OAuth. Email verification was added in Round 40 as an HTTP/Python API only: it uses the local outbox file by default or operator-set SMTP, with no paid mail service, no delivery guarantee, no live SMTP test, no email verification UI, and no email step on login. TOTP MFA backend was added in Round 38 and its workspace UI in Round 39 (secret stored as plain Base32 text in SQLite with no encryption, KMS, or Vault; no SMS, no hardware security keys, no self-service recovery). (Per-account failed-login lockout was added in `42c51a6`; password reset was added in Round 32.)
- **Key storage is local only:** environment variables (`EnvKeyManager`) plus a local SQLite secret store. No KMS, Vault, or HSM integration. TOTP MFA secrets are stored as plain Base32 text in SQLite `user_mfa`; they are not encrypted.
- **Rate limiting is per process:** in-memory `OrderedDict` buckets are not shared across worker processes or hosts and reset on restart.
- **No TLS inside the Python server:** `inqoris serve` speaks plain HTTP only and must sit behind a TLS-terminating reverse proxy.
- **No billing or monetisation code:** zero hits for billing, subscriptions, invoices, checkout, or payment integrations in `src/chaosmind/`.
- **56 skipped tests in the default safe run:** includes optional/environment skips, disabled Docker tests, and 18 opt-in dynamic repository-fixture tests (`CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1`).

## Who this is for and what it must not be used for

- **For:** local evaluation, research review, and controlled self-hosted static analysis/workflow testing on Python 3.10+.
- **Not for:** direct exposure to the public internet without a TLS reverse proxy, untrusted arbitrary code execution, regulated/compliance-critical workloads, or paid multi-tenant SaaS operations. No production SLA or compliance claim is made.
