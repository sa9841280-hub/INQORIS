# Release notes for v0.1.0rc9

## What is new

- JSON request bodies are limited to 1 MiB, depth 64, and 100000 items. Deeper or larger bodies are refused with HTTP 400 and code `json_too_deep` or `json_too_many_elements`.
- `inqoris doctor` reports the secret backend and warns when `cryptography` is absent.
- OPERATIONS.md now documents the single-host rate limiter and a reverse-proxy HTTPS guide.
- Security review and review package documents added.

## Changed

- `tests/test_phase19_5_37_doctor.py` expected doctor output changed from 7 lines to 8 lines because a new labelled line was added.

## Limitations

- PostgreSQL backend is not implemented (`NotImplementedError`).
- S3 and live Groq paths are not verified.
- No KMS or Vault integration.
- Provider email delivery and public TLS validation are unproven.
- Docker and Compose are NOT VERIFIED.
- Single-host SQLite rate limiter.
- External workload sandbox is disabled.
- No multi-host restore.
