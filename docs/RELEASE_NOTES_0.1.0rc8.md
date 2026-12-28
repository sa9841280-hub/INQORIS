# Release notes for v0.1.0rc8

## What is new

- Programmatic, revocable API keys for scripts: `inqoris apikey create|list|revoke`.
- API keys are hashed at rest and support read or write scope.
- Read keys get HTTP 403 on write routes; revoked, expired, and unknown keys get HTTP 401.
- Schema 33 adds the `api_keys` table.
- Signed-in web page to create (shown once), list (prefix only), and revoke API keys with confirmation.
- Windows worker state-file write hardened with `os.replace` retry.

## Fixed

- Worker flake on Windows from file locks during state write.

## Limitations

- PostgreSQL backend is not implemented (`NotImplementedError`).
- S3 and live Groq paths are not verified.
- No KMS or Vault integration.
- Provider email delivery and public TLS validation are unproven.
- Docker and Compose are NOT VERIFIED.
- Single-host SQLite rate limiter.
- External workload sandbox is disabled.
- No multi-host restore.
