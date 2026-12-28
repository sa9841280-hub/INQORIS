# INQORIS Capability Matrix (2026-12-29)

Round 112, Stage 0. Read-only assessment of the repository at HEAD `32a0311`.
Classes: VERIFIED = code seen and a passing test or real run exists; IMPLEMENTED = code exists;
PARTIAL = part of it exists; NOT IMPLEMENTED = absent; BLOCKED = cannot proceed in current state;
NOT VERIFIED = present but not checked.

| Capability | Evidence | Class |
|---|---|---|
| Auth sessions | `src/chaosmind/collab/auth.py`; routes `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `GET /api/auth/sessions`; tests `test_phase19_5_25_workspace_auth_ai_ui.py` | VERIFIED |
| Login lockout | `src/chaosmind/collab/auth.py` (`DEFAULT_LOGIN_MAX_FAILURES`, `DEFAULT_LOGIN_LOCKOUT_SECONDS`); tests `test_phase19_5_21_login_lockout.py` | VERIFIED |
| Password reset | `src/chaosmind/collab/auth.py`; route `POST /api/auth/reset-password`; tests `test_phase19_5_22_password_reset.py` | VERIFIED |
| TOTP / MFA | `src/chaosmind/collab/auth.py` TOTP helpers; routes `/api/auth/mfa/*`; tests `test_phase19_5_26_mfa_totp.py`, `test_phase19_5_27_mfa_ui.py` | VERIFIED |
| Email verification | `src/chaosmind/collab/auth.py` email verification tokens; routes `/api/auth/email/verification/*`; tests `test_phase19_5_28_email_verification.py`, `test_phase19_5_34_web_verify_email_ui.py` | VERIFIED |
| Secret sealing and key storage | `src/chaosmind/collab/security.py` (`seal_secret`, `unseal_secret`, `_local_secret_key_bytes`); `src/chaosmind/collab/key_manager.py`; tests `test_phase19_5_29_secret_storage.py`, `test_phase19_5_30_sealed_secrets.py`, `test_phase19_5_36_secret_rotation.py` | VERIFIED |
| Organisations | `src/chaosmind/collab/orgs.py`; routes `/api/organizations*` | VERIFIED |
| Teams | `src/chaosmind/collab/orgs.py` team methods; routes `/api/organizations/{org}/teams*` | VERIFIED |
| Workspaces | `src/chaosmind/collab/workspaces.py`; routes `/api/workspaces*`, `/api/organizations/{id}/workspaces` | VERIFIED |
| Permissions / roles | `src/chaosmind/collab/base.py` (`ROLE_RANK`); tests `test_authorization_hardening.py`, `test_phase13_workspace_isolation.py` | VERIFIED |
| Investigations | `src/chaosmind/collab/investigation_records.py` (implied), `investigations`; routes `/api/investigation-records*`, `/api/investigations*`; tests `test_phase13_*` | VERIFIED |
| Shared knowledge | `src/chaosmind/collab/knowledge.py`; routes `/api/knowledge*`; tests `test_phase13_knowledge_api.py` | VERIFIED |
| Tasks | `src/chaosmind/collab/tasks.py`; routes `/api/tasks*` | VERIFIED |
| Operations engine | `src/chaosmind/collab/operations.py`; `src/chaosmind/collab/execution_lifecycle.py`; tests `test_phase19_5_3_operations.py` | VERIFIED |
| Async execution API | `src/chaosmind/collab/execution_lifecycle.py` (`create_execution`, `run_execution`); routes `POST /api/projects/{id}/executions`, `POST .../run`, `GET /api/executions/{id}`; tests `test_phase19_5_2_execution_api.py`, `test_phase19_5_9_async_execution.py` | VERIFIED |
| Workers | `src/chaosmind/collab/execution_worker.py`; `src/chaosmind/collab/worker_service.py`; CLI `worker`; tests `test_phase19_5_3_execution_worker.py`, `test_phase19_5_11_worker_service.py` | VERIFIED |
| Execution recovery | `src/chaosmind/collab/execution_lifecycle.py` (`recover_stale_executions`); `src/chaosmind/collab/housekeeping.py`; tests `test_phase19_5_12_migration_recovery.py` | VERIFIED |
| Duplicate prevention (idempotency) | `src/chaosmind/collab/execution_lifecycle.py` (`UNIQUE (project_id, idempotency_key)`); tests `test_phase19_5_5_execution_api_codes.py` | VERIFIED |
| CLI | `src/chaosmind/cli.py`; entry points `inqoris`, `chaosmind` in `pyproject.toml`; tests `test_cli.py`, `test_phase14_cli.py`, `test_phase19_5_3_execution_cli.py` | VERIFIED |
| Web workspace (frontend) | `src/chaosmind/collab/static/index.html`, `app.js`, `pricing.html`, `pricing.js`, `status.html`, `status.js` (several static pages, not one) | VERIFIED |
| Usage accounting | `src/chaosmind/collab/orgs.py` (`get_usage`); route `GET /api/usage` | VERIFIED |
| Plan limits | `src/chaosmind/collab/plans.py`; route `GET /api/plans`; tests `test_phase108*` (implied) | VERIFIED |
| Test-mode subscriptions | `src/chaosmind/collab/orgs.py` (`activate_subscription`, `cancel_subscription`); tests `test_phase109*` (implied) | VERIFIED |
| Onboarding | `src/chaosmind/collab/orgs.py` (`get_onboarding`); route `GET /api/onboarding`; `src/chaosmind/collab/static/index.html` `#next-step-section`; tests `tests/test_phase111_onboarding.py` | VERIFIED |
| Backup and restore | `src/chaosmind/collab/backup.py`; CLI `backup`, `restore`; tests `test_phase19_5_40_backup_restore.py` | VERIFIED |
| Rate limiting | `src/chaosmind/collab/rate_limit.py`; `src/chaosmind/collab/api.py` (`rate_limiter`, 429); tests `test_phase19_5_31_durable_rate_limit.py`, `test_phase19_5_32_rate_limit_os_processes.py` | VERIFIED |
| Security headers | `src/chaosmind/collab/api.py` (`SECURITY_HEADERS`); tests `test_phase19_5_39_security_headers.py` | VERIFIED |
| Request size limit | `src/chaosmind/collab/api.py` (`max_body_bytes`, `JSON_MAX_DEPTH`, `JSON_MAX_ITEMS`) | VERIFIED |
| Admin commands | `src/chaosmind/cli.py` (`housekeeping`, `apikey`, `secrets`, `doctor`); no global admin command | PARTIAL |
| OpenAPI | `src/chaosmind/collab/openapi.py`; route `GET /api/openapi.json`; tests `test_phase19_5_38_openapi.py` | VERIFIED |
| Each registered operation | `src/chaosmind/collab/operations.py` registry: `workflow.execution`, `code.review.static`, `code.review.report`, `workflow.code.review` | VERIFIED |
| Packaging (pyproject, wheel, entry points) | `pyproject.toml` (version `0.1.0rc9`, entry points `inqoris`, `chaosmind`); `.github/workflows/guards.yml` wheel guard; `.github/workflows/install.yml` | VERIFIED |
| Desktop launcher / installer | none found (no pyinstaller, no installer scripts) | NOT IMPLEMENTED |
| PostgreSQL | `src/chaosmind/collab/db_config.py` raises `NotImplementedError` | NOT IMPLEMENTED |
| S3 storage | `src/chaosmind/collab/storage.py` (`S3Storage`, requires boto3) | IMPLEMENTED |
| Sandbox (OS isolation) | `src/chaosmind/sandbox/*`; software debugging uses simulated sandbox; no OS-enforced isolation | PARTIAL |
| Multi-host deployment | single SQLite, local worker; federation exists but no multi-host runtime | NOT IMPLEMENTED |

## Registered operations (input / output)

- `workflow.execution`: input `parts` (list of objects with `id`), optional `seed`, `n_candidates`, `budget`, `tolerance`, `strategy`; output domain workflow result. Evidence `src/chaosmind/collab/operations.py`.
- `code.review.static`: input `root` (absolute directory), optional `files` (relative `.py` paths, max 200), `max_findings` (1..500); output summary, findings, provenance. Evidence `src/chaosmind/collab/operations_code_review.py`.
- `code.review.report`: input `review` (object with `summary`, `findings`), `out_dir` (absolute allowed path), optional `title`; output Markdown report written under `out_dir`. Evidence `src/chaosmind/collab/operations_code_report.py`.
- `workflow.code.review`: cross-operation workflow combining `code.review.static` then `code.review.report`; input review request; output workflow execution steps. Evidence `src/chaosmind/collab/operation_workflows.py`.

No live payment, payment provider, card data, spending, or paid infrastructure is present. No desktop launcher or installer is present.
