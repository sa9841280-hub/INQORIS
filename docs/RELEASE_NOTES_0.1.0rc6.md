# INQORIS 0.1.0rc6 Release Notes

> **Supersedes `v0.1.0rc5`:** `v0.1.0rc5` is superseded by `v0.1.0rc6`.

- **Version:** `0.1.0rc6`
- **Source commit:** `45194ae` (`Document 0.1.0rc6 release`)
- **SQLite schema version:** `32`
- **Licence:** Apache License, Version 2.0 (`LICENSE`)
- **Requires:** Python `>=3.10` (core runtime uses standard library only; sealing readable secrets requires optional extra `crypto = ["cryptography>=42.0"]`)

## What is new since `0.1.0rc5`

1. **Email verification resend control (Round 80, `36324f8`):** resend control added to the email verification page.
2. **Secret rotation command (Round 81, `72303c0`):** `inqoris secrets rotate` added, with `tests/test_phase19_5_36_secret_rotation.py`.
3. **Doctor command (Round 82, `fa80552`):** `inqoris doctor` added, with `tests/test_phase19_5_37_doctor.py`.
4. **Automatic install check in CI (Rounds 82-83, `4ab157d`, `debc8a3`):** install verification workflow added.
5. **OpenAPI description (Round 83, `2c7de86`):** OpenAPI description at `/api/v1/openapi.json`.
6. **Security response headers and 1 MiB request body limit (Round 84, `421af38`, `aa3399f`):** security response headers plus 1 MiB request body limit.
7. **Backup and restore (Round 85, `ea48a7b`, `6d6dac9`):** `inqoris backup` and `inqoris restore`, with `tests/test_phase19_5_40_backup_restore.py` (5 tests).
8. **Session-protected metrics (Round 86, `4bf9ee2`, `da2534f`):** session-protected `/api/metrics`, with `tests/test_phase19_5_41_metrics.py` (4 tests).

`tests/test_phase9_1.py` had `/api/metrics` in its unauthenticated public-route loop and that entry was updated because the route now requires a session, with no assertion weakened.

## Known limitations

SQLite-only database and secret store (no KMS/Vault; env-var `INQORIS_SECRET_MASTER_KEY` recommended over the local `.secret_master.key` fallback), no key re-encryption CLI yet, local outbox default for email verification (opt-in SMTP not live-tested), plain-HTTP main server (use a TLS reverse proxy), single-host SQLite HTTP rate limiter (no Redis/multi-host backend; fails open with warning on `sqlite3.Error`; cross-process test uses two connections to one DB file rather than two OS processes), disabled external workload sandbox, and unverified Docker, PostgreSQL, S3, and live Groq backends.
