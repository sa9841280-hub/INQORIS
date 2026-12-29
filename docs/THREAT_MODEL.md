# INQORIS Threat Model

Round 112, Stage 0. Scope: the application as it exists at HEAD `32a0311`,
plus the planned local desktop edition (Python launcher showing the local web
UI, backend and worker on 127.0.0.1, per-launch secret, unsigned installer,
local SQLite and local key file). Documentation only; no code changes.

## Assets

- User accounts, password hashes, session tokens and MFA secrets.
- Organisation, team, project, workspace and investigation data in SQLite.
- Sealed secrets (API keys, MFA secrets, extension signer secrets) and the
  local master key file `.secret_master.key`.
- Backup files produced by `backup_sqlite` / `restore_sqlite`.
- Local files under the analysis root used by `code.review.static`.
- Worker state files (pid, state, log) under `.inqoris/worker`.

## Trust boundaries

- Browser (untrusted input) -> local HTTP server on 127.0.0.1.
- Authenticated user -> organisation / team / project permission checks.
- Local OS user -> SQLite database, key file, backups and worker state.
- Background worker process -> database and workflow execution engine.
- Optional federation transport peer -> local service (disabled by default).
- Optional external model provider -> environment-configured API key.

## Threats considered

- Local desktop users reading or changing files belonging to another OS user.
- Authenticated users crossing organisation, team or project boundaries.
- Untrusted project files and operation inputs.
- Background workers and stale execution recovery.
- Local HTTP service exposure and cross-origin requests.
- Filesystem access and path traversal.
- Database records and SQLite file permissions.
- Auth secrets and sealed secret key storage.
- Backup files and restore safety copies.
- Update path and installer integrity.
- Future external integrations (federation transport, model providers).

## Findings

- T-01 | HIGH | `src/chaosmind/collab/security.py:95-131` | Status: fixed in Round 113 (key moved to per-user folder). | Local fallback master key is stored as `.secret_master.key` beside the database and protected only by best-effort `chmod 0600`; require `INQORIS_SECRET_MASTER_KEY` (or OS key storage) for desktop and keep the key out of the database folder.
- T-02 | MEDIUM | `src/chaosmind/collab/db.py:15-36` | Status: fixed in Round 113 (Windows ACL helper and reporting). | SQLite permission hardening uses `os.chmod` and silently ignores `OSError`, so Windows ACLs may leave database and key files readable; implement OS-specific ACL restriction or fail closed.
- T-03 | MEDIUM | `src/chaosmind/collab/rate_limit.py:163-175` | Status: fixed in Round 114 (fail closed with in-memory fallback). | `SQLiteRateLimiter` formerly failed open on `sqlite3.Error`, allowing traffic when the database was unavailable; now fails closed and uses the in-memory fallback.
- T-04 | MEDIUM | `src/chaosmind/collab/auth.py:438-443` | Status: fixed in Round 114 (read failure treated as locked). | Login lockout read failure fails open and returns without enforcing the lock; treat read errors as locked or retry.
- T-05 | MEDIUM | `src/chaosmind/collab/api.py:68-111` | Status: fixed in Round 114 (2 MiB body, 10000 items, depth 32, 64 KiB auth cap). | Request body limit formerly defaulted to 12 MB via INQORIS_MAX_REQUEST_BYTES and JSON allowed up to 100000 items and depth 64, which could exhaust memory; lowered defaults and added a 64 KiB auth-route cap.
- T-06 | MEDIUM | `src/chaosmind/collab/backup.py:36-113` | Status: fixed in Round 113 (safety copy removed after success). | Backup and restore files contain sealed secrets and are protected only by best-effort `chmod 0600`, and restore keeps a `.pre-restore` safety copy; encrypt backups or document key handling and remove the safety copy after success.
- T-07 | LOW | `src/chaosmind/collab/backup.py:109-113` | Status: fixed in Round 113 (safety copy removed after success). | Restore leaves a `.pre-restore` safety copy of the database that is not cleaned up; delete it after a successful restore.
- T-08 | HIGH | repository root / `pyproject.toml` / `src/chaosmind/desktop/launcher.py` | Desktop launcher now exists (Round 119) but no signed installer or integrity check is defined; portable distribution is unsigned. Add a signed installer pipeline before any public desktop distribution.
- T-09 | LOW | `src/chaosmind/collab/server.py:156-161` | Status: fixed in Round 115 (wildcard origins rejected at startup). | CORS credentials are enabled for any origin listed in `CHAOSMIND_ALLOWED_ORIGINS`; validate and document that list and reject wildcard origins.
- T-10 | MEDIUM | `src/chaosmind/collab/static/app.js:8-240` | Session token is stored in browser `sessionStorage` and sent as a bearer token; combined with an unsigned local installer this raises token theft risk; use a per-launch secret and bind the local service to it.
- T-11 | LOW | `src/chaosmind/collab/operations_code_review.py:74-90` | Status: fixed in Round 115 (explicit root and confinement). | `code.review.static` defaults its analysis root to the current working directory; starting the service in a sensitive directory can expose file paths and findings; require an explicit root and restrict roots.
- T-12 | MEDIUM | `src/chaosmind/collab/model_provider.py:87,394` | Status: documented in Round 115 (env-only keys). | Optional provider API keys are read from environment variables and are not sealed in the database; document env-only handling and avoid logging them.
- T-13 | INFORMATIONAL | `src/chaosmind/collab/base.py:28,227-231` | Authorisation relies on role strings and membership tables; there is no row-level ACL beyond organisation, team and project membership; review for desktop multi-user use.

## Top findings to fix before public desktop distribution

- T-08: unsigned installer with no integrity check.
- T-10: bearer token in browser storage for a local service.
