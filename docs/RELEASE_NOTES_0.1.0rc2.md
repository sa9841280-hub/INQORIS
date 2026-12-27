# INQORIS 0.1.0rc2 Release Notes

> **Supersedes `v0.1.0rc1`:** `v0.1.0rc1` (`3f8af34`) is superseded because it failed Linux CI (run `52058977172`). `0.1.0rc2` (`332996a`) passes GitHub Actions CI on Linux for both Python 3.10 and Python 3.12 (run `52064017698`).

- **Version:** `0.1.0rc2`
- **Source commit:** `332996a` (tag `v0.1.0rc2` points to `3e5316a` including artifact record [docs/RC_ARTIFACTS_0.1.0rc2.md](RC_ARTIFACTS_0.1.0rc2.md))
- **SQLite schema version:** `32`
- **Licence:** Apache License, Version 2.0 (`LICENSE`)
- **Requires:** Python `>=3.10` (core runtime uses standard library only; optional extra `crypto = ["cryptography>=42.0"]`)

## What changed since `0.1.0rc1`

1. **CI workflow install step (`.github/workflows/tests.yml`):** added `python -m pip install -e ".[crypto]"` so all 11 cryptography-backed secret-store tests run on Linux CI while keeping `cryptography` optional in `pyproject.toml` (`dependencies = []`).
2. **Python 3.10 `pyproject.toml` fallback (`src/chaosmind/ingestion/project.py`):** added a minimal stdlib `_parse_pyproject_minimal()` fallback when neither `tomllib` (Python 3.11+) nor `tomli` is installed, fixing `test_srclayout_metadata` on Python 3.10.
3. **Symlink path safety fix (`src/chaosmind/analysis/safety.py`):** after verifying `realpath` containment against the repository root, `load_source()` now calls `os.lstat(real_full)` / `os.open(real_full, ...)` instead of passing the un-resolved symlink path to `O_NOFOLLOW`, fixing `test_internal_symlink_is_accepted` and `test_broken_symlink_is_reported_as_missing` on Linux while keeping `O_NOFOLLOW` protection against escapes, loops, and swaps.
4. **Version bump (`332996a`):** updated `0.1.0rc1` → `0.1.0rc2` in `pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, and `src/chaosmind/collab/server.py`.

## Verification

- **GitHub Actions CI (run `52064017698` on `332996a`, `ubuntu-latest`):**
  - `test (3.10)`: `completed` / **`success`**
  - `test (3.12)`: `completed` / **`success`**
- **Local full suite (Round 48 on `f66e450`, Windows Python 3.12.10, `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`):** `Ran 2021 tests in 502.345s`, `OK (skipped=56)`, exit `0`.
- **Public download & install proof (Round 53):** downloaded all 3 assets from `https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc2` into a clean temp folder; both SHA-256 values returned `MATCH` against `SHA256SUMS.txt`; installed wheel via `pip install --no-deps` printed `0.1.0rc2` for both `chaosmind.__version__` and `inqoris --version`, and `/api/v1/health` returned `200 {"status": "ok", "schema_version": 32}`.

## Release assets and SHA-256 checksums

| Asset | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| `inqoris-0.1.0rc2-py3-none-any.whl` | `636045` | `eb1b12945a9b12866c9776ccf57768eb5e7b1345f9b12e3b5fe13087256892b8` |
| `inqoris-0.1.0rc2.tar.gz` | `823695` | `a7f6899cf5232e2e6df97b47eaee519b83dafaa63717d7942e67d535289b4902` |
| `SHA256SUMS.txt` | `190` | `fb5286cf26a1accd388045eb040c0db38f8aa97dd51848d4eb13d75810754bd0` |

## Install

```bash
python -m venv .venv
# activate .venv, then:
pip install inqoris-0.1.0rc2-py3-none-any.whl
inqoris --version
inqoris serve --host 127.0.0.1 --port 8000
```

## Known limitations

All product limitations documented in [docs/RELEASE_NOTES_0.1.0rc1.md](RELEASE_NOTES_0.1.0rc1.md) and [docs/OPERATIONS.md](OPERATIONS.md) still apply: SQLite-only database and secret store (no KMS/Vault; env-var `INQORIS_SECRET_MASTER_KEY`), plaintext TOTP MFA and extension HMAC secrets in SQLite, local outbox default for email verification (opt-in SMTP not live-tested), plain-HTTP main server (use a TLS reverse proxy), per-process in-memory rate limiting, disabled external workload sandbox, and unverified Docker, PostgreSQL, S3, and live Groq backends.
