# INQORIS extension execution protocol

Phase 17 turns registered extensions into controlled, executable capabilities.
External work runs in a supervised separate process.

## Request

Sent as one JSON object on the worker's stdin:

```json
{
  "protocol_version": "1",
  "execution_id": "...",
  "correlation_id": "...",
  "extension": { "id": "...", "name": "...", "version": "...", "kind": "...",
    "capabilities": [], "permissions": [], "config": {},
    "integration": {}, "trust_level": "...", "trust_state": "...",
    "manifest_digest": "..." },
  "capability": "external_service",
  "permission": "read_context",
  "inputs": {},
  "limits": { "timeout_seconds": 15, "max_output_bytes": 262144,
              "max_input_bytes": 262144 },
  "context": { "organization_id": "...", "actor_id": "..." }
}
```

## Response

One JSON object on stdout:

```json
{
  "protocol_version": "1",
  "execution_id": "...",
  "status": "success",
  "result": {},
  "error": null,
  "metrics": { "duration_ms": 12, "output_bytes": 42 },
  "findings": []
}
```

## Rules

- The main process authorizes before spawning.
- The worker has no database handle and no host internals.
- `external_service` may only reach the configured endpoint. Inputs cannot
  override the URL.
- `evidence_processor` returns findings marked `generated`, never `verified`.
- Timeouts kill the process. Oversized output is rejected.
- A process crash becomes a `worker_crash` failure, never a success.
PYEOF
echo done