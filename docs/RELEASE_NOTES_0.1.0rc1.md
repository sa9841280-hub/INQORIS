# INQORIS 0.1.0rc1 Release Notes

Target release candidate date: `2026-12-28`
Target public release date: `2027-01-02`
Source commit documented here: `42c51a6` (branch `main`, 86 commits ahead of `origin/main`, not pushed)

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
- **HTTP API and web UI:** Versioned `/api/v1/...` and legacy `/api/...` routes with OpenAPI 3.0.3 generation (`GET /api/v1/openapi.json`), project workspaces, Executions tab, Retry on failed rows only, text escaping, and parent/child lineage display. Proven by `node scripts/ui_check.mjs` (`UI_EXIT=0`) and `tests.test_phase16_public_api` (`Ran 19 tests in 4.345s`, `OK`). See [docs/PUBLIC_API_REFERENCE.md](PUBLIC_API_REFERENCE.md) and [docs/E2E_JOURNEY_2026-12-26.md](E2E_JOURNEY_2026-12-26.md).
- **Async execution and background worker recovery:** `async: true` queueing (`202`), atomic claiming, heartbeats, timeout handling, restart recovery (`unknown` state for stale running rows), DB-derived worker outcome counts, and supervised `inqoris worker start|status|stop`. Proven by `tests.test_phase19_5_9_async_execution`, `tests.test_phase19_5_3_execution_worker`, `tests.test_phase19_5_11_worker_service`, `tests.test_phase19_5_12_migration_recovery`, and `tests.test_phase19_5_16_worker_timeout_determinism` in the baseline and full suite. See [docs/BASELINE_ASSESSMENT_2026-12-26.md](BASELINE_ASSESSMENT_2026-12-26.md).
- **Execution lineage:** `parent_execution_id` (migration 31), cycle and depth-8 checks, same-project enforcement, and `GET /api/executions/{id}/children`. Proven by `tests.test_phase19_5_15_execution_lineage` and `scripts/ui_check.mjs`. See [docs/PUBLIC_API_REFERENCE.md](PUBLIC_API_REFERENCE.md).
- **SQLite schema version 32 and key table fixes:** Atomic Python migration 32 rebuilds `workflow_execution_keys` to `REAL NOT NULL` time columns inside the same `BEGIN IMMEDIATE` transaction as `schema_migrations` (`5f72581`). `workflow_execution._ensure_table` matches migration 32 (`987144c`). `start_execution` populates `workflow_execution_keys.id` with `str(uuid.uuid4())` on every insert (`45f5070`). Proven by `tests.test_phase19_5_17_execution_key_times` and `tests.test_phase19_5_20_execution_key_id`.
- **Structured HTTP access logging:** JSON lines emitted after response send on named logger `chaosmind.access` (controlled by `CHAOSMIND_ACCESS_LOG`, default `True` in `serve()`, `False` in `create_server()`). Strips query strings and never logs headers, cookies, tokens, passwords, or request bodies. Reverse-proxy TLS guidance is in [docs/OPERATIONS.md](OPERATIONS.md). Proven by `tests.test_phase19_5_19_server_access_log` (`Ran 5 tests in 5.825s`, `OK`).
- **Bounded, thread-safe rate limiter:** `OrderedDict` token bucket in `src/chaosmind/collab/rate_limit.py` with amortized O(1) idle eviction, hard cap `max_buckets=10_000`, `time.monotonic`, and a single lock. Proven by `tests.test_phase9_1` and `tests.test_phase16_security` (`Ran 37 tests in 5.970s`, `OK`).
- **Wheel build, wheel install, and editable install:** Built with `setuptools>=77` (`setuptools 84.2.1` isolated, zero warnings): `inqoris-0.1.0rc1-py3-none-any.whl` (`618400` bytes, `207` files, SHA-256 `d0651282f36d24c1d4ef2a281a41934b87b6fa6183f1dc6e9ff4da923e8239d6`), containing `chaosmind`, `inqoris`, all 3 static UI files (`app.js`, `index.html`, `styles.css`), and `licenses/LICENSE`. Wheel install and `pip install -e .` both passed in clean temp venvs. See [docs/PACKAGING_VERIFICATION_2026-12-26.md](PACKAGING_VERIFICATION_2026-12-26.md).
- **Durable per-account login lockout:** SQLite table `login_attempts` (SHA-256 hashed account keys, created on demand so schema version stays `32`). Defaults: `CHAOSMIND_LOGIN_MAX_FAILURES=5`, `CHAOSMIND_LOGIN_LOCKOUT_SECONDS=300`, `CHAOSMIND_LOGIN_MAX_LOCK_RECORDS=10000`. Locked accounts (known or unknown) return `429 rate_limited` without revealing account existence, clear on successful login, recover from clock skew with a warning on `chaosmind.auth`, and prune expired/oldest rows (`42c51a6`). Proven by `tests.test_phase19_5_21_login_lockout` and the focused auth/API set (`Ran 90 tests in 37.794s`, `OK`).
- **Operator-issued single-use password reset:** No email service is required. `PlatformService.issue_password_reset_token` (CLI `inqoris auth issue-reset-token --user <name>`) creates a 32-byte URL-safe token, stores only its SHA-256 hash in the self-bootstrapping SQLite table `password_reset_tokens` (schema stays `32`), and expires after `900` seconds. `PlatformService.reset_password` / `POST /api/v1/auth/reset-password` / CLI `inqoris auth reset-password` accepts the token and a new password, rejects bad, used and expired tokens with the same `400` error, refuses a weak password without consuming the token, clears account login lockout, and revokes all existing sessions. Proven by `tests.test_phase19_5_22_password_reset` (Round 32).
- **Browser verification from the installed wheel (Round 35):** Clean copy exported from `git archive HEAD` (`0ad1457`), wheel built and installed in a fresh temp venv, server started on a fresh SQLite DB and free local port with `CHAOSMIND_ANALYSIS_ROOTS`. Installed headless Chrome was driven over CDP by a dependency-free Node 24 script (built-in `WebSocket` + `fetch`; no Docker/Playwright/npm dependencies). Existing `scripts/ui_check.mjs` passed (`UI_EXIT=0`), and the full browser path passed: app load/sign-in/workspace, project creation from the UI, all four operation names listed, `code.review.report` started from the UI and finished `succeeded`, rendered report visible in the execution detail panel with finding `- File: app.py:4`, and empty required field error message shown while the page stayed functional. Three UI defects were found and fixed in `0ad1457`: the Start a run form always sent an empty request (added `Request (JSON)` field with validation), created executions were never run from the UI (now calls `/run` after create), and execution results/reports were not exposed or shown (`GET /api/executions/{id}` now returns `output` and safe `report_text`; detail panel renders `#execution-detail-report` as text). New tests: `tests.test_phase19_5_24_execution_report_ui`. See [docs/CLEAN_COPY_VERIFICATION_2026-12-27.md](CLEAN_COPY_VERIFICATION_2026-12-27.md#browser-verification).
- **Full automated test suite on `42c51a6`:** `Ran 1989 tests in 484.874s`, `OK (skipped=56)` with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, `PYTHONPATH=src`, and `C:\Program Files\Git\usr\bin` on `PATH` (exit code `0`).

## How to install

### Option 1: Wheel install (verified in Round 26 and Round 27)

See [docs/PACKAGING_VERIFICATION_2026-12-26.md](PACKAGING_VERIFICATION_2026-12-26.md).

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

- **Docker image and Compose are not verified:** `Dockerfile` and `docker-compose.yml` were not built or run.
- **PostgreSQL backend is not implemented:** `src/chaosmind/collab/db_config.py` raises `NotImplementedError` for PostgreSQL. Only SQLite is supported.
- **S3 storage backend is not verified:** requires optional `boto3` (not in runtime dependencies), credentials, and an external bucket. Only local filesystem storage works out of the box.
- **Live external model provider is not verified:** Groq adapter tests run offline only; live inference requires an external API key and network access.
- **External workload sandbox is disabled:** `DockerSandbox.run` and `AuthorizationGate.authorize` fail closed with no independently enforced isolation boundary (`src/chaosmind/sandbox/docker.py`). Static Python AST analysis is the only supported target inspection mode.
- **Three inherited investigation routes do not store data:** `POST /investigations/{id}/evidence`, `POST /investigations/{id}/findings`, and `GET /investigations/{id}/findings` enforce auth (`401`), project visibility (`404`), and write role (`403` on `POST`), then refuse with `422 capability_unavailable`. No route returns `501 not_implemented`.
- **Auth account features are missing:** password reset is operator-issued only (single-use token created from the CLI and delivered out of band, no email delivery); there is no email verification, no MFA, and no SSO/OAuth. (Per-account failed-login lockout was added in `42c51a6`; password reset was added in Round 32.)
- **Key storage is local only:** environment variables (`EnvKeyManager`) plus a local SQLite secret store. No KMS, Vault, or HSM integration.
- **Rate limiting is per process:** in-memory `OrderedDict` buckets are not shared across worker processes or hosts and reset on restart.
- **No TLS inside the Python server:** `inqoris serve` speaks plain HTTP only and must sit behind a TLS-terminating reverse proxy.
- **No billing or monetisation code:** zero hits for billing, subscriptions, invoices, checkout, or payment integrations in `src/chaosmind/`.
- **56 skipped tests in the default safe run:** includes optional/environment skips, disabled Docker tests, and 18 opt-in dynamic repository-fixture tests (`CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1`).

## Who this is for and what it must not be used for

- **For:** local evaluation, research review, and controlled self-hosted static analysis/workflow testing on Python 3.10+.
- **Not for:** direct exposure to the public internet without a TLS reverse proxy, untrusted arbitrary code execution, regulated/compliance-critical workloads, or paid multi-tenant SaaS operations. No production SLA or compliance claim is made.
