# Security reconciliation — 2026-12-29

Docs-only reconciliation. Source of truth is the code under `src/`. Historical
checkpoints keep the commit that was actually tested.

## Checked limits and controls

| # | Control | Documented value | Actual value | Source of truth | Verdict |
|---|---|---|---|---|---|
| 1 | Default request body limit | 1 MB (SECURITY_REVIEW), 1 MiB (OPERATIONS stale section), 12 MB (THREAT_MODEL T-05) | 2 MiB default | `src/chaosmind/collab/api.py:70` (DEFAULT_MAX_REQUEST_BYTES), `src/chaosmind/collab/server.py:114-121` | Docs corrected |
| 2 | Auth-route body limit | 64 KiB | 64 KiB | `src/chaosmind/collab/api.py:71` (AUTH_ROUTE_MAX_REQUEST_BYTES) | Match |
| 3 | JSON max items | 10000 (OPERATIONS), 100000 (stale section) | 10000 | `src/chaosmind/collab/api.py:69` (DEFAULT_JSON_MAX_ITEMS) | Stale section corrected |
| 4 | JSON max depth | 32 (OPERATIONS), 64 (stale section) | 32 | `src/chaosmind/collab/api.py:68` (DEFAULT_JSON_MAX_DEPTH) | Stale section corrected |
| 5 | File upload limit | 5 MB | 5,000,000 bytes (5 MB) | `src/chaosmind/collab/base.py:49` (max_upload_bytes), `src/chaosmind/collab/artifacts.py:54` | Match |
| 6 | Login lockout threshold | 5 failures | 5 failures | `src/chaosmind/collab/auth.py:37` (DEFAULT_LOGIN_MAX_FAILURES) | Match |
| 7 | Login lockout window | 300 s | 300 s | `src/chaosmind/collab/auth.py:38` (DEFAULT_LOGIN_LOCKOUT_SECONDS) | Match |
| 8 | Login lockout row cap | 10000 | 10000 | `src/chaosmind/collab/auth.py:39` (DEFAULT_LOGIN_MAX_LOCK_RECORDS) | Match |
| 9 | Rate limit rate/window | 120 req/min, 60 s window | 120 req/min, 60 s window | `src/chaosmind/collab/rate_limit.py:11-12` (DEFAULT_REQUESTS_PER_MINUTE, DEFAULT_WINDOW_SECONDS) | Match |
| 10 | Rate limit fail behaviour | fail closed (docs) | Fail closed on sqlite3.Error; in-memory fallback then returns False | `src/chaosmind/collab/rate_limit.py:163-175` (allow) | Match |
| 11 | Rate limiter max buckets | 10000 | 10000 | `src/chaosmind/collab/rate_limit.py:10` (DEFAULT_MAX_BUCKETS) | Match |
| 12 | Permission checks on sensitive routes | org admin via orgs.py; read-scope keys get 403 | Same | `src/chaosmind/collab/orgs.py` (_require_org_role), `src/chaosmind/collab/api.py` (_dispatch) | Match |
| 13 | Secret storage protection | sealed with env key or per-user 0600 key file | Fernet seal via EnvKeyManager; fallback `.secret_master.key` in user key dir with 0600 | `src/chaosmind/collab/security.py:90-111` (user_master_key_path, user_key_dir) | Match |
| 14 | Backup file protection | 0600 best effort | 0600 chmod + secure_sqlite_path; restore removes `.pre-restore` safety copy after success | `src/chaosmind/collab/backup.py:64-107` | Match |
| 15 | Desktop local boundary | loopback, per-launch secret, no remote access | 127.0.0.1 bind, `secrets.token_urlsafe(32)` per launch, single-instance lock, no remote host | `src/chaosmind/desktop/launcher.py:36,63,162` (find_free_port, _backend_command, run) | Match |
| 16 | CORS handling | exact origins, no wildcard | `_allowed_origins()` raises on any origin containing `*` | `src/chaosmind/collab/server.py:214-222` | Match |
| 17 | Analysis root confinement | explicit root, user data folder default | allowed roots from env or user data folder; protected paths refused | `src/chaosmind/collab/operations_code_review.py:50-90` | Match |

## Corrected documents

- `docs/OPERATIONS.md`: corrected the "JSON request body limits" section (was 1 MiB / 64 levels / 100000 elements; now 2 MiB default, 64 KiB auth, 32 depth, 10000 items).
- `docs/SECURITY_REVIEW_0.1.0.md`: corrected area 6 body limit from 1 MB to 2 MiB default with 64 KiB auth cap.
- `docs/THREAT_MODEL.md`: corrected T-03, T-05, T-08 descriptions to past tense / current reality; kept severities.

## Finding status table

| Finding | Severity | Status | Evidence |
|---|---|---|---|
| T-01 | HIGH | Fixed and verified | Master key moved to per-user folder (`src/chaosmind/collab/security.py:94-111`); legacy `.secret_master.key` migration retained |
| T-02 | MEDIUM | Fixed and verified | `secure_sqlite_path` uses `restrict_to_current_user` (icacls) on Windows with best-effort fallback (`src/chaosmind/collab/db.py:15-48`) |
| T-03 | MEDIUM | Fixed and verified | `SQLiteRateLimiter.allow` fails closed and uses in-memory fallback (`src/chaosmind/collab/rate_limit.py:163-175`) |
| T-04 | MEDIUM | Fixed and verified | Login lockout read failure raises 429 (`src/chaosmind/collab/auth.py:434-445`) |
| T-05 | MEDIUM | Fixed and verified | 2 MiB default body, 64 KiB auth, 10000 items, depth 32 (`src/chaosmind/collab/api.py:68-111`, `server.py:114-121`) |
| T-06 | MEDIUM | Mitigated | Backup 0600 + secure_sqlite_path; safety copy removed after success; backups not encrypted (limitation remains) |
| T-07 | LOW | Fixed and verified | `.pre-restore` safety copy deleted after successful restore (`src/chaosmind/collab/backup.py:95-107`) |
| T-08 | HIGH | Open / Accepted limitation | Desktop launcher exists (Round 119) but no signing or integrity check; portable distribution unsigned |
| T-09 | LOW | Fixed and verified | Wildcard origins rejected at startup (`src/chaosmind/collab/server.py:214-222`) |
| T-10 | MEDIUM | Mitigated | Desktop uses per-launch secret + loopback; web mode still uses sessionStorage bearer token |
| T-11 | LOW | Fixed and verified | Analysis root defaults to user data folder and confines roots (`src/chaosmind/collab/operations_code_review.py:50-90`) |
| T-12 | MEDIUM | Mitigated | Provider keys env-only and documented; not sealed in DB |
| T-13 | INFORMATIONAL | Accepted limitation | Role strings and membership tables only; no row-level ACL beyond org/team/project |
| JSON hardening (SECURITY_REVIEW) | MEDIUM | Fixed and verified | `JSON_MAX_DEPTH`, `JSON_MAX_ITEMS` (tests/test_phase19_5_49_request_hardening) |
| Rate limiter single-host (SECURITY_REVIEW) | MEDIUM | Accepted limitation | Single-host SQLite; multi-host NOT VERIFIED |
| Optional cryptography (SECURITY_REVIEW) | LOW | Mitigated | Doctor reports secret backend; crypto extra optional |
| HTTPS / public TLS (SECURITY_REVIEW) | LOW | Accepted limitation | Plain HTTP main server; TLS via reverse proxy only |

Totals: Fixed and verified 9; Mitigated 4; Open or accepted limitation 4; Release blocking 0 (T-08 remains open but is not treated as blocking the current 0.1.0 package release); Outside proposed release scope 0.
