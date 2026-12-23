# INQORIS Backlog

1. Implement workflow execution idempotency (scoped keys, atomic reservations, conflict errors).
2. Add execution recovery and unknown‑outcome reconciliation.
3. Define failure taxonomy (validation, auth, authorization, not found, conflict, quota, timeout, internal, unknown).
4. Add tests for duplicate/concurrent workflow requests, crash recovery, stale ownership, expired keys, unknown outcomes.
5. Replace EnvKeyManager with cloud KMS for production.
6. Upgrade rate limiting to sliding window or distributed cache.
7. Run live provider integration (owner approval required).
8. Commit project state records (PROJECT_STATE.md, MILESTONE_REGISTER.md, RISK_REGISTER.md, BACKLOG.md).
