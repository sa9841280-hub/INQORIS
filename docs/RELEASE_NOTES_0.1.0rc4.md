# INQORIS 0.1.0rc4 Release Notes

> **Supersedes `v0.1.0rc3`:** `v0.1.0rc3` (`2138685`) is superseded by `v0.1.0rc4`, which replaces the server's per-process in-memory HTTP rate limiter with a durable SQLite-backed rate limiter shared across workers using the same database file.

- **Version:** `0.1.0rc4`
- **Source commit:** `f78b044` (`Bump version to 0.1.0rc4`, on top of Round 64 `3f1cb1a` / `f1ba5ef` and Round 65 `aab60de`)
- **SQLite schema version:** `32`
- **Licence:** Apache License, Version 2.0 (`LICENSE`)
- **Requires:** Python `>=3.10` (core runtime uses standard library only; sealing readable secrets requires optional extra `crypto = ["cryptography>=42.0"]`)

## What is new since `0.1.0rc3`

1. **SQLite-backed HTTP rate limiter (Round 64, `3f1cb1a` / `f1ba5ef`):**
   - `create_server()` in `src/chaosmind/collab/server.py` now wires `SQLiteRateLimiter` (`src/chaosmind/collab/rate_limit.py`) instead of the per-process in-memory `RateLimiter`.
   - Stores fixed-window buckets in a self-bootstrapping `http_rate_limit_buckets` table (no migration; schema stays `32`) using wall-clock `time.time()` bounds (default `120` requests per `60.0` seconds).
   - Each `allow(key)` runs inside `BEGIN IMMEDIATE` (`db.immediate_transaction()`) with atomic `INSERT ... ON CONFLICT(bucket_key) DO UPDATE ... RETURNING count`.
   - Expired rows (`expires_at <= now`) are deleted on write without touching live buckets.
   - Hard cap of `max_buckets=10_000` live rows: when full, brand-new keys are rejected (HTTP `429`) instead of evicting live buckets or growing without bound.
   - On `sqlite3.Error`, logs a warning on `chaosmind.rate_limit` (exception class name only, no bucket key) and fails open (allows the request), matching `login_attempts` in `auth.py`.
   - Scope limit: shared across worker processes on a single host pointing at the same SQLite database file; no Redis or multi-host backend yet. The in-memory `RateLimiter` remains in `rate_limit.py` for direct callers and tests.
   - Honest proof note: the cross-process test (`tests/test_phase19_5_31_durable_rate_limit.py::test_01_limit_enforced_across_two_independent_connections`) proves enforcement across two independent `Database` connections to one SQLite file inside one process, not two separate operating-system processes.
2. **Version bump (Round 66, `f78b044`):**
   - Updated version literals to `0.1.0rc4` in `pyproject.toml`, `src/chaosmind/__init__.py`, `src/chaosmind/collab/server.py` (`server_version = "INQORISPlatform/0.1.0rc4"`), and `src/inqoris/sdk/__init__.py`.

## Verification

- **GitHub Actions CI (prior push on Round 64 code+docs, run `52095369065` on `f1ba5ef`, `ubuntu-latest`):**
  - `test (3.10)`: `completed` / **`success`** (`2026-12-27T10:32:04Z`–`10:39:05Z`)
  - `test (3.12)`: `completed` / **`success`** (`2026-12-27T10:32:02Z`–`10:38:04Z`)
- **GitHub Actions CI (docs HEAD prior to bump, run `52096249188` on `aab60de`, `ubuntu-latest`):**
  - `test (3.10)`: `completed` / **`success`** (`2026-12-27T10:39:54Z`–`10:46:44Z`)
  - `test (3.12)`: `completed` / **`success`** (`2026-12-27T10:39:55Z`–`10:46:33Z`)
- **Local full suite (Round 66 on `f78b044`, Windows Python 3.12.10, `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`):** `Ran 2035 tests in 514.908s`, `OK (skipped=56)`, exit `0`.
- **Clean-copy wheel smoke test (Round 66):** `inqoris-0.1.0rc4-py3-none-any.whl` (`642954` B, `208` files) installed with `--no-deps` printed `0.1.0rc4 0.1.0rc4` for `chaosmind.__version__, inqoris.sdk.__version__` and `0.1.0rc4` for `inqoris --version`; `/api/v1/health` returned `200 {"status": "ok", "schema_version": 32}` with `Server: INQORISPlatform/0.1.0rc4 Python/3.12.10`.

## Release assets and SHA-256 checksums

| Asset | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| `inqoris-0.1.0rc4-py3-none-any.whl` | `642954` | `b9c201a74b4590e1f16850a92a1a8ebbbdd8da9fdb69ccf4c00ee99b0f8d2347` |
| `inqoris-0.1.0rc4.tar.gz` | `837300` | `baa46f31519f465a66301f4247f756ebb16b6c4b26db52594439b625c2188a01` |
| `SHA256SUMS.txt` | — | Uploaded alongside the wheel and sdist |

## Install

```bash
python -m venv .venv
# activate .venv, then:
pip install "inqoris-0.1.0rc4-py3-none-any.whl[crypto]"
inqoris --version
inqoris serve --host 127.0.0.1 --port 8000
```

## Known limitations

SQLite-only database and secret store (no KMS/Vault; env-var `INQORIS_SECRET_MASTER_KEY` recommended over the local `.secret_master.key` fallback), no key re-encryption CLI yet, local outbox default for email verification (opt-in SMTP not live-tested), plain-HTTP main server (use a TLS reverse proxy), single-host SQLite HTTP rate limiter (no Redis/multi-host backend; fails open with warning on `sqlite3.Error`; cross-process test uses two connections to one DB file rather than two OS processes), disabled external workload sandbox, and unverified Docker, PostgreSQL, S3, and live Groq backends.
