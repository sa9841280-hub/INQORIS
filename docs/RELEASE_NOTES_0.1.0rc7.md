# Release notes for v0.1.0rc7

- `inqoris init` and a clearer doctor first-run report (`b94c6ae`, `8de0129`):
  `inqoris init` creates the database and prints the schema version; `inqoris doctor`
  reports `ready` on a fresh database instead of a missing-database error.
- Signed-in `/status` page (`13b0e1e`, `3c6b846`): `/api/metrics` data rendered
  for a signed-in user, including package and schema versions, uptime, counters,
  rate limiter, sandbox and email transport.
- SMTP transport proven over a real local SMTP conversation (`bbb304b`, `2d37c3b`):
  a local SMTP harness conversation with Date and Message-ID headers.
- `inqoris housekeeping` with audit retention (`5f35bc3`, `8dcaedc`): expired
  tokens, sessions, rate-limit buckets, idempotency keys and optional audit rows
  older than `--keep-audit-days`.
- Scheduled housekeeping (`f72b492`, `be96e59`): `CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS`,
  one background task, `housekeeping` object in `/api/metrics` with `enabled`,
  `last_run_at`, `last_deleted_total` and `last_error`.
- Login-attempt pruning (`f72b492`): `login_attempts` rows are now pruned by
  housekeeping using their real expiry rule.

## Limitations

- PostgreSQL is not implemented.
- S3 is unverified.
- Live Groq is unverified.
- No KMS or Vault integration.
- Real provider email delivery, public-host TLS certificate validation and
  bounces are unproven.
- Docker and Compose are NOT VERIFIED.
- SQLite rate limiter is single-host only.
- Workload sandbox is disabled.
- No multi-host restore.
