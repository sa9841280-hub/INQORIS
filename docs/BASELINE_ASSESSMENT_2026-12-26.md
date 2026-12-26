# INQORIS Baseline Assessment — 2026-12-26

- **Repository:** `<repo-root>`
- **Base commit:** `987144c` (`origin/main..HEAD`: 73 local commits, not pushed)
- **Working tree at assessment:** 0 tracked modified, 428 untracked (preserved untouched)
- **Schema version:** 32 (latest migration: `phase 19.5.17 execution key time column types`)
- **Upcoming milestones:** Release candidate `2026-12-28`, public release `2027-01-02`, monetisation `2027-01-26`
- **Assessment rule:** No source or test changes; every `IMPLEMENTED` / `TESTED` row cites exact module test output executed in this round with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src` and `C:\Program Files\Git\usr\bin` on `PATH` (for `openssl` in `tests.test_phase10_7c`).

## Status legend and counts

- **IMPLEMENTED (16):** Code exists, tests cover the core capability, and those tests were run and passed in this round.
- **TESTED (5):** Tests exist and passed in this round, but the area has an explicit partial/stub/local-only limitation noted in `GAP`.
- **NOT VERIFIED (1):** Files exist, but no test or build check was executed in this round.
- **BLOCKED (3):** Depends on an external service, API key, optional package, or disabled execution boundary not available in this environment.

Total capability areas: **25** (`16 IMPLEMENTED`, `5 TESTED`, `1 NOT VERIFIED`, `3 BLOCKED`).

## Capability baseline

| # | Area | WHAT IT IS | STATUS | EVIDENCE | GAP |
| --- | --- | --- | --- | --- | --- |
| 1 | Projects & workspaces | Project CRUD, workspace overview, and project-scoped container APIs. | IMPLEMENTED | `src/chaosmind/collab/projects.py`, `src/chaosmind/collab/workspaces.py`; `tests.test_phase12_workspaces` (`Ran 8 tests in 2.978s`, `OK`), `tests.test_phase12_workspace_api` (`Ran 6 tests in 1.516s`, `OK`), `tests.test_phase12_workspace_overview` (`Ran 16 tests in 3.921s`, `OK`) | No hosted deployment or multi-instance persistence beyond local SQLite. |
| 2 | Organisations, teams & permissions | Orgs, invitations, membership roles (`owner`/`admin`/`contributor`/`viewer`), and execution route RBAC. | IMPLEMENTED | `src/chaosmind/collab/orgs.py`, `src/chaosmind/collab/api.py`; `tests.test_phase3_platform` (`Ran 42 tests in 16.973s`, `OK`), `tests.test_phase19_5_13_execution_auth` (`Ran 7 tests in 8.167s`, `OK`) | No SSO/SCIM, SAML, or enterprise directory sync. |
| 3 | Executions & async runs | Lifecycle state machine (`queued`/`running`/`succeeded`/`failed`/`unknown`/`cancelled`), sync/async HTTP routes, retry limits, recover/reconcile. | IMPLEMENTED | `src/chaosmind/collab/execution_lifecycle.py`, `src/chaosmind/collab/workflow_execution.py`, `src/chaosmind/collab/api.py`; `tests.test_phase19_5_execution_lifecycle` (`Ran 15 tests in 2.031s`, `OK`), `tests.test_phase19_5_2_execution_api` (`Ran 20 tests in 4.716s`, `OK`), `tests.test_phase19_5_9_async_execution` (`Ran 13 tests in 20.588s`, `OK`) | Single-node SQLite only (Round 28 populated `workflow_execution_keys.id` on insert). |
| 4 | Operations registry & code review ops | Named operation contract/registry (`workflow.execution`, `code.review.static`, `code.review.report`, `workflow.code.review`) with root-bounded validation. | IMPLEMENTED | `src/chaosmind/collab/operations.py`, `src/chaosmind/collab/operations_code_review.py`, `src/chaosmind/collab/operations_code_report.py`; `tests.test_phase19_5_3_operations` (`Ran 9 tests in 2.137s`, `OK`), `tests.test_phase19_5_6_operation_dispatch` (`Ran 8 tests in 9.249s`, `OK`), `tests.test_phase19_5_7_code_review_operation` (`Ran 21 tests in 2.845s`, `OK`) | Static Python-only analysis bounded to 200 files / 500 findings under `CHAOSMIND_ANALYSIS_ROOTS`; no generic per-execution evidence table. |
| 5 | Workflows | Cross-operation dependency workflows with per-step persistence/resume (`workflow_execution_steps`) plus problem workflow APIs. | IMPLEMENTED | `src/chaosmind/collab/operation_workflows.py`, `src/chaosmind/collab/workflows.py`; `tests.test_phase19_5_8_cross_operation_workflow` (`Ran 10 tests in 12.167s`, `OK`), `tests.test_phase11_workflow` (`Ran 10 tests in 0.096s`, `OK`), `tests.test_phase12_workflow_api` (`Ran 5 tests in 1.624s`, `OK`) | Workflow engine writes `workflow_execution_steps` rather than child execution rows, so no engine path sets `parent_execution_id`. |
| 6 | Worker service & background execution | Polling worker thread pool, heartbeat/timeout/recovery, DB-derived outcome counters, and supervised `worker start/status/stop` CLI. | IMPLEMENTED | `src/chaosmind/collab/execution_worker.py`, `src/chaosmind/collab/worker_service.py`; `tests.test_phase19_5_3_execution_worker` (`Ran 8 tests in 3.507s`, `OK`), `tests.test_phase19_5_11_worker_service` (`Ran 5 tests in 8.836s`, `OK`), `tests.test_phase19_5_16_worker_timeout_determinism` (`Ran 6 tests in 1.504s`, `OK`) | Local SQLite threads only; no external broker/queue or distributed scheduler; reboot service file not auto-installed. |
| 7 | Execution lineage & provenance | `parent_execution_id` column, cycle/depth-8 checks, same-project enforcement, `GET /api/executions/{id}/children`, and result-JSON file provenance. | IMPLEMENTED | `src/chaosmind/collab/execution_lifecycle.py`, `src/chaosmind/collab/api.py`, `src/chaosmind/collab/migrations.py`; `tests.test_phase19_5_15_execution_lineage` (`Ran 8 tests in 7.658s`, `OK`) | No automatic parent linking from workflow steps; `docs/PUBLIC_API_REFERENCE.md:188` still carries a stale sentence saying no parent/child link is stored. |
| 8 | Findings, evidence & investigations | Investigation records, evidence model v2 (in-memory), fusion/uncertainty, and investigation APIs. | TESTED | `src/chaosmind/collab/investigations.py`, `src/chaosmind/collab/investigation_model.py`, `src/chaosmind/evidence_v2/`; `tests.test_phase13_investigation_api` (`Ran 16 tests in 3.784s`, `OK`), `tests.test_phase13_investigation_model` (`Ran 6 tests in 2.274s`, `OK`), `tests.test_evidence_v2` (`Ran 33 tests in 0.002s`, `OK`) | Manual investigation evidence/findings routes (`POST .../evidence`, `POST .../findings`, `GET .../findings`) have no backing store and return `422 capability_unavailable` after auth/scope checks (updated in Round 19; no route returns `501`). |
| 9 | Research, benchmarks & static analysis | Synthetic benchmark generator, experiment evaluation, AST static reasoning, program graph, and cross-file analysis. | IMPLEMENTED | `src/chaosmind/analysis/static_reasoning.py`, `src/chaosmind/analysis/cross_file.py`, `src/chaosmind/analysis/program_graph.py`, `src/chaosmind/collab/experiments.py`; `tests.test_cross_file` (`Ran 18 tests in 0.050s`, `OK`), `tests.test_static_reasoning` (`Ran 21 tests in 0.091s`, `OK`), `tests.test_phase14_experiments` (`Ran 15 tests in 5.861s`, `OK`) | Synthetic fixtures only; no calibrated real-repository accuracy claim; 18 dynamic fixture tests are opt-in and off by default. |
| 10 | Agents & orchestration | Agent registry, contracts, adapters, multi-agent orchestration runs, results, and Markdown reports. | IMPLEMENTED | `src/chaosmind/collab/agent_registry.py`, `src/chaosmind/collab/agent_orchestration.py`, `src/chaosmind/collab/agent_synthesis.py`; `tests.test_phase15_agents` (`Ran 25 tests in 5.904s`, `OK`), `tests.test_phase15_orchestration` (`Ran 33 tests in 11.179s`, `OK`) | Local/deterministic adapters only; no verified live LLM backend. |
| 11 | Federation & remote transport | Peer discovery, signed transport protocol, replay store, and local TLS transport client/server. | TESTED | `src/chaosmind/collab/federation*.py`; `tests.test_phase10_7c` (`Ran 30 tests in 19.296s`, `OK`), `tests.test_phase10_6d` (`Ran 10 tests in 4.986s`, `OK`) | Only loopback self-signed TLS tested (requires `openssl` on `PATH` on Windows); no real remote peer deployment verified. |
| 12 | Extensions & integrations | Organization-scoped extension manifest registry, signatures, activate/deactivate lifecycle, and quotas. | IMPLEMENTED | `src/chaosmind/collab/extensions.py`, `src/chaosmind/collab/extension_execution.py`, `src/chaosmind/collab/extension_signatures.py`; `tests.test_phase16_extensions` (`Ran 25 tests in 3.307s`, `OK`) | No public marketplace, third-party connector catalog, or isolated external runtime for untrusted extension code. |
| 13 | Governance, audit & trust/security | `activity_events` audit writer on execution write routes, API security headers/limits, and fail-closed offline trust verification. | IMPLEMENTED | `src/chaosmind/collab/api.py`, `src/chaosmind/collab/governance.py`, `src/chaosmind/trust/`; `tests.test_phase19_5_14_execution_audit` (`Ran 8 tests in 9.271s`, `OK`), `tests.test_phase16_security` (`Ran 13 tests in 2.062s`, `OK`), `tests.test_trust_security` (`Ran 36 tests in 0.151s`, `OK`) | `TrustDecision.authorizes_workload()` is always `False`; pure-Python Ed25519 is offline-only and not constant-time; authoritative security decision doc is untracked. |
| 14 | Web UI (workspace & executions) | Static HTML/CSS/JS SPA serving project workspace, Executions tab, create form with optional parent, detail panel, steps, children, and Retry. | IMPLEMENTED | `src/chaosmind/collab/static/index.html`, `src/chaosmind/collab/static/app.js`, `src/chaosmind/collab/static/styles.css`; `tests.test_phase19_5_4_workspace_executions_ui` (`Ran 5 tests in 5.815s`, `OK`), `tests.test_phase19_5_10_workspace_operation_ui` (`Ran 7 tests in 8.158s`, `OK`), `node scripts/ui_check.mjs` (`UI_EXIT=0`, Round 22) | Plain stdlib `ThreadingHTTPServer` serves no TLS; `docs/PUBLIC_API_REFERENCE.md:188` still carries a stale gap sentence. |
| 15 | CLI (`inqoris` / `chaosmind`) | Command-line interface for tasks, benchmarks, server, executions, and worker control. | IMPLEMENTED | `src/chaosmind/cli.py`, `src/chaosmind/__main__.py`; `tests.test_cli` (`Ran 8 tests in 0.444s`, `OK`), `tests.test_phase19_5_3_execution_cli` (`Ran 9 tests in 2.200s`, `OK`) | Editable/wheel console-script install (`pip install -e .`) not re-run this round; legacy `chaosmind` identifiers remain. |
| 16 | Public API (`/api/v1`), OpenAPI & SDK | Versioned `/api/v1/...` prefix, legacy `/api/...`, generated OpenAPI 3.0.3, error catalogue, and Python SDK. | IMPLEMENTED | `src/chaosmind/collab/public_api.py`, `src/chaosmind/collab/api.py`, `src/chaosmind/collab/server.py`; `tests.test_phase16_public_api` (`Ran 16 tests in 2.593s`, `OK`), `tests.test_phase16_sdk` (`Ran 24 tests in 1.083s`, `OK`), `tests.test_phase19_5_19_server_access_log` (added in Round 21) | Main HTTP server speaks plain HTTP only and must sit behind a TLS-terminating reverse proxy (`docs/OPERATIONS.md`); no per-request ID or user/project field returned from `api.dispatch` to the access log yet. |
| 17 | Auth & sessions | Register/login/logout/logout-all, PBKDF2 password hashing, hashed bearer session tokens with TTL, durable per-account login lockout, operator-issued single-use password reset tokens. | IMPLEMENTED | `src/chaosmind/collab/auth.py`, `src/chaosmind/collab/security.py`; `tests.test_phase3_platform` (`Ran 42 tests in 16.973s`, `OK`), `tests.test_phase19_5_13_execution_auth` (`Ran 7 tests in 8.167s`, `OK`), `tests.test_phase19_5_21_login_lockout` (added in Round 30), `tests.test_phase19_5_22_password_reset` (added in Round 32) | No email verification, MFA, or OAuth/SSO; password reset is operator-issued out-of-band because email delivery is not available. |
| 18 | Secret storage & key management | Provider-independent `KeyManagerInterface`, env-var `EnvKeyManager`, and SQLite-backed provider secret storage. | TESTED | `src/chaosmind/collab/key_manager.py`, `src/chaosmind/collab/provider_infra.py`; `tests.test_phase19_2_provider_infra` (`Ran 15 tests in 0.513s`, `OK`), `tests.test_phase19_3_provider_security` (`Ran 10 tests in 1.799s`, `OK`) | Env-var keys and SQLite secret store only; no KMS, Vault, HSM, or automated key rotation. |
| 19 | Rate limiting | Bounded, thread-safe in-memory token bucket limiter (default 120 req/min, burst 30, `max_buckets=10_000`, idle eviction) returning 429 `rate_limited`. | TESTED | `src/chaosmind/collab/rate_limit.py`, `src/chaosmind/collab/api.py`; `tests.test_phase9_1` (`Ran 19 tests in 3.752s`, `OK`; expanded in Round 20), `tests.test_phase16_security` (`Ran 13 tests in 2.062s`, `OK`) | Per-process and in-memory only (not shared across worker processes or hosts); shared backend remains an open owner decision. |
| 20 | Migrations & schema (v32) | Numbered SQL migrations (1–31) plus atomic Python migration 32 rebuilding `workflow_execution_keys` to `REAL NOT NULL` matching `_ensure_table`. | IMPLEMENTED | `src/chaosmind/collab/db.py`, `src/chaosmind/collab/migrations.py`, `src/chaosmind/collab/workflow_execution.py`; `tests.test_phase12_migration_integrity` (`Ran 2 tests in 0.532s`, `OK`), `tests.test_phase19_5_12_migration_recovery` (`Ran 7 tests in 7.506s`, `OK`), `tests.test_phase19_5_17_execution_key_times` (`Ran 6 tests in 4.162s`, `OK`) | SQLite DDL only; no PostgreSQL migration runner. |
| 21 | Backup & recovery | Online SQLite backup and restore helpers with `PRAGMA integrity_check` and atomic temp-file replace. | TESTED | `src/chaosmind/collab/backup.py`; `tests.test_phase18_ops` (`Ran 5 tests in 0.198s`, `OK`), `tests.test_phase9_1` (`Ran 19 tests in 3.752s`, `OK`) | Manual local SQLite file operations only; no scheduled backups, off-site replication, encryption at rest, or automated restore drills. |
| 22 | Packaging, install & containers | `pyproject.toml` (v0.1.0rc1, `setuptools>=77`, PEP 639 `Apache-2.0`, static UI `package-data`, stdlib-only), `Dockerfile`, and `docker-compose.yml`. | TESTED | `docs/PACKAGING_VERIFICATION_2026-12-26.md`: wheel build VERIFIED (`207` files, SHA-256 `d0651282...`, `WHEEL_BUILD_EXIT:0`), wheel install VERIFIED (Round 26), editable install VERIFIED (`EDITABLE_PIP_EXIT:0`, `EDITABLE_IMPORT_EXIT:0`, `EDITABLE_STATIC_EXIT:0`). | Docker image build/runtime and Docker Compose stack remain NOT VERIFIED. |
| 23 | Live external model provider (Groq) | Groq provider adapter/re-export wired to provider infrastructure. | BLOCKED | `src/chaosmind/collab/groq_provider.py`, `src/chaosmind/collab/groq_adapter.py`, `src/chaosmind/collab/model_provider.py`; offline tests `tests.test_phase19_1_groq` (`Ran 24 tests in 0.005s`, `OK`) | Live inference requires an external API key and network access (neither available/permitted here). |
| 24 | Isolated workload sandbox (Docker / WSL) | Sandbox interface, command/image validation, policy checks, and fail-closed `DockerSandbox`. | BLOCKED | `src/chaosmind/sandbox/docker.py`, `src/chaosmind/sandbox/policy.py`; `tests.test_sandbox` (`Ran 78 tests in 0.075s`, `OK (skipped=25)`), `tests.test_sandbox_policy` (`Ran 17 tests in 0.001s`, `OK`) | External workload execution and `AuthorizationGate.authorize` are intentionally disabled; no independently enforced isolation boundary exists. |
| 25 | PostgreSQL & S3 storage backends | Configuration factory for PostgreSQL (`db_config.py`) and optional `S3Storage` (`storage.py`). | BLOCKED | Source inspection: `src/chaosmind/collab/db_config.py` raises `NotImplementedError` for PostgreSQL; `src/chaosmind/collab/storage.py` requires optional `boto3`, credentials, and external S3 bucket. | PostgreSQL backend is unimplemented; S3 requires third-party `boto3` (not in `dependencies`) and external credentials/service. |

## Release blockers (before public release `2027-01-02`)

Ordered most serious first:

1. **No TLS termination on main HTTP server (access logging added in Round 21)** (`src/chaosmind/collab/server.py`, `docs/OPERATIONS.md`): structured JSON access logging now runs on logger `chaosmind.access` (flag `CHAOSMIND_ACCESS_LOG`, on by default in `serve()`). The server itself still speaks plain HTTP and does not terminate TLS, so deployments must bind to `127.0.0.1` behind a TLS-terminating reverse proxy (nginx/Caddy examples in `docs/OPERATIONS.md`).
2. **External workload execution and production authorization are disabled** (`src/chaosmind/sandbox/docker.py`, `README.md`): `DockerSandbox.run` and `AuthorizationGate.authorize` fail closed with no independently enforced isolation boundary. Product must either ship explicitly static-only or deliver an external sandbox boundary.
3. **Resolved in Round 19 — Three inherited investigation routes returned `501 not_implemented`** (`POST /investigations/{id}/evidence`, `POST /investigations/{id}/findings`, `GET /investigations/{id}/findings`): now enforce auth (`401`), project visibility (`404`), and write role (`403` on `POST`), and return `422 capability_unavailable` with actionable guidance. No route returns `501`.
4. **Live external model provider unverified** (`src/chaosmind/collab/groq_provider.py`): only offline contract tests pass; requires API key, network, rate/cost guards, and live smoke test if advertised as working.
5. **No production database or shared cross-process rate limiting** (`src/chaosmind/collab/db_config.py`, `src/chaosmind/collab/rate_limit.py`): PostgreSQL raises `NotImplementedError`. `RateLimiter._buckets` was bounded and made LRU/idle-evicting in Round 20 (`max_buckets=10_000`), but remains per-process and in-memory; a shared rate-limit service is still an open owner decision.
6. **Auth hardening partially closed in Rounds 30 and 32** (`src/chaosmind/collab/auth.py`): durable per-account failed-login lockout added (`5` failures, `300s` lock, `429 rate_limited`, `login_attempts` table); operator-issued single-use password reset tokens added (`password_reset_tokens` table, `PASSWORD_RESET_TOKEN_BYTES=32`, `DEFAULT_PASSWORD_RESET_TTL_SECONDS=900`, CLI `inqoris auth issue-reset-token` / `reset-password`, reset clears lockout and revokes sessions). Still missing: email verification and MFA/SSO; password reset tokens are delivered out of band because no email service exists.
7. **Secret management limited to env vars and SQLite** (`src/chaosmind/collab/key_manager.py`): no KMS/Vault/HSM integration or automated key rotation.
8. **Resolved in Round 31 — Dead pointers to untracked security doc removed**: `README.md`, `SECURITY.md`, and `docs/GETTING_STARTED.md` no longer reference untracked `research/FINAL_REMEDIATION_COMPLETION_DECISION.md` and instead point to tracked `docs/BASELINE_ASSESSMENT_2026-12-26.md` and `docs/PROJECT_STATE.md`. Root `CHANGELOG.md` added; 428 untracked files stay untouched.
9. **Resolved in Round 23 — Stale and contradictory documentation / version strings**:
   - `docs/PUBLIC_API_REFERENCE.md`, `README.md`, `docs/GETTING_STARTED.md`, and `docs/PROJECT_STATE.md` reconciled with `HEAD` (`6032b9b`), schema version 32, `1,973` tests (`56` skipped), and the live lineage UI.
   - Version aligned to `0.1.0rc1` in `pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py`, and `README.md`.
10. **Packaging and containers unverified**: `Dockerfile`, `docker-compose.yml`, and fresh wheel/editable install were not tested; on Windows, `tests.test_phase10_7c` requires `C:\Program Files\Git\usr\bin` (`openssl.exe`) on `PATH`.
11. **Resolved in Round 28 — `workflow_execution.py` `start_execution` left `workflow_execution_keys.id` NULL**: `start_execution` now inserts `new_id` (`str(uuid.uuid4())`) into `id` on every new row (tested in `tests/test_phase19_5_20_execution_key_id.py`).

## Monetisation blockers (before `2027-01-26`)

A search for `stripe|billing|subscription|invoice|checkout|payment` in `src/chaosmind/` returned **0 matches**. A paying customer requires:

1. **Billing & payment integration:** checkout, payment processor (e.g., Stripe), webhooks, idempotent event handling, receipts/invoices, tax/VAT, refunds, failed-payment dunning, and self-service cancellation.
2. **Plans, entitlements & metered quotas:** tier definitions tied to server-enforced limits (seats, projects, executions, storage, API rate limits, model tokens); existing `tenant_quota_leases` are not connected to commercial plans.
3. **Production infrastructure:** managed PostgreSQL, S3-compatible object storage, TLS termination, multi-instance worker/queue architecture, distributed rate limiting, scheduled encrypted backups, monitoring/alerting, and incident/SLA workflows.
4. **Customer account lifecycle:** email verification, self-service password reset, SSO/MFA for team tiers, and account export/deletion.
5. **Commercial & legal readiness:** Terms of Service, Privacy Policy, DPA, Acceptable Use Policy, pricing page, and support channel.

## Untracked files (428 total, untouched)

Grouped by directory and kind (from `git ls-files --others --exclude-standard`):

| Directory | Kind | Count | Commit guidance |
| --- | --- | --- | --- |
| `docs/` | Feature / reference docs (`.md`) | 27 | Review individually before committing. |
| `docs/` | Phase / security report docs (`.md`) | 35 | Keep out of product commits unless curated into release docs. |
| `docs/adr/` | Architecture Decision Record (`.md`) | 1 | Safe to review for inclusion if finalized. |
| `research/` | Phase / research report Markdown (`.md`) | 205 | **Do not bulk-commit**; curate public vs private research first. |
| `research/` | Security audit / remediation Markdown (`.md`) | 142 | **Do not bulk-commit**; audit for sensitive internal details/paths first (note `README.md` references `FINAL_REMEDIATION_COMPLETION_DECISION.md`). |
| `research/` | JSON results / manifests (`.json`) | 15 | **Do not bulk-commit**; generated/research outputs. |
| `research/` | Evaluation / generator scripts (`.py`) | 3 | Review before committing (`eval_phase44.py`, `eval_phase61.py`, `generate_holdout_benchmarks.py`). |

**Total untracked:** **428**.

Local **gitignored** artifacts observed at repo root (not part of the 428, **must never be committed**):
- `chaosmind_platform.db`, `chaosmind_platform.db-shm`, `chaosmind_platform.db-wal` (local SQLite DB + WAL/SHM)
- `.mypy_cache/`, `.pytest_cache/`, `.ruff_cache/` (tool caches)

## Push readiness checklist (for the 73 local commits on `origin/main..HEAD`)

Not executed this round; an audit must verify all items before any push to `origin/main`:

1. **Secrets in history:** scan all 73 commits and diffs for API keys, tokens, passwords, private keys, or `.env` values.
2. **Large files:** check blob sizes across `origin/main..HEAD` for databases, archives, screenshots, or binary artifacts.
3. **Generated files / caches / DBs:** confirm no `.db`, `-wal`, `-shm`, `.log`, `.pyc`, `__pycache__`, or `uploads/` files entered history.
4. **Private research & local paths:** scan for private research notes, personal emails, or hardcoded local paths (e.g., `C:/Users/...` currently present in `docs/OPERATIONS.md` examples).
5. **License & attribution:** confirm `LICENSE` (Apache-2.0) and any copied/vendored snippets or optional dependency notices are accurate.
6. **Version numbers:** decide whether `pyproject.toml` (`0.1.0`), `README.md` (`0.1`), and `server.py` (`INQORISPlatform/0.1`) should bump for the `2026-12-28` RC / `2027-01-02` public release.
7. **Broken cross-links to untracked files:** ensure tracked docs (like `README.md`) do not rely on untracked `research/` or `demos/` files on a fresh clone.
8. **CI parity:** confirm `.github/workflows/tests.yml` passes cleanly with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0` and `openssl` present.

