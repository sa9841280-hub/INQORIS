# INQORIS extension isolation limitations

## What this build does

- External extension work runs in a separate process (ordinary process
  isolation).
- The worker has no database handle and receives only authorized inputs.
- Timeouts, output limits and quotas are enforced by the supervisor.

## What this build does NOT do

- No OS-enforced sandbox (no Windows job object, no restricted token, no
  seccomp, no container).
- No memory cap (rlimit) on Windows.
- No network namespace isolation; the worker can open sockets, but the
  `external_service` capability restricts URLs to the configured endpoint.
- No filesystem sandbox; the worker inherits the host filesystem permissions.

## Honest statement

Process separation alone is not a complete security sandbox. Treat the worker
as ordinary-process isolation only. Do not run untrusted extensions in this
environment without additional OS-level controls.
PYEOF
echo done