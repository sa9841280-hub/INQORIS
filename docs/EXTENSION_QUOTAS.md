# INQORIS extension quotas

Quotas are organization-scoped and enforced in the main process.

## Limits

- `max_concurrent`: concurrent executions per organization.
- `max_per_minute`: executions started per rolling 60 seconds.
- `max_duration_seconds`: maximum execution duration.
- `max_input_bytes`: maximum input size.
- `max_output_bytes`: maximum output size.

## Enforcement

- Checked before spawning a worker.
- Shared across processes via a SQLite lease table
  (`extension_quota_leases`) with `BEGIN IMMEDIATE` transactions.
- Atomic across threads and processes on the same database file.
- Violations raise `quota_exceeded` (HTTP 429).
- Each attempt is counted; retries do not bypass limits.
- Leases expire after `max_duration_seconds` plus a grace period, so a
  crashed worker does not permanently consume the quota. A crashed worker's
  lease is reconciled automatically once it expires.

## Process scope

- Enforcement is shared only when all INQORIS processes use the same database
  file. Separate databases do not share quotas.
- Enforcement is SQLite-lock based; it is not a distributed lock across hosts.

## API

- `GET /api/v1/organizations/{org}/extension-quota`
- `PATCH /api/v1/organizations/{org}/extension-quota`

## Tests

- Boundary conditions, concurrent races within one process, and a
  multi-process lease test are covered in `tests/test_phase17_execution.py`.