## Test commands executed in this round

Command template (with `C:\Program Files\Git\usr\bin` prepended to `PATH`, `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, `PYTHONPATH=src`):

```text
python -m unittest <module>
```

Exact output lines (48 modules, all exit code `0`):

| Module | Exit | Result |
| --- | --- | --- |
| `tests.test_phase12_workspaces` | 0 | `Ran 8 tests in 2.978s` \| `OK` |
| `tests.test_phase12_workspace_api` | 0 | `Ran 6 tests in 1.516s` \| `OK` |
| `tests.test_phase12_workspace_overview` | 0 | `Ran 16 tests in 3.921s` \| `OK` |
| `tests.test_phase3_platform` | 0 | `Ran 42 tests in 16.973s` \| `OK` |
| `tests.test_phase19_5_13_execution_auth` | 0 | `Ran 7 tests in 8.167s` \| `OK` |
| `tests.test_phase19_5_execution_lifecycle` | 0 | `Ran 15 tests in 2.031s` \| `OK` |
| `tests.test_phase19_5_2_execution_api` | 0 | `Ran 20 tests in 4.716s` \| `OK` |
| `tests.test_phase19_5_9_async_execution` | 0 | `Ran 13 tests in 20.588s` \| `OK` |
| `tests.test_phase19_5_3_operations` | 0 | `Ran 9 tests in 2.137s` \| `OK` |
| `tests.test_phase19_5_6_operation_dispatch` | 0 | `Ran 8 tests in 9.249s` \| `OK` |
| `tests.test_phase19_5_7_code_review_operation` | 0 | `Ran 21 tests in 2.845s` \| `OK` |
| `tests.test_phase19_5_8_cross_operation_workflow` | 0 | `Ran 10 tests in 12.167s` \| `OK` |
| `tests.test_phase11_workflow` | 0 | `Ran 10 tests in 0.096s` \| `OK` |
| `tests.test_phase12_workflow_api` | 0 | `Ran 5 tests in 1.624s` \| `OK` |
| `tests.test_phase19_5_3_execution_worker` | 0 | `Ran 8 tests in 3.507s` \| `OK` |
| `tests.test_phase19_5_11_worker_service` | 0 | `Ran 5 tests in 8.836s` \| `OK` |
| `tests.test_phase19_5_16_worker_timeout_determinism` | 0 | `Ran 6 tests in 1.504s` \| `OK` |
| `tests.test_phase19_5_15_execution_lineage` | 0 | `Ran 8 tests in 7.658s` \| `OK` |
| `tests.test_phase13_investigation_api` | 0 | `Ran 16 tests in 3.784s` \| `OK` |
| `tests.test_phase13_investigation_model` | 0 | `Ran 6 tests in 2.274s` \| `OK` |
| `tests.test_evidence_v2` | 0 | `Ran 33 tests in 0.002s` \| `OK` |
| `tests.test_cross_file` | 0 | `Ran 18 tests in 0.050s` \| `OK` |
| `tests.test_static_reasoning` | 0 | `Ran 21 tests in 0.091s` \| `OK` |
| `tests.test_phase14_experiments` | 0 | `Ran 15 tests in 5.861s` \| `OK` |
| `tests.test_phase15_agents` | 0 | `Ran 25 tests in 5.904s` \| `OK` |
| `tests.test_phase15_orchestration` | 0 | `Ran 33 tests in 11.179s` \| `OK` |
| `tests.test_phase10_7c` | 0 | `Ran 30 tests in 19.296s` \| `OK` |
| `tests.test_phase10_6d` | 0 | `Ran 10 tests in 4.986s` \| `OK` |
| `tests.test_phase16_extensions` | 0 | `Ran 25 tests in 3.307s` \| `OK` |
| `tests.test_phase19_5_14_execution_audit` | 0 | `Ran 8 tests in 9.271s` \| `OK` |
| `tests.test_phase16_security` | 0 | `Ran 13 tests in 2.062s` \| `OK` |
| `tests.test_trust_security` | 0 | `Ran 36 tests in 0.151s` \| `OK` |
| `tests.test_phase19_5_4_workspace_executions_ui` | 0 | `Ran 5 tests in 5.815s` \| `OK` |
| `tests.test_phase19_5_10_workspace_operation_ui` | 0 | `Ran 7 tests in 8.158s` \| `OK` |
| `tests.test_cli` | 0 | `Ran 8 tests in 0.444s` \| `OK` |
| `tests.test_phase19_5_3_execution_cli` | 0 | `Ran 9 tests in 2.200s` \| `OK` |
| `tests.test_phase16_public_api` | 0 | `Ran 16 tests in 2.593s` \| `OK` |
| `tests.test_phase16_sdk` | 0 | `Ran 24 tests in 1.083s` \| `OK` |
| `tests.test_phase19_1_groq` | 0 | `Ran 24 tests in 0.005s` \| `OK` |
| `tests.test_phase19_2_provider_infra` | 0 | `Ran 15 tests in 0.513s` \| `OK` |
| `tests.test_phase19_3_provider_security` | 0 | `Ran 10 tests in 1.799s` \| `OK` |
| `tests.test_phase9_1` | 0 | `Ran 19 tests in 3.752s` \| `OK` |
| `tests.test_phase18_ops` | 0 | `Ran 5 tests in 0.198s` \| `OK` |
| `tests.test_phase12_migration_integrity` | 0 | `Ran 2 tests in 0.532s` \| `OK` |
| `tests.test_phase19_5_12_migration_recovery` | 0 | `Ran 7 tests in 7.506s` \| `OK` |
| `tests.test_phase19_5_17_execution_key_times` | 0 | `Ran 6 tests in 4.162s` \| `OK` |
| `tests.test_sandbox` | 0 | `Ran 78 tests in 0.075s` \| `OK (skipped=25)` |
| `tests.test_sandbox_policy` | 0 | `Ran 17 tests in 0.001s` \| `OK` |
