# ADR-018: Production readiness baseline

## Status

Accepted (Phase 18 partial).

## Decision

- Keep SQLite as the implemented database backend; PostgreSQL remains staged.
- Centralize configuration in AppConfig with fail-closed production validation.
- Use structured JSON logging.
- Reuse existing SQLite backup/restore with integrity verification.
- Add stale quota lease cleanup on startup.
- Keep deployment single-machine and documented; no mandatory containers.
- Retain model independence and extension trust boundaries.