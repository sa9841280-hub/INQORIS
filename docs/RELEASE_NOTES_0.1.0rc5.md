# INQORIS 0.1.0rc5 Release Notes

> **Supersedes `v0.1.0rc4`:** `v0.1.0rc4` (published pre-release, peeled commit `b023ba7`) is superseded by `v0.1.0rc5`.

- **Version:** `0.1.0rc5`
- **Source commit:** `c555903` (`Bump version to 0.1.0rc5`)
- **SQLite schema version:** `32`
- **Licence:** Apache License, Version 2.0 (`LICENSE`)
- **Requires:** Python `>=3.10` (core runtime uses standard library only; sealing readable secrets requires optional extra `crypto = ["cryptography>=42.0"]`)

## What is new since `0.1.0rc4`

1. **Web email verification UI (Round 73, `43d24b9`, guard `455a94a`):**
   - After sign-up, the auth panel stays open and shows a visible notice plus `#verify-email-form`, where the user pastes the verification token.
   - Confirming calls `POST /api/auth/email/verification/confirm`, verifies the email, signs in the pending session, and opens the `Organizations` tab.
   - The sign-in card has a `Verify your email with a code` link (`#open-verify-email-link`) that opens the same form later.
   - No session is created on sign-up before verification.
   - The markup and route wiring are guarded by `tests/test_phase19_5_34_web_verify_email_ui.py`.
2. **Secret and artifact guard workflow (Round 76, `5fd4b8e`):**
   - `.github/workflows/guards.yml` runs on every push to `main` and every pull request.
   - It scans tracked files for secret patterns and prints only file and line, never the matched value.
   - It builds the wheel and fails on forbidden file suffixes or paths.
   - First run `52109259226` completed with conclusion `success`.
3. **Documentation truth sweep (Round 75, `34ab262`):**
   - Checked version strings, test counts, schema version, API version header, CLI commands, environment variables, rate-limit defaults, and document links.
   - Fixed stale counts, CI run ids, and limitation wording.
4. **Untracked file inventory (Round 77, `6de39cd`):**
   - `docs/UNTRACKED_INVENTORY.md` records 428 local files that remain untracked.
   - None of those files is tracked, pushed, moved, opened, or deleted by release automation.
5. **Version bump (Round 78, `c555903`):**
   - Updated version literals to `0.1.0rc5` in `pyproject.toml`, `src/chaosmind/__init__.py`, `src/chaosmind/collab/server.py`, and `src/inqoris/sdk/__init__.py`.

## Verification

- **GitHub Actions CI on `c555903`:**
  - `tests` run `52111370669`: `completed` / `success`
  - `guards` run `52111370530`: `completed` / `success`
- **Local full suite (Round 78 on `c555903`, Windows Python 3.12.10, `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`):** `Ran 2039 tests in 598.938s`, `OK (skipped=56)`, exit `0`.
- **Clean-export wheel smoke test (Round 78):** `inqoris-0.1.0rc5-py3-none-any.whl` installed with `--no-deps` printed `0.1.0rc5 0.1.0rc5` for `chaosmind.__version__, inqoris.sdk.__version__` and `0.1.0rc5` for `inqoris --version`; `/api/v1/health` returned `200 {"status": "ok", "schema_version": 32}` with `Server: INQORISPlatform/0.1.0rc5 Python/3.12.10`.
- **Browser proof (Round 73):** headless Chrome only, desktop viewport. Sign-up showed the verification notice without a premature session; the token from the local outbox was verified in the browser form; the user landed signed in on `Organizations` with `email_verified=true`; an organisation and project were created; `workflow.execution` reached `succeeded`; logout and re-login persisted the organisation. `0` JavaScript console errors, `0` HTTP `500` across `52` requests, `0` server stderr errors. Screenshot saved at `%TEMP%\inqoris_r73\operations.png`.

## Release assets and SHA-256 checksums

| Asset | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| `inqoris-0.1.0rc5-py3-none-any.whl` | `643818` | `24231f80821b4690c5f91d1820d1ab78a3d4ee9bda94289bb1110184a3c11f4b` |
| `inqoris-0.1.0rc5.tar.gz` | `840220` | `bac371733e21e0643759ff978b1a590e8b8df76179fc69918503e0e2906a474d` |
| `SHA256SUMS.txt` | — | Uploaded alongside the wheel and sdist |

## Install

```bash
python -m venv .venv
# activate .venv, then:
pip install "inqoris-0.1.0rc5-py3-none-any.whl[crypto]"
inqoris --version
inqoris serve --host 127.0.0.1 --port 8000
```

## Known limitations

SQLite-only database and secret store (no KMS/Vault; env-var `INQORIS_SECRET_MASTER_KEY` recommended over the local `.secret_master.key` fallback), no key re-encryption CLI yet, local outbox default for email verification (opt-in SMTP not live-tested), plain-HTTP main server (use a TLS reverse proxy), single-host SQLite HTTP rate limiter (no Redis/multi-host backend; fails open with warning on `sqlite3.Error`; cross-process test uses two connections to one DB file rather than two OS processes), disabled external workload sandbox, and unverified Docker, PostgreSQL, S3, and live Groq backends.
