## 0.1.0rc9, 2026-12-28 (published pre-release)

- Version bump to `0.1.0rc9`.
- JSON depth and element limits; doctor secret backend.
- Security review and review package docs.

## 0.1.0rc8, 2026-12-28 (published pre-release)

- Version bump to `0.1.0rc8`.
- API keys for scripts and web page, schema 33.
- Windows worker state-file write hardened.

# Changelog

## 0.1.0rc7, 2026-12-27 (published pre-release)

- Version bump to `0.1.0rc7`.
- `inqoris init` and clearer doctor first-run reporting.
- Signed-in `/status` page rendering `/api/metrics`.
- Proven SMTP transport over a local SMTP conversation.
- `inqoris housekeeping` with audit retention.
- Scheduled housekeeping with `CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS`.
- Login-attempt pruning.


`0.1.0rc6` is the latest published GitHub pre-release (superseding `0.1.0rc3`,
`0.1.0rc2`, and `0.1.0rc1`). `2027-01-02` is the target public `0.1.0` release
date.

## 0.1.0rc6, 2026-12-27 (published pre-release)

- **Version bump:** `0.1.0rc6` in `pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, and server user agent.
- **Email verification resend control**, **secret rotation (`inqoris secrets rotate`)**, **doctor (`inqoris doctor`)**, **install verification workflow**, **OpenAPI at `/api/v1/openapi.json`**, **security response headers with 1 MiB request body limit**, **backup/restore (`inqoris backup`/`restore`)**, **session-protected `/api/metrics`**.

## 0.1.0, 2027-01-02 (draft, not yet released)

Draft summary of changes since `0.1.0rc1`; `0.1.0rc4` remains the latest
published pre-release. See
[docs/RELEASE_NOTES_0.1.0.md](docs/RELEASE_NOTES_0.1.0.md) and
[docs/RC_CHECKLIST_0.1.0.md](docs/RC_CHECKLIST_0.1.0.md).

- **Desktop app:** merged `desktop-0.2` into `main`; PyInstaller portable Windows build (`INQORIS.exe`, `--no-window`), single-instance lock, WebView2 window mode, and per-user data under `%LOCALAPPDATA%\INQORIS`.
- **Portable package:** `INQORIS-0.1.0rc9-x64-portable.zip` (18M) with `SHA256SUMS.txt`; unsigned build, no installer, no auto-update.
- **Free edition:** free plan is the default for new installs (5 API keys, 5 seats, 50 operations per month); Starter remains a configuration record with no live payment.
- **Onboarding:** first-run setup state and `/api/setup` flow.
- **Honest limitations:** unsigned build, no installer, no auto-update, WebView2 required for window mode, no live payment, SQLite single-host.

- **CI & compatibility:** Installed `.[crypto]` extra in GitHub Actions, added Python 3.10 `pyproject.toml` fallback, and fixed Linux symlink handling with `O_NOFOLLOW`.
- **Security:** Sealed `user_mfa` and HMAC `extension_trusted_signers` secrets at rest using Fernet (`cryptography` required; custom fallback removed; loud missing-library and key-change errors).
- **Investigations & UI:** Made manual evidence and manual findings routes durable and live (schema stays `32`, zero `capability_unavailable` routes left) with browser-verified workspace forms.
- **Rate limiting & tests:** Switched `create_server()` to `SQLiteRateLimiter` (single-host cross-process, `max_buckets=10_000`, fail-open on `sqlite3.Error`), proven across two real OS child processes (`tests/test_phase19_5_32_rate_limit_os_processes.py`); `2,039` tests (`OK (skipped=56)`).

## 0.1.0rc4, 2026-12-27 (published pre-release)

`v0.1.0rc3` (`2138685`) is superseded by `v0.1.0rc4`. For full details, CI
evidence, and checksums, see
[docs/RELEASE_NOTES_0.1.0rc4.md](docs/RELEASE_NOTES_0.1.0rc4.md).

### Added
- Replaced the server's per-process in-memory HTTP rate limiter with `SQLiteRateLimiter` (`src/chaosmind/collab/rate_limit.py`, wired in `src/chaosmind/collab/server.py`) backed by self-bootstrapping table `http_rate_limit_buckets` (schema stays `32`, wall-clock `time.time()` fixed windows, default `120` req / `60.0s`, hard cap `max_buckets=10_000`, fails open with warning on `sqlite3.Error`). Cross-process enforcement is proven with two independent `Database` connections to one SQLite file in one process, not two separate OS processes.

### Changed
- Bumped package and server version strings to `0.1.0rc4` (`pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py`).

### Verification
- Local full suite (`f78b044`): `Ran 2035 tests in 514.908s`, `OK (skipped=56)`, exit `0`.
- GitHub Actions CI run `52098201191` on `b023ba7`: **`success`** on both `test (3.10)` and `test (3.12)`.

## 0.1.0rc3, 2026-12-27 (published pre-release; superseded by 0.1.0rc4)

### Changed
- Bumped package and server version strings to `0.1.0rc3` (`pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py`).
- Includes the Linux CI fixes (`.github/workflows/tests.yml` `.[crypto]` extra, Python 3.10 `pyproject.toml` fallback, `safety.py` symlink handling).

### Security
- Sealed `user_mfa.secret`/`pending_secret` and HMAC `extension_trusted_signers.secret` at rest with Fernet via `cryptography` (optional `crypto` extra); removed custom stdlib fallback so missing `cryptography` and changed/lost master keys fail loudly with explicit `PlatformError` messages.

### Added
- Made `GET`/`POST /api/v1/investigations/{id}/findings` and `POST /api/v1/investigations/{id}/evidence` durable and live (self-bootstrapping tables, schema stays `32`, zero `capability_unavailable` routes remaining).
- Added manual evidence and manual findings forms/lists with explicit error display to the workspace investigation view (`src/chaosmind/collab/static/app.js`), fixed the `loadInvestigations()` `405` path bug, and browser-verified all 7 checks (`scripts/investigation_ui_check.mjs`).

## 0.1.0rc2, 2026-12-27 (published pre-release)

For full details, CI evidence, and checksums, see
[docs/RELEASE_NOTES_0.1.0rc2.md](docs/RELEASE_NOTES_0.1.0rc2.md).

### Fixed
- Added `python -m pip install -e ".[crypto]"` to `.github/workflows/tests.yml` so all 11 optional-crypto tests run on Linux CI while keeping `cryptography` optional in `pyproject.toml`.
- Added minimal stdlib `_parse_pyproject_minimal()` fallback in `src/chaosmind/ingestion/project.py` for Python 3.10 when neither `tomllib` nor `tomli` is installed.
- Opened the containment-checked `real_full` path (while keeping `O_NOFOLLOW`) in `src/chaosmind/analysis/safety.py` so internal and broken symlinks inside the root return `ok` / `missing` instead of `path_rejected` on Linux.

### Changed
- Bumped package and server version strings to `0.1.0rc2` (`pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py`, `README.md`).

### Verification
- GitHub Actions CI run `52064017698` on `332996a`: **`success`** on both `test (3.10)` and `test (3.12)`.
- Published pre-release assets verified from GitHub download: `SHA256SUMS.txt` `MATCH`, `0.1.0rc2` version outputs, `/api/v1/health` `200 {"status": "ok", "schema_version": 32}`.

## 0.1.0rc1, 2026-12-28 (superseded — failed Linux CI)

For full details and evidence links, see
[docs/RELEASE_NOTES_0.1.0rc1.md](docs/RELEASE_NOTES_0.1.0rc1.md).

### Added
- Operations registry and cross-operation workflows (`code.review.report`, `code.review.static`, `workflow.code.review`, `workflow.execution`).
- Versioned HTTP API (`/api/v1/...`), legacy `/api/...` surface, generated OpenAPI 3.0.3 document, Python SDK, and web workspace UI (Executions tab, steps, Retry on failed rows, parent/child lineage).
- Async execution queueing (`async: true`), background worker service (`inqoris worker start|status|stop`), heartbeats, timeouts, and stale-run recovery.
- Execution lineage (`parent_execution_id`, depth-8 and cycle checks, `GET /api/executions/{id}/children`).
- End-to-end user journey script (`scripts/e2e_journey.py`) and recorded verification (`docs/E2E_JOURNEY_2026-12-26.md`).
- Durable per-account failed-login lockout backed by SQLite table `login_attempts` (`CHAOSMIND_LOGIN_MAX_FAILURES=5`, `CHAOSMIND_LOGIN_LOCKOUT_SECONDS=300`, `CHAOSMIND_LOGIN_MAX_LOCK_RECORDS=10000`).
- Structured JSON HTTP access logging on logger `chaosmind.access` (`CHAOSMIND_ACCESS_LOG`, strips query strings and never logs headers, cookies, tokens, passwords, or bodies).

### Changed
- Aligned package and server version strings to `0.1.0rc1` (`pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py`, `README.md`).
- Set `[build-system].requires = ["setuptools>=77"]`, PEP 639 license metadata (`Apache-2.0`), `[project.urls]`, and `[tool.setuptools.package-data]` to bundle `chaosmind/collab/static/*` in built wheels.
- Hardened `.gitignore` for `.env` (keeping `.env.example`), key/certificate files, credential/secret files, logs, `.sqlite`/`.sqlite3`, and `node_modules/`.
- Replaced the three inherited investigation `501 not_implemented` stubs with auth/scope checks (`401`/`404`/`403`) and `422 capability_unavailable`.

### Fixed
- Rebuilt `workflow_execution_keys` in atomic Python migration 32 so `created_at` and `expires_at` are `REAL NOT NULL` (schema version `32`).
- Aligned `workflow_execution._ensure_table` with migration 32 (`id TEXT PRIMARY KEY`, `status DEFAULT 'pending'`, `UNIQUE (scope_id, execution_type, key)`).
- Populated `workflow_execution_keys.id` with `str(uuid.uuid4())` on insert in `start_execution`.
- Bounded `RateLimiter._buckets` with an `OrderedDict` idle sweep, `max_buckets=10_000`, `time.monotonic`, and a single lock.
- Derived worker outcome counters directly from claimed execution rows so polling cannot observe a terminal row before its count.
- Synchronized access-log test assertions with `threading.Event` instead of racing the post-send log emit.

### Security
- Added operator-issued single-use password reset tokens (stored as SHA-256 hashes, 900 second expiry, clears login lockout and revokes existing sessions) with `inqoris auth issue-reset-token` and `inqoris auth reset-password`; no email service is used.
- Added durable per-account failed-login lockout returning `429 rate_limited` without revealing whether an account exists, with clock-skew recovery and bounded row pruning.
- Redacted local personal paths from `docs/OPERATIONS.md` and `docs/BASELINE_ASSESSMENT_2026-12-26.md`.
- Documented plain-HTTP limitation and reverse-proxy TLS configuration (Caddy and nginx examples) in `docs/OPERATIONS.md`.
- Completed read-only push-readiness audit over local commits: 0 real secrets, 0 blobs over 1 MB, 0 binaries, 0 tracked junk (`docs/PUSH_READINESS_AUDIT_2026-12-26.md`).

### Docs
- Reconciled `README.md`, `docs/GETTING_STARTED.md`, `docs/PUBLIC_API_REFERENCE.md`, and `docs/PROJECT_STATE.md` with current repository state.
- Removed dead pointers to untracked research documents from active tracked docs.
- Added `docs/BASELINE_ASSESSMENT_2026-12-26.md`, `docs/E2E_JOURNEY_2026-12-26.md`, `docs/PUSH_READINESS_AUDIT_2026-12-26.md`, `docs/PACKAGING_VERIFICATION_2026-12-26.md`, `docs/RELEASE_NOTES_0.1.0rc1.md`, and `docs/RC_CHECKLIST_0.1.0rc1.md`.

### Verification and unverified areas
- Verified: full suite on `42c51a6` (`Ran 1983 tests in 472.234s`, `OK (skipped=56)`), wheel build, wheel install, editable install (`pip install -e .`), `scripts/e2e_journey.py` (`E2E_EXIT=0`), and `scripts/ui_check.mjs` (`UI_EXIT=0`).
- **NOT VERIFIED:** Docker image, Docker Compose stack, PostgreSQL backend (raises `NotImplementedError`), S3 storage backend, and live external model providers (Groq).
