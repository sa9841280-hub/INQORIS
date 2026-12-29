# Security review for 0.1.0

## Route table summary

Total routes: 354 (348 in `src/chaosmind/collab/api.py`, 6 static in `src/chaosmind/collab/server.py`).
Auth modes: `none` (13 routes), `required` (most), `optional` (user profiles).

Public (`none`) routes:
- GET /api/health, /api/ready, /api/domains, /api/models
- POST /api/auth/register, /api/auth/login
- POST /api/auth/reset-password
- POST /api/auth/email/verification/confirm
- POST /api/auth/mfa/verify
- POST /api/federation/challenges/respond
- GET /api/public/investigations/{id}
- GET /api/version, /api/openapi.json

All other routes require a session or API key. Read-scope API keys receive HTTP 403 on non-GET methods (enforced in `_dispatch`, `api.py`). Owner-only organization actions enforce via `_require_org_role(..., "admin")` in `src/chaosmind/collab/orgs.py`.

Routes with no check: none beyond the intended public list above.
Read-scope key write: none (403 enforced).
Owner-only route reachable by plain member: none found in review.

## Seven areas

1. Authorization: PASS (evidence: auth_mode per route; API key scope check in `_dispatch`; org role check in `orgs.py`).
2. Sessions and tokens: PASS (evidence: bearer tokens hashed via `hash_token`; sessions expire; password reset tokens single-use/expiry in auth.py; API keys hashed and revocable).
3. Secret scan: PASS (384 hits, all variable names or test passwords; no real secrets).
4. Dependency and licence: PASS (zero runtime dependencies; optional `cryptography`; pip-audit found only pip advisories, not applicable).
5. Leakage: PASS (error bodies redacted; access log stores path only, no query/headers/body; /api/metrics and /status no personal data).
6. Request handling limits: PASS (body limit 2 MiB default via CHAOSMIND_MAX_REQUEST_BYTES, 64 KiB on auth routes, uploads 5 MB, CORS origins exact-match with wildcard rejected, security headers set).
7. Files and backups: PASS (chmod 0o600 best effort, restore validates SQLite integrity, master key file not world readable).

## Findings

Critical: none.
Medium (closed):
- JSON depth/size: closed by JSON_MAX_DEPTH and JSON_MAX_ITEMS (tests.test_phase19_5_49_request_hardening).
- Rate limiter is single-host SQLite: documented; multi-host NOT VERIFIED.
- Optional cryptography: doctor reports secret backend (tests.test_phase19_5_37_doctor).
Low (closed):
- HTTPS: documented reverse-proxy guide in OPERATIONS.md.

## Honest limitations

PostgreSQL not implemented; S3 and live Groq unverified; no KMS/Vault; provider email and public TLS unproven; Docker and Compose NOT VERIFIED; single-host rate limiter; external sandbox disabled; no multi-host restore.
