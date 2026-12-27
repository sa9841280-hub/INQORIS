# INQORIS 0.1.0 Release Notes (Draft)

> **Draft — not yet published:** These release notes are a draft for the planned `0.1.0` release (target `2027-01-02`). Version `0.1.0` has not been bumped, tagged, or released yet. The latest published pre-release is `v0.1.0rc4` (`https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc4`).

INQORIS is a local-first collaborative problem-solving infrastructure and programmable research system for discovering, experimenting with, and validating engineering solutions. It pairs a domain-independent operation and workflow engine with a versioned HTTP API, Python SDK, CLI (`inqoris`), and web workspace for structured investigations.

- **Schema version:** `32` (SQLite)
- **Licence:** Apache License, Version 2.0 (`LICENSE`)
- **Requires:** Python `>=3.10` (core runtime uses standard library only; sealing readable secrets requires optional extra `crypto = ["cryptography>=42.0"]`)

## What a new user can do in the first ten minutes

1. Install the wheel with the `crypto` extra, confirm `inqoris --version`, and start the local HTTP server (`inqoris serve --host 127.0.0.1 --port 8000`).
2. Confirm `/api/v1/health` reports `{"status": "ok", "schema_version": 33}`, then open `http://127.0.0.1:8000/` in a browser.
3. Register an account, create a project, and optionally enroll TOTP two-factor authentication with single-use recovery codes under the **Security** tab.
4. Start a `code.review.report` execution from the **Executions** tab (or via `/api/executions`), inspect its steps and rendered report, and retry failed runs if needed.
5. Open an investigation to review synthesized findings alongside durable manual evidence and manual findings added from the web UI or `/api/v1/investigations/{id}/*`.

## Install

```bash
python -m venv .venv
# activate .venv, then (once v0.1.0 is published):
pip install "inqoris-0.1.0-py3-none-any.whl[crypto]"
inqoris --version
inqoris serve --host 127.0.0.1 --port 8000
```

Set `INQORIS_SECRET_MASTER_KEY` in the environment before enrolling TOTP MFA or HMAC trusted signers so sealed secrets do not rely on the local `.secret_master.key` fallback file. Expose `inqoris serve` only behind a TLS-terminating reverse proxy.

## Everything new since `0.1.0rc1`

### Linux CI and Python 3.10 compatibility (`0.1.0rc2`)
- Installed optional `.[crypto]` extra in `.github/workflows/tests.yml` while keeping `cryptography` optional in `pyproject.toml`.
- Added stdlib `_parse_pyproject_minimal()` fallback in `src/chaosmind/ingestion/project.py` for Python 3.10 when neither `tomllib` nor `tomli` is installed.
- Fixed Linux symlink handling in `src/chaosmind/analysis/safety.py` by checking/opening the containment-checked `real_full` path with `O_NOFOLLOW`.

### Security and sealed secrets (`0.1.0rc3`)
- Sealed `user_mfa.secret`/`pending_secret` and HMAC `extension_trusted_signers.secret` at rest with Fernet (`enc:v1:<key_id>:<token>`) via `EnvKeyManager` (`INQORIS_SECRET_KEY_V*` / `INQORIS_SECRET_MASTER_KEY`, or `0600` `.secret_master.key` fallback; Ed25519 public keys stay unencrypted).
- Removed the custom stdlib Encrypt-then-MAC fallback: missing `cryptography` raises `PlatformError` (`500`, `secret_crypto_missing`) without storing anything.
- Changed or lost master keys fail loudly per request with `PlatformError` (`500`, `secret_unseal_error`), including in `_trusted_keys_map()`.
- Legacy plaintext rows are upgraded idempotently by `seal_existing_plaintext_secrets()` inside `Database.migrate()` (schema stays `32`).

