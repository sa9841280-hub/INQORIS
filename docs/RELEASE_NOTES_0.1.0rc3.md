# INQORIS 0.1.0rc3 Release Notes

> **Supersedes `v0.1.0rc2`:** `v0.1.0rc2` (`3e5316a`) is superseded by `v0.1.0rc3`, which seals MFA and trusted signer secrets at rest using real `cryptography` only, makes all four investigation evidence and findings routes live and durable, and adds the investigation UI forms with headless Chrome proof.

- **Version:** `0.1.0rc3`
- **Source commit:** `df936c5` (`Bump version to 0.1.0rc3`)
- **SQLite schema version:** `32`
- **Licence:** Apache License, Version 2.0 (`LICENSE`)
- **Requires:** Python `>=3.10` (core runtime uses standard library only; sealing readable secrets requires optional extra `crypto = ["cryptography>=42.0"]`)

## What is new since `0.1.0rc2`

1. **Sealed MFA and trusted signer secrets at rest (Rounds 54–55, `e244436`, `a65276d`):**
   - `user_mfa.secret`/`pending_secret` and HMAC `extension_trusted_signers.secret` are encrypted at rest using Fernet (`enc:v1:<key_id>:<token>`) via `EnvKeyManager` (`INQORIS_SECRET_KEY_V*` or `INQORIS_SECRET_MASTER_KEY`), with a `0600` per-DB `.secret_master.key` fallback when no env key is set. Ed25519 public keys stay unencrypted.
   - Custom stdlib cipher fallback was removed: missing `cryptography` raises `PlatformError` (`500`, `secret_crypto_missing`) naming `cryptography` and `inqoris[crypto]` without storing anything.
   - Changed or lost master keys fail loudly per request with `PlatformError` (`500`, `secret_unseal_error`), including re-raising from `_trusted_keys_map()`.
   - Legacy plaintext rows are upgraded automatically by `seal_existing_plaintext_secrets()` inside `Database.migrate()` (schema stays `32`).
2. **Durable investigation evidence and manual findings routes (Rounds 56 & 58, `6856cf3`, `e704940`):**
   - `GET /api/v1/investigations/{id}/findings` merges run-synthesized entries (`source: "investigation_record"`) with durable manual findings (`source: "manual"`).
   - `POST /api/v1/investigations/{id}/evidence` and `POST /api/v1/investigations/{id}/findings` write real rows to self-bootstrapping tables (`investigation_manual_evidence`, `investigation_manual_findings`; schema stays `32`), enforce auth (`401`), outsider hiding (`404`), contributor role (`403`), validate input (`400`), write audit events, and return `201`.
   - Zero `capability_unavailable` routes remain.
3. **Investigation evidence and findings UI forms + `405` fix (Round 60, `6d71bb5`):**
   - Added manual evidence and manual findings forms and lists (with `source` tags and explicit `401`/`403`/`422` error display) to `showInvestigation()` in `src/chaosmind/collab/static/app.js`.
   - Fixed a pre-existing `405 method not allowed` bug where `loadInvestigations()` called `GET /api/projects/{id}/investigations` instead of `GET /api/investigations?project={id}`.
   - Proven in headless Chrome over CDP from a clean-copy installed wheel (`scripts/investigation_ui_check.mjs`: 7/7 `PASS`, zero JS console errors, `BROWSER_EXIT=0`).

## Verification

- **GitHub Actions CI (run `52069637699` on `df936c5`, `ubuntu-latest`):**
  - `test (3.10)`: `completed` / **`success`** (`06:35:08Z`–`06:42:07Z`)
  - `test (3.12)`: `completed` / **`success`** (`06:35:08Z`–`06:41:39Z`)
- **Local full suite (Round 59 on `e704940`, Windows Python 3.12.10, `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`):** `Ran 2030 tests in 515.264s`, `OK (skipped=56)`, exit `0`.
- **Clean-copy wheel smoke test (Round 62):** `inqoris-0.1.0rc3-py3-none-any.whl` (`641418` B, `208` files) installed with `--no-deps` printed `0.1.0rc3` for both `chaosmind.__version__` and `inqoris --version`; `/api/v1/health` returned `200 {"status": "ok", "schema_version": 32}`.

## Release assets and SHA-256 checksums

| Asset | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| `inqoris-0.1.0rc3-py3-none-any.whl` | `641418` | `241fec8ffeae3fabd553bd3e2c64e456433367766bf54344687ebec1917cf431` |
| `inqoris-0.1.0rc3.tar.gz` | `834425` | `9cf8442b42d4a115701abd59557967cbb709df1a5d84df4cac7853a520710dbe` |
| `SHA256SUMS.txt` | — | Uploaded alongside the wheel and sdist |

## Install

```bash
python -m venv .venv
# activate .venv, then:
pip install "inqoris-0.1.0rc3-py3-none-any.whl[crypto]"
inqoris --version
inqoris serve --host 127.0.0.1 --port 8000
```

## Known limitations

SQLite-only database and secret store (no KMS/Vault; env-var `INQORIS_SECRET_MASTER_KEY` recommended over the local `.secret_master.key` fallback), no key re-encryption CLI yet, local outbox default for email verification (opt-in SMTP not live-tested), plain-HTTP main server (use a TLS reverse proxy), per-process in-memory rate limiting, disabled external workload sandbox, and unverified Docker, PostgreSQL, S3, and live Groq backends.
