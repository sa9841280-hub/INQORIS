# INQORIS idempotency and execution recovery

## Idempotency (extension execution)

Clients may send `idempotency_key` in the execute-extension request body.

- Same key and same request: the original result is replayed.
- Same key with a different request payload: `conflict` error.
- Keys expire after one hour.
- Concurrent requests with the same key are handled with a database unique
  constraint; one proceeds, others receive a conflict or replay.

## Recovery

- Stale quota leases are cleaned on startup.
- Background jobs use the existing recover_abandoned mechanism.
- Interrupted extension executions cannot be recorded as successful because
  records are written only after completion.

## Limitations

- Idempotency is implemented for extension execution only.
- Workflow and agent execution rely on existing job recovery.
- Unknown outcomes are not automatically retried.