### Durable investigations and web UI (`0.1.0rc3`)
- Made `GET`/`POST /api/v1/investigations/{id}/findings` and `POST /api/v1/investigations/{id}/evidence` durable and live with self-bootstrapping tables (`investigation_manual_evidence`, `investigation_manual_findings`; schema stays `32`).
- Enforced auth (`401`), outsider hiding (`404`), contributor role (`403`), input validation (`400`), audit events, and `source` tagging (`investigation_record` vs `manual`); zero `capability_unavailable` routes remain.
- Added manual evidence and manual findings forms and lists (with explicit `401`/`403`/`422` error display) in `src/chaosmind/collab/static/app.js`, fixed the `loadInvestigations()` `405` path bug (`GET /api/investigations?project={id}`), and verified 7/7 checks in headless Chrome (`scripts/investigation_ui_check.mjs`).
- Added web UI email verification (Round 73, `43d24b9`): after sign-up, the UI shows a visible notice and a token verification form (`#verify-email-form`) without opening a session early; confirming verifies the email via `POST /api/auth/email/verification/confirm`, signs the user in, and opens the `Organizations` tab. A `Verify your email with a code` link on Sign in reaches the form later.

### Durable cross-process HTTP rate limiting (`0.1.0rc4` & Round 68)
- Replaced the server's per-process in-memory `RateLimiter` wiring in `src/chaosmind/collab/server.py` with `SQLiteRateLimiter` (`src/chaosmind/collab/rate_limit.py`) backed by self-bootstrapping table `http_rate_limit_buckets` (schema stays `32`).
- Uses wall-clock `time.time()` fixed windows (default `120` req / `60.0s`), `BEGIN IMMEDIATE` + atomic `INSERT ... ON CONFLICT(bucket_key) DO UPDATE ... RETURNING count`, expired-row cleanup that never deletes live rows, a hard `max_buckets=10_000` cap (denying new keys with HTTP `429`), and fail-open with a warning (class name only) on `sqlite3.Error` matching `login_attempts`.
- Kept the in-memory `RateLimiter` for direct callers and tests.
- Added both connection-level (`tests/test_phase19_5_31_durable_rate_limit.py`) and real two-OS-process (`tests/test_phase19_5_32_rate_limit_os_processes.py`) proofs; verified on Windows and Linux CI (Python 3.10 and 3.12).

### Verification and documentation
- Updated current test counts to `2,039` tests (`OK (skipped=56)`, `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`) across `README.md`, `docs/PROJECT_STATE.md`, `docs/RC_CHECKLIST_0.1.0.md`, and `CHANGELOG.md`.
- Latest Linux CI run prior to `0.1.0` bump: `52107319767` (`01f0efc`) passed on both `test (3.10)` and `test (3.12)`.

## Known limitations

- **SQLite only:** There is no PostgreSQL runtime backend; `db_config.py` raises `NotImplementedError`.
- **No KMS or Vault:** Secrets use `EnvKeyManager` with environment variables (`INQORIS_SECRET_MASTER_KEY` / `INQORIS_SECRET_KEY_V*`) or a local `0600` `.secret_master.key` fallback file beside the database. File and directory permissions (`0600`/`0700`) are best-effort and skipped silently where unsupported.
- **No key rotation CLI:** There is no automated re-encryption command for rotating or recovering a lost master key; a changed or lost key causes `secret_unseal_error` (`500`) per request.
- **SMTP not live tested:** Email verification defaults to a local `mail_outbox.jsonl` file. Opt-in SMTP exists (`CHAOSMIND_MAIL_TRANSPORT=smtp`) but has no live-server test, no paid mail service, and no delivery guarantee. (The web UI now includes a post-sign-up verification notice, token form, and sign-in link.)
- **Plain-HTTP main server:** `inqoris serve` does not terminate TLS itself; run it behind a TLS-terminating reverse proxy.
- **Single-host rate limiter:** `SQLiteRateLimiter` shares limits across worker processes on one host using the same SQLite database file; it fails open with a warning on `sqlite3.Error`.
- **No Redis or multi-host backend:** There is no distributed rate-limit store for multi-host deployments.
- **External workload sandbox disabled:** `SoftwareDebuggingDomain` performs static AST/source inspection only; external workload execution and production trust authorization remain disabled.
- **Unverified external backends:** Docker images/Compose, PostgreSQL, S3 storage, and live Groq model inference are not verified.
- **MFA and browser scope:** TOTP MFA has no SMS, hardware keys, or self-service recovery. Browser checks used desktop headless Chrome only (Firefox, Safari, Edge, and mobile viewports untested).
- **Test skips and commercial features:** `56` tests are skipped by default (including optional environment tests and `18` opt-in dynamic repository-fixture tests). There is no billing or monetisation code.
