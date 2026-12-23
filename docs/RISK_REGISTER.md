# INQORIS Risk Register

| Risk | Impact | Likelihood | Mitigation | Owner |
|------|--------|------------|------------|-------|
| Repository is public | High | High | Keep secrets out of repo, use env‑based key management | Austin Sakthivel |
| 428 untracked research files | Medium | High | Leave untouched, do not commit | Austin Sakthivel |
| No cloud KMS | High | Medium | Use EnvKeyManager interface, plug in KMS later | Austin Sakthivel |
| SQLite‑only secret store | Medium | Medium | Encrypted at rest, local dev only | Austin Sakthivel |
| Minute‑based rate windows | Medium | Medium | Document limitation, future sliding window | Austin Sakthivel |
| Single‑machine concurrency | Medium | Medium | SQLite WAL + BEGIN IMMEDIATE, no distributed lock | Austin Sakthivel |
| 56 skipped tests | Low | Medium | Review and fix skips if real coverage gaps | Austin Sakthivel |
| No live provider | Medium | High | Keep provider disabled, mock‑only tests | Austin Sakthivel |
