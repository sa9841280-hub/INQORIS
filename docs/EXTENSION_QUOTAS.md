# INQORIS extension quotas

Quotas are organization-scoped and centrally enforced in the main process.

## Limits

- `max_concurrent`: concurrent executions per organization.
- `max_per_minute`: executions started per rolling 60 seconds.
- `max_duration_seconds`: maximum execution duration.
- `max_input_bytes`: maximum input size.
- `max_output_bytes`: maximum output size.

## Enforcement

- Checked before spawning a worker.
- Atomic within the process via a lock.
- Violations raise `quota_exceeded` (HTTP 429).
- No bypass through retries: each attempt is counted.

## API

- `GET /api/v1/organizations/{org}/extension-quota`
- `PATCH /api/v1/organizations/{org}/extension-quota`

## Boundary tests

Tests cover boundary conditions and concurrent races.
PYEOF
echo done