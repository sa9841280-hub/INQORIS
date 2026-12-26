# INQORIS Project State

- Repository: INQORIS collaborative platform
- Branch: main
- Current code HEAD: `97e685a` (`origin/main`: `f706bc52fb228e4b371fdccfa58257ee1f7e9f32`); Round 40 documentation commit sits on top of this code/test commit
- Local ahead: `99` commits at `97e685a` (`origin/main..HEAD`, 0 behind); the Round 40 docs commit adds one more local commit
- Untracked files: `428` docs/research files preserved untouched, not committed
- Active milestone: `0.1.0rc1` release-candidate preparation (target `2026-12-28`; public release `2027-01-02`)
- Version: `0.1.0rc1` (`pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py`, `README.md`)
- Schema version: `32` (latest migration: `phase 19.5.17 execution key time column types`)
- Last full test suite (Round 40 at `97e685a`, `2026-12-26`, `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, `PYTHONPATH=src`, `C:\Program Files\Git\usr\bin` on `PATH`): `Ran 2017 tests in 485.748s`, `OK (skipped=56)`, exit `0`
- Baseline assessment: [docs/BASELINE_ASSESSMENT_2026-12-26.md](BASELINE_ASSESSMENT_2026-12-26.md)
- E2E user journey: [docs/E2E_JOURNEY_2026-12-26.md](E2E_JOURNEY_2026-12-26.md) (`E2E_EXIT=0`, `UI_EXIT=0`)
- Release candidate paperwork (`0.1.0rc1`, target `2026-12-28`): [docs/RELEASE_NOTES_0.1.0rc1.md](RELEASE_NOTES_0.1.0rc1.md), [docs/RC_CHECKLIST_0.1.0rc1.md](RC_CHECKLIST_0.1.0rc1.md), and [docs/PUBLICATION_PLAN_0.1.0rc1.md](PUBLICATION_PLAN_0.1.0rc1.md).
- Round log (Rounds 16b–22):
  - Round 16b (`5f72581`, `7a25d90`): migration 32 rebuilds `workflow_execution_keys` to `REAL NOT NULL` time columns atomically with `schema_migrations`; schema version bumped to 32 across tests and docs (`Ran 1959 tests`, `OK (skipped=56)`).
  - Round 17 (`987144c`): aligned `workflow_execution._ensure_table` with migration 32 and added schema-agreement test (`Ran 1960 tests`, `OK (skipped=56)`).
  - Round 18 (`f06d7bd`): added verified baseline assessment (`docs/BASELINE_ASSESSMENT_2026-12-26.md`: 16 IMPLEMENTED, 5 TESTED, 1 NOT VERIFIED, 3 BLOCKED).
  - Round 19 (`0f34f5b`): replaced the three `501 not_implemented` investigation route stubs with auth/scope checks (`401`/`404`/`403`) and `422 capability_unavailable` (`UNIMPLEMENTED_OPERATIONS = {}`; `Ran 1963 tests`, `OK (skipped=56)`).
  - Round 20 (`0dcfa3b`): bounded `RateLimiter._buckets` (`OrderedDict`, idle sweep, `max_buckets=10_000`, thread-safe lock, `time.monotonic`; `Ran 1968 tests`, `OK (skipped=56)`).
  - Round 21 (`cd2d559`): added structured JSON HTTP access logging on `chaosmind.access` (`CHAOSMIND_ACCESS_LOG`) and `## TLS and reverse proxy` guidance in `docs/OPERATIONS.md` (`Ran 1973 tests`, `OK (skipped=56)`).
  - Round 22 (`6032b9b`): added `scripts/e2e_journey.py`, ran it (`E2E_EXIT=0`, real `workflow.code.review` finding + Markdown report) and `scripts/ui_check.mjs` (`UI_EXIT=0`), fixed an access-log test race with `threading.Event` (`Ran 1973 tests in 457.879s`, `OK (skipped=56)`).
  - Round 35 (`7a79c1c`): clean-copy browser verification from the installed wheel with real headless Chrome; fixed three UI defects (Start a run sent `request: {}`; created executions stayed `queued` with no run action; results/reports were not visible in the UI); added `tests/test_phase19_5_24_execution_report_ui.py`; `UI_EXIT=0`, `BROWSER_PATH_EXIT=0`; full suite `Ran 1996 tests in 469.153s`, `OK (skipped=56)`, exit `0` (`docs/CLEAN_COPY_VERIFICATION_2026-12-27.md#browser-verification`).
  - Round 36 (docs-only): refreshed RC checklist, release notes, and project state for `7a79c1c` (91 ahead, schema 32, version `0.1.0rc1`, 1996 tests with 56 skips); added `docs/PUBLICATION_PLAN_0.1.0rc1.md` with unpublished tag/push commands, 91-commit summary, 899 tracked files, 428 untracked files staying out (`research/` 365, `docs/` 63), gates, and owner approvals; no code or test changes.
  - Round 37 (`c6ea3bf`): clean-copy installed-wheel browser verification from `git archive HEAD` with real headless Chrome over CDP; all 7 workspace areas PASS (login/logout + wrong password, password reset via operator token in UI, login lockout + recovery after window, organizations + member add, notifications, AI Assist no-live-provider message, all 16 tabs with zero JS console errors). Fixed 2 UI defects: added `#reset-password-form` and handler (`POST /api/auth/reset-password`); AI Assist now shows `No live AI provider is configured. No AI answer was generated (model adapter unavailable).` instead of raw skipped JSON. Added `tests/test_phase19_5_25_workspace_auth_ai_ui.py` (2 tests); focused 48 tests passed; full suite `Ran 1998 tests in 481.084s`, `OK (skipped=56)`, exit `0` (`m_suite41.log`, deleted); RC checklist updated with 7 browser-area rows; nothing pushed or tagged, 428 untracked untouched.
  - Round 38 (`ab70647`): added standard-library RFC 6238 TOTP MFA to backend with tests; self-bootstrapping SQLite tables `user_mfa`, `mfa_recovery_codes`, `mfa_challenges` keep schema at `32` (no schema test literal edited). Endpoints `POST /api/v1/auth/mfa/enroll`, `/enroll/confirm`, `/verify`, `/disable`; 6-digit/30-second/SHA-1 TOTP with ±1 step drift and `hmac.compare_digest`; 10 single-use SHA-256 recovery codes shown once; single-use sign-in challenge with 5 wrong attempts; disable requires password plus code; password reset keeps the secret and clears in-flight challenges. New `tests/test_phase19_5_26_mfa_totp.py` (8 tests, focused `Ran 8 tests in 4.267s`, `OK`; focused auth/API set `Ran 108 tests in 35.213s`, `OK`). Full suite `Ran 2006 tests in 479.252s`, `OK (skipped=56)`, exit `0` (`m_suite42.log`, deleted). Updated OPERATIONS, RC checklist, release notes, and project state; TOTP secret stored as plain Base32 text in SQLite with no encryption/KMS/Vault; no SMS, hardware keys, or MFA UI; nothing pushed or tagged, 428 untracked untouched.
  - Round 39 (`2e1c9f2`): added workspace MFA UI with a Security tab (Enable two-factor, secret and otpauth URI as text, Confirm with 10 recovery codes shown once and save-now warning, Disable two-factor with password plus code) and two-step sign-in (switches on MFA challenge, wrong code keeps form, recovery-code option reaches `/mfa/verify`). All server values inserted as text; secrets cleared after use/sign-out; no secret logging; existing ids/messages preserved. New `tests/test_phase19_5_27_mfa_ui.py` (3 tests, focused `Ran 3 tests in 3.479s`, `OK`; focused UI/auth set `Ran 71 tests in 41.031s`, `OK`). Clean-copy installed-wheel browser pass from `git archive HEAD` with real headless Chrome over CDP and Node-computed TOTP: all 6 steps PASS (sign-in; enable with secret/URI + 10 recovery codes; code form with no session before verify; wrong code error then correct code; recovery code once; disable then password-only sign-in), zero console errors, no UI defect found (`BROWSER_EXIT=0`). Full suite `Ran 2009 tests in 477.616s`, `OK (skipped=56)`, exit `0` (`m_suite43.log`, deleted). Updated OPERATIONS, RC checklist, release notes, and project state; schema stays `32`, no schema literal edited; nothing pushed or tagged, 428 untracked untouched.
  - Round 40 (`97e685a`): added standard-library mail module (`src/chaosmind/collab/mail.py`) with outbox default transport (one JSON line per message to `<data-dir>/mail_outbox.jsonl`, fields `to`, `subject`, `body`, `timestamp`) and opt-in SMTP selected by `CHAOSMIND_MAIL_TRANSPORT=smtp` with `CHAOSMIND_MAIL_SMTP_HOST` and `CHAOSMIND_MAIL_SMTP_PORT` (never default, not tested against a live server). Added email verification tokens in on-demand `email_verification_tokens` table and `users.email_verified` column (schema stays `32`), 32-byte URL-safe token stored only as SHA-256 hash, single use, 900s TTL, 10000 row cap; endpoints `POST /api/v1/auth/email/verification/request` and `/confirm`; used/unknown/expired tokens return the same 400 message; account JSON now shows `email_verified`; sign-up/login unchanged and mail failure caught and reported honestly. New `tests/test_phase19_5_28_email_verification.py` (8 tests, focused `Ran 8 tests in 2.235s`, `OK`; focused auth/API set `Ran 59 tests in 27.781s`, `OK`). Full suite `Ran 2017 tests in 485.748s`, `OK (skipped=56)`, exit `0` (`m_suite44.log`, deleted). Updated OPERATIONS, RC checklist, release notes, and project state; no paid mail service, no delivery guarantee, SMTP not live-tested, no verification UI; nothing pushed or tagged, 428 untracked untouched.
- Owner approvals outstanding: push readiness audit for `origin/main`, shared cross-process rate limiter decision, external sandbox/live model/billing decisions.
- Known limitations: repo is public, 428 untracked docs/research files, SQLite-only database and secret store, email verification uses a local outbox file by default or opt-in SMTP with no paid mail service, no delivery guarantee, no live SMTP test, and no verification UI, TOTP MFA secret stored as plain Base32 text in SQLite with no encryption/KMS/Vault, no SMS/hardware keys/self-service recovery, MFA UI browser-verified only in desktop headless Chrome, plain-HTTP main server (TLS via reverse proxy only), per-process in-memory rate limiter, 56 skipped tests, no live external model verified, external workload execution disabled, no billing/monetisation code.

Status words: lifecycle API wired, HTTP run route synchronous, background worker is the asynchronous path, workflow.execution operation contract wired, executions CLI and web Executions section wired

The retry limit is now a single atomic limit in workflow_executions.attempt_count vs max_attempts, decided and written in one db.immediate_transaction(). No second limit disagrees. The workflow_execution_keys gate remains for its existing callers separate from the execution path.

Routes wired (all under new /api/executions prefix, not overloading /api/workflow-executions/*):
- POST /api/projects/(project)/executions: create execution (201 on success, 200 on duplicate key+request, 409 on different request with same key, 400 invalid request)
- POST /api/executions/(execution_id)/run: run execution (200 on success, 409 on lost race, 404 unknown)
- GET /api/executions/(execution_id): get execution (200, 404 unknown)
- GET /api/projects/(project)/executions?status=&limit=: list executions (200, 400 unknown status)
- POST /api/executions/(execution_id)/retry: retry execution (409 on status/limit refusal, 404 unknown)
- POST /api/projects/(project)/executions/reconcile: reconcile executions (reports stale running rows, returns count of rows changed)
- POST /api/projects/(project)/executions/recover: recover stale executions (returns count of rows changed)

Error mapping (once in one small helper):
- PlatformError and validation -> 400
- ConflictError -> 409
- not-found -> 404
- permission failure -> 403
- missing or bad token -> 401
- No raw traceback in any response. No new auth mechanism.

Runner contract proved:
- run_execution loads request_json and calls run_domain_workflow(domain, **request).
- request keys must be keyword names of run_domain_workflow: parts, seed, n_candidates, budget, tolerance, strategy.
- parts is a list of objects with id and optional title, description, depends_on, variable_names, objective_indexes. A parts entry with no id raises KeyError('id') in the planner and is recorded as a failed execution row.
- {} auto-splits by objectives and succeeds for domain software_debugging.
- A successful lifecycle run saves a problem_workflows row for the returned workflow_id.

Background execution worker (src/chaosmind/collab/execution_worker.py):
- Polls workflow_executions for queued rows, oldest first, optional project scope.
- Claims with claim_execution; a lost claim is skipped. Runs with run_execution (real run_domain_workflow). Heartbeats while a job runs.
- Job timeout records failed with failure_code="timeout" and message "execution exceeded job time limit of N seconds". Worker stays alive and takes the next job.
- Restart recovery calls recover_stale_executions once on start. A stale running row becomes unknown with reason "stale heartbeat"; unknown rows are never retried automatically. Failed rows are not retried automatically; retry stays a manual API call.
- stop() stops polling, lets running jobs finish or hit the limit, leaves no row running. SIGINT and SIGTERM use the same stop path.
- Config env vars: CHAOSMIND_WORKER_THREADS (default 2), CHAOSMIND_WORKER_POLL_INTERVAL (0.5), CHAOSMIND_WORKER_JOB_TIMEOUT (300), CHAOSMIND_WORKER_STALE_SECONDS (300), CHAOSMIND_WORKER_HEARTBEAT_INTERVAL (1.0), CHAOSMIND_WORKER_PROJECT (optional). DB path: CHAOSMIND_DB_PATH (default chaosmind_platform.db) or --db.
- Run: PYTHONPATH=src python -m chaosmind.collab.execution_worker --threads 2 --once [--project <id>]; CLI subcommand: python -m chaosmind.cli worker --once.
- Observability: one log line per state change on stderr with execution id, status, attempt, elapsed; stats() returns claimed, succeeded, failed, timed_out, skipped, recovered. The three outcome counters (succeeded, failed, timed_out) are read from the claimed rows when stats() is called, so a caller that sees a final row always sees that row counted; claimed, skipped and recovered stay in memory. A timed out row is a failed row with failure_code timeout.
- The HTTP run route is still synchronous; the worker is the asynchronous path. The route behaviour is unchanged.

Operation framework (src/chaosmind/collab/operations.py):
- Operation contract: name (string), validate(request) -> list of human readable error strings (empty list means valid), run(context, request) -> result dict.
- Registry: register(operation), get(name) (raises LookupError and lists known names), names() -> sorted list.
- Registered operation: workflow.execution. It wraps the existing run_domain_workflow(domain, **request) path.
- validate rejects: non-object request; request keys not in parts, seed, n_candidates, budget, tolerance, strategy; parts that is not a list; a part that is not an object; a part with no non-empty string id; seed, n_candidates, budget or tolerance that is not an integer (bool rejected); strategy that is not a string. {} is valid (runner auto-splits by objectives).
- run_execution resolves workflow.execution, validates the real path (runner is None) before any claim, records an invalid request as failed through the same failure fields (KeyError type, error message lists the validation errors, status compares-and-sets from queued/running so one caller wins and no row goes to running), and runs valid requests through operation.run. HTTP routes, status codes and error mapping are unchanged.
- Injected test runners (runner is not None) keep the direct legacy path and skip operation validation, so existing lifecycle and worker tests stay unchanged.
- Operation tests: tests/test_phase19_5_3_operations.py, 9 tests: registry lookup error and known names, names(), unknown key naming, bad parts and missing id, valid {} and parts, real run through operation, invalid request fails before runner, worker drains queued row, numeric and strategy type checks.

Phase 19.5.1 accepted: execution lifecycle service layer implemented, tested, not wired.
Phase 19.5.2: HTTP API for execution lifecycle wired, 20 API tests added. Routes use prefix /api/executions and /api/projects/(project)/executions. Phase 19.5.2 is wired and tested; the CLI executions group and the web Executions section now use it.
Phase 19.5.3: 13 end-to-end tests added in tests/test_phase19_5_3_execution_e2e.py; 8 worker tests added in tests/test_phase19_5_3_execution_worker.py; 9 operation tests added in tests/test_phase19_5_3_operations.py; 9 CLI tests added in tests/test_phase19_5_3_execution_cli.py. Suite: Ran 1847 tests in 349.123s, OK (skipped=56). Post-commit suite: Ran 1847 tests in 346.178s, OK (skipped=56).
Phase 19.5.4: 5 workspace Executions UI tests added in tests/test_phase19_5_4_workspace_executions_ui.py; the web page lists executions and retries failed rows.
