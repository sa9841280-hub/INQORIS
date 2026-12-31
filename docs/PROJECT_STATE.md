# INQORIS Project State

- Repository: INQORIS collaborative platform
- Branch: main
- Convention: the current code HEAD is the last commit that changed source, tests, scripts or configuration; any commits after it are documentation only and are named by short SHA and purpose.
- Current code HEAD: `c0d7057509b551f0d5aa707b484961792cd5f592` (Round 148 Workstreams 1-2: release checker required fields + server-verified desktop session; latest tag `v0.1.0rc9`)
- Documentation-only commits after current code HEAD `c0d7057509b551f0d5aa707b484961792cd5f592`: `fb97345` update code HEAD references to cec4ef2; `890bac5` record CI run ids
- Local ahead: `0` (`0` ahead, `0` behind `origin/main`)
- Round 142 CI run ids for `312e9e6399281546f0d4736c209ca2c91cfab86c`: tests `52586367479`, guards `52586367535`, install `52586367624` (all success).
- Round 143 CI run ids for `98d5e3da9c263f59380131b954566670520dc7da`: tests `52592523980`, guards `52592523725`, install `52592523796` (all success).
- Round 144 CI run ids for `ca984f4073d573862c9d772f33d02843e24c6954` (docs-only research untracking proposal): tests `52594894376`, guards `52594894422`, install `52594894410` (all success).
- Round 145 CI run ids for `14fe01c94bdfcabead695d24123967c6bf28a81e`: tests `52599031086`, guards `52599031155`, install `52599031270` (all success).
- Untracked files: `438` docs/research/example files preserved untouched, not committed (still local); `research/` has 365 untracked
- Active milestone: `0.1.0rc9` (latest tag; no new release this round)
- Version: `0.1.0rc9` (`pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py`, `README.md`)
- Schema version: `37` (latest migration: 37)
- Desktop edition is on main; portable package built from main.
- Free plan is the default: 5 API keys, 5 seats, 50 operations per month; Starter remains a configuration record with no live payment.
- Round 127 gates: clean-clone package PASS, browser E2E PASS, secret scan PASS, backup/restore PASS, private data gate PARTIAL (45 tracked research files), UI first-run fix PASS.
- Last full test suite: Round 170 (`CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`): `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`. See `docs/FINAL_REPORT_0.1.0.md`.
- Baseline assessment: [docs/BASELINE_ASSESSMENT_2026-12-26.md](BASELINE_ASSESSMENT_2026-12-26.md)
- E2E user journey: [docs/E2E_JOURNEY_2026-12-26.md](E2E_JOURNEY_2026-12-26.md) (`E2E_EXIT=0`, `UI_EXIT=0`)
- Release candidate paperwork (`0.1.0rc4`): [docs/RELEASE_NOTES_0.1.0rc4.md](RELEASE_NOTES_0.1.0rc4.md), [docs/RC_ARTIFACTS_0.1.0rc4.md](RC_ARTIFACTS_0.1.0rc4.md), [docs/RC_CHECKLIST_0.1.0rc1.md](RC_CHECKLIST_0.1.0rc1.md), and [docs/PUBLICATION_PLAN_0.1.0rc1.md](PUBLICATION_PLAN_0.1.0rc1.md).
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
  - Round 41 (`1909bf7`): hardened local secret storage (schema stays `32`). Hashed `background_jobs.lease_token` with SHA-256 in SQLite, kept raw lease token only in worker memory, verified with `hmac.compare_digest` in `_lease_matches()`, and hid `lease_token` from `_row()` (`None`). Added `redact_text()` / `redact_data()` in `src/chaosmind/collab/security.py` and applied across `logging_config.JsonFormatter`, `api.py` (generic 401/500 messages plus redacted `PlatformError`/reconciliation/retry/`WorkflowError`), `execution_lifecycle.py`, `operation_workflows.py`, and `jobs.py`; removed `traceback.print_exc()` from `federation_transport_server.py`. Added `secure_sqlite_path()` in `src/chaosmind/collab/db.py` (`0600` on SQLite DB/`-wal`/`-shm`, `0700` on parent data dir, silent `OSError` skip on unsupported platforms) called from `Database.__init__`, `Database.migrate`, `backup_sqlite`, and `restore_sqlite`. New `tests/test_phase19_5_29_secret_storage.py` (4 tests, covering lease hash + `compare_digest`, file/dir permissions, real HTTP access log + error response known-key absence, and redacted task/step/job failure records). Full suite `Ran 2021 tests in 498.726s`, `OK (skipped=56)`, exit `0` (`m_suite45.log`, deleted). Updated OPERATIONS (`## Secret storage`), RC checklist, and project state; nothing pushed or tagged, 428 untracked untouched.
  - Round 54 (`e244436`): sealed `user_mfa.secret`/`pending_secret` and HMAC `extension_trusted_signers.secret` at rest (`enc:v1:` Fernet via `EnvKeyManager`/`INQORIS_SECRET_MASTER_KEY`, `0600` per-DB `.secret_master.key` fallback when no env key is set; Ed25519 public keys stay unencrypted). Added idempotent `seal_existing_plaintext_secrets()` called from `Database.migrate()` (schema stays `32`). Updated 4 direct-plaintext assertions in `tests/test_phase19_5_26_mfa_totp.py` to assert sealed storage + round-trip decryption, and added `tests/test_phase19_5_30_sealed_secrets.py`. Updated `docs/OPERATIONS.md` (`## Secret storage`).
  - Round 55 (`a65276d`): removed custom stdlib Encrypt-then-MAC fallback (`_stdlib_etm_encrypt`, `_stdlib_etm_decrypt`, `SEALED_PREFIX_STDLIB`) from `src/chaosmind/collab/security.py`; sealing and unsealing now require `cryptography` (optional `crypto` extra) and raise a clear `PlatformError` (`secret_crypto_missing`, `500`) naming `cryptography` and `inqoris[crypto]` without storing anything. Changed/lost master keys fail loudly per request with `PlatformError` (`secret_unseal_error`, `500`), including re-raising from `extension_execution.py:_trusted_keys_map()`. Expanded `tests/test_phase19_5_30_sealed_secrets.py` to 5 tests (new `test_04` missing-crypto honest failure + `test_05` changed/lost key failure). Documented key-loss behavior in `docs/OPERATIONS.md` (`## Secret storage`).
  - Round 56 (`6856cf3`): turned `GET /api/v1/investigations/{id}/findings` (`list_findings`) into a real `200` capability synthesizing structured findings (`best_candidate`, `abstention`, `contradiction`, `tradeoff`, `limitation`) with `count` and `provenance` from the stored investigation record's `evidence_json` (schema stays `32`, viewer auth/scope enforced). `POST /evidence` and `POST /findings` remained `422 capability_unavailable`. Added `tests/test_phase19_5_31_investigation_findings.py` (4 tests), updated `tests/test_phase16_public_api.py`, and documented live vs unavailable routes in `docs/PUBLIC_API_REFERENCE.md`.
  - Round 58 (`e704940`): implemented durable manual evidence and finding storage using self-bootstrapping tables `investigation_manual_evidence` and `investigation_manual_findings` (schema stays `32`, zero version literals touched). `POST /api/v1/investigations/{id}/evidence` and `POST /api/v1/investigations/{id}/findings` now validate input (`400`), enforce auth (`401`), outsider hiding (`404`), and contributor role (`403`), write audit events, and return `201` with `source: "manual"`. `GET /evidence` exposes `manual_evidence` and `manual_evidence_count`; `GET /findings` merges run-synthesized (`source: "investigation_record"`) and manual (`source: "manual"`) entries with `count` and `manual_count`. Zero `capability_unavailable` routes remain. Updated `tests/test_phase16_public_api.py`, `tests/test_phase19_5_31_investigation_findings.py` (including restart persistence), and `docs/PUBLIC_API_REFERENCE.md`.
  - Round 60: added manual evidence and manual finding forms and lists (with `source` tags and explicit `401`/`403`/`422` error display) to `showInvestigation()` in `src/chaosmind/collab/static/app.js`, and fixed a pre-existing bug in `loadInvestigations()` calling `GET /api/projects/{id}/investigations` (`405`) instead of `GET /api/investigations?project={id}`. Added dependency-free CDP script `scripts/investigation_ui_check.mjs`. Clean-copy installed-wheel headless Chrome proof: all 7 checks `PASS` (sign-in, run-synthesized finding shown, add evidence, add manual finding, both persist after full reload with `manual` tag, zero JS console errors; `BROWSER_EXIT=0`). No new server-side endpoint or field added.
  - Round 64 (`3f1cb1a`, local, not pushed/tagged): replaced the server's in-memory `RateLimiter` wiring in `src/chaosmind/collab/server.py` with `SQLiteRateLimiter` (`src/chaosmind/collab/rate_limit.py`) backed by self-bootstrapping table `http_rate_limit_buckets` (schema stays `32`). Uses `time.time()` fixed-window bounds (`120` req / `60.0s`), `BEGIN IMMEDIATE` + atomic `INSERT ... ON CONFLICT(bucket_key) DO UPDATE ... RETURNING count`, expired-row sweep that never removes live buckets, hard `max_buckets=10_000` cap (rejects new keys with `429`), and fail-open with warning (class name only) on `sqlite3.Error` matching `login_attempts`. Kept in-memory `RateLimiter` for direct callers/tests. Added `tests/test_phase19_5_31_durable_rate_limit.py` (5 tests: cross-connection enforcement on one DB file, window reset/sweep, `429` status & headers, hard row bound, DB error fail-open); focused `56` tests passed; full suite `Ran 2035 tests in 515.099s`, `OK (skipped=56)`, exit `0`.
  - Round 65: pushed Round 64 (`3f1cb1a`, `f1ba5ef`) to `origin/main`; GitHub Actions Linux CI run `52095369065` passed on both `test (3.10)` and `test (3.12)` (`status: completed`, `conclusion: success`).
  - Round 67 (docs-only): pointed `README.md`, `CHANGELOG.md`, `docs/RC_ARTIFACTS_0.1.0rc4.md`, and `docs/PROJECT_STATE.md` at published pre-release `v0.1.0rc4` (`b023ba7`, CI run `52098201191` green on 3.10 and 3.12).
  - Round 68 (`b900bf1`): added `tests/test_phase19_5_32_rate_limit_os_processes.py` (1 stdlib test, `subprocess.Popen` spawning 2 real OS child processes with startup barrier against one SQLite file, `limit=4`, asserting exactly `4` allowed and `4` refused across `8` lines and `schema_version() == 32`). No production behavior changed (docstring note only in `src/chaosmind/collab/rate_limit.py`). Full suite `Ran 2036 tests in 493.408s`, `OK (skipped=56)`, exit `0`.
  - Round 74 (`455a94a`): added `tests/test_phase19_5_34_web_verify_email_ui.py` (3 stdlib guard tests asserting `index.html` verification notice/form/input/link ids, `app.js` real `/api/auth/register` and `/api/auth/email/verification/confirm` calls, and router checks for `/confirm` `400` on empty body and `/request` `401` without auth). Full suite `Ran 2039 tests in 494.759s`, `OK (skipped=56)`, exit `0`.
  - Round 85: added backup and restore CLI commands (`inqoris backup / restore`), added `tests/test_phase19_5_40_backup_restore.py` (5 tests); full suite `Ran 2061 tests in 622.244s`, `OK (skipped=56)`, exit `0`.  - Round 86: added `GET /api/v1/metrics` session-protected endpoint, added `tests/test_phase19_5_41_metrics.py` (4 tests); full suite `Ran 2065 tests in 698.615s`, `OK (skipped=56)`, exit `0`.
  - Round 87: bumped version to `0.1.0rc6`; prepared release notes and docs.
  - Round 88: added `inqoris init` and fixed doctor first-run reporting; added `tests/test_phase19_5_42_first_run.py` (5 tests).
  - Round 89: added signed-in `/status` page rendering `/api/metrics`; added `tests/test_phase19_5_43_status_page.py` (4 tests).
  - Round 90: proven SMTP transport over a local SMTP conversation; added `tests/smtp_harness.py` and `tests/test_phase19_5_44_smtp_transport.py` (5 tests); added Date/Message-ID headers.
  - Round 91: added `inqoris housekeeping`; added `tests/test_phase19_5_45_housekeeping.py` (6 tests).
  - Round 92: added scheduled housekeeping (`CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS`), `login_attempts` pruning, `tests/test_phase19_5_46_scheduled_housekeeping.py` (6 tests).
  - Round 93: version bump to 0.1.0rc7; release notes and artifacts docs.

  - Round 84: added full security response headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, strict CSP without `unsafe-inline`), added `CHAOSMIND_MAX_REQUEST_BYTES` request body limit (default 1 MiB, HTTP `413` over limit), added `tests/test_phase19_5_39_security_headers.py` (5 tests), updated `docs/OPERATIONS.md`; focused `22` neighbour tests passed, full suite `Ran 2056 tests in 536.012s`, `OK (skipped=56)`, exit `0`.
- Owner approvals outstanding: multi-host/Redis rate-limiter decision, external sandbox/live model/billing decisions.
- Known limitations: repo is public, 428 untracked docs/research files, SQLite-only database and secret store (no KMS/Vault; env-var master key `INQORIS_SECRET_MASTER_KEY` / `INQORIS_SECRET_KEY_V*`; fallback `0600` `.secret_master.key` sits beside the DB; best-effort `0600`/`0700` file/dir permissions), email verification uses a local outbox file by default or opt-in SMTP with no paid mail service, no delivery guarantee, and no live SMTP test (web UI verification notice and token form added in Round 73, `43d24b9`, guarded by `tests/test_phase19_5_34_web_verify_email_ui.py`), TOTP MFA and HMAC signer secrets are encrypted at rest (Round 54) but still without KMS/Vault, no SMS/hardware keys/self-service recovery, MFA UI browser-verified only in desktop headless Chrome, plain-HTTP main server (TLS via reverse proxy only), SQLite-backed HTTP rate limiter (shared across worker processes on one host using the same DB file; no Redis/multi-host backend; fails open with warning on `sqlite3.Error`), 56 skipped tests, no live external model verified, external workload execution disabled, no billing/monetisation code.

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

Round 94: added programmatic, revocable API keys (schema 33, api_keys table), CLI `inqoris apikey`, Bearer auth, scopes, rate limiting, audit. Tests `tests/test_phase19_5_47_api_keys.py`.
Round 96: web UI for API keys and HTTP routes.
Round 97: browser proof for API keys page; revoked keys marked in list.
Round 98: version bump to 0.1.0rc8; release notes and artifacts.
Round 99: security and release-readiness audit docs added.
Round 100: closed medium/low audit findings (JSON depth, doctor crypto, docs).
Round 101: version bump to 0.1.0rc9; release notes and artifacts.
Round 102: proved in-place upgrade from rc8 to rc9 with real data; downgrade not supported.
Round 103: operator drill from published rc9 wheel; backup restore into fresh install proven.
Round 104: release gate review from clean clone; verdict READY FOR 2 JANUARY.

## Round 106

- Schema version: 35 (migration 35: `leads` and `lead_submissions` tables).
- Paid plan definition lives in the `plans` table; see `docs/MONETISATION.md` and `docs/OPERATIONS.md` ("Plans and pricing").

## Round 108

- Enforced 5 seats per organisation and 100 operations per organisation per month, both configurable in the plan record; added usage endpoint and UI; served /favicon.ico as 204; browser proof PASS (console errors 0, HTTP 500s 0, screenshot C:/Users/austi/round108-browser.png).

## Round 109

- Added test-mode-only subscriptions: migration 36, CLI subscription commands, usage/API and signed-in page state; no live payment, card data or network calls.

First customer runbook: docs/FIRST_CUSTOMER_RUNBOOK.md
First run steps: docs/GETTING_STARTED.md#first-run

## Round 124

- Free plan is the default for a new install: 5 API keys, 5 seats, 50 operations per month.
- The old Starter plan still exists as a configuration record; no live payment is taken.

## Round 146

- Final verification and consolidated report for INQORIS-CRISP-PRODUCT-03 (Workstream 10).
- Full suite: 2256 tests run, 0 errors, 0 failures, 59 skipped.
- Security guards and release consistency check pass; 45 tracked `research/` files remain; 365 untracked `research/` files present.
- Desktop portable backend starts and stops without log errors; GUI teardown not verified.
- Installer: none (Inno Setup not installed); portable zip hash/size verified.
- Clean checkout: `inqoris --version` prints 0.1.0rc9; `inqoris doctor` reports not ready (database not initialised).
- Live payments: NOT AUTHORISED, test-mode only.
- Report: `docs/FINAL_VERIFICATION_CRISP_PRODUCT_03.md`.
- CI run ids: tests 52599031086, guards 52599031155, install 52599031270 (all success, from Round 145).
- CI run ids for `11f10b6a421fd4052f99a03b0d3fb76bea4aead7`: guards `52609499027` success, tests `52609499049` success, install `52609499080` success.
- CI run ids for `9bad64ab80a55394c80bd9a0fbe2db94a714a553`: guards `52612332938` success, tests `52612332861` success, install `52612332992` success.
- Round 148 CI run ids for `fb97345264865b82d0fe190c8b3aa2c991050a4f` (docs-only; code HEAD `c0d7057509b551f0d5aa707b484961792cd5f592`): tests `52661460513` success, guards `52661460527` success, install `52661460428` success.
- Round 147 CI run ids for `7e6e7614179bf68afcb743ffcc9a0971fa2bbe4e` (docs-only; code HEAD `10feec4f81cb3cd43a4ea27ed363e9631eeeaef7`): tests `52657057213` success, guards `52657057222` success, install `52657057172` success.
- CI run ids for `36433825a98f2dcd22d994487f141e24e02422e5`: guards `52614173626` success, tests `52614173677` success, install `52614173551` success.
- CI run ids for `a090a1e9f53428e814cd3a8cc6a10ff46e2d0467`: guards `52616030061` success, tests `52616030164` success, install `52616030106` success.
- Documentation-only commits after current code HEAD `c0d7057509b551f0d5aa707b484961792cd5f592`: `fb97345` update code HEAD references to cec4ef2; `890bac5` record CI run ids


## Round 147

- Workstream 1: single release evidence system.
- Manifest `docs/release_manifest.json` is now the authoritative machine-readable release evidence source.
- Added `scripts/check_release_consistency.py` checks for stale candidate commits, artifact hashes/sizes, paths, test totals, local-as-published, and published asset mismatches.
- Added maintainer command `scripts/update_release_manifest.py`.
- Added unit tests in `tests/test_release_consistency_checker.py` (10 tests) plus existing release consistency tests.
- Wired checker into `.github/workflows/tests.yml`.
- Fixed `docs/REVIEW_PACKAGE_0.1.0.md`, `site/download.html`, and historical doc references to match the manifest and real portable zip.
- Current code HEAD is `c0d7057509b551f0d5aa707b484961792cd5f592`.
- Full suite not rerun this round; checker and targeted tests pass.

## Round 149

- Part A: wired the desktop session token into the real product path. Launcher reads `desktop.session` after backend health and pushes the token into the page via pywebview `evaluate_js` as an in-memory value only; no URL, fragment, localStorage, sessionStorage, or cookie. `static/app.js` sends `X-Inqoris-Desktop-Session` on every API request and file download when that in-memory value exists. Rolling lifetime: successful validation refreshes `expires_at` to now + 300 seconds; absolute cap 8 hours from issue. Rotation supported by watcher that pushes a changed token. Redaction verified by test.
- Part B: visible Windows GUI lifecycle passed for 5 cycles in isolated data directories. Each cycle: window appeared, health answered, one real operation completed (exempt when switch on, normal accounting when off), window closed, backend exited, no orphan backend process, no stale `desktop.session`, lock released. Screenshots saved under `/tmp/inqoris-gui-test/cycleN/window.png`; peak backend memory about 46 MB.
- Switch `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS` remains off by default and is now genuinely wired.
- Current code HEAD is `c0d7057509b551f0d5aa707b484961792cd5f592`.
Installer: local-only, unsigned, no auto-updater, not published; size 16364845 bytes; SHA-256 9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a.

- Round 159: desktop window now opens at 1200x800 with 900x600 minimum; sign-in and workspace layouts fit 800x600 without horizontal clipping; panel loading/empty/error states with Retry; aria-labels and role="status"; tests/test_round159_states.js and tests/test_round159_aria.py added.

- Round 160: layout fits 800-1200px without overflow masking; min window size 800x600; StateViews module is used by app.js; measured evidence in docs/evidence/round160.

- Round 161: real pywebview window measurements pass at 1200, 1000, 900 and 800; widest element is HTML; fresh screenshots in docs/evidence/round161.

- Round 162: sign-in cards and tabs fit at all four sizes (non-fit count 0); widest element is HEADER.topbar; PrintWindow captures in docs/evidence/round162.

- Round 163: real input proof in [docs/evidence/round163](docs/evidence/round163); see [docs/DESKTOP_INPUT.md](docs/DESKTOP_INPUT.md).

- Round 169 (Workstream 11 Part A): final verification gates recorded in [docs/evidence/round169/FINAL_GATES.md](docs/evidence/round169/FINAL_GATES.md). Fixed `site/index.html` caption for `assets/screenshot-settings.png` (capture refreshed in round 167). Gates 1a, 4, 7, 9: PASS; Gates 1b, 3, 5, 6, 8: PASS WITH DOCUMENTED LIMITATIONS; Gate 2 full suite: `Ran 2333 tests in 1548.346s`, `FAILED (errors=1, skipped=59)` (PARTIAL; focused rerun of `test_phase19_5_39_security_headers` passed 5/5). Gate 10 CI for `b6bde95`: guards `52804701301` success, install `52804701407` success, tests `52804701313` success.

- Round 170: fixed A1 HTTP 413 `WinError 10053` in `src/chaosmind/collab/server.py` (bounded 64 KiB drain, `Connection: close`, `wfile.flush()`, `SHUT_WR`) with regression suite `tests/test_round170_413_connection.py` (3 tests including 30 consecutive requests). Fixed A2 `redact_data()` env-scan bottleneck in `src/chaosmind/collab/security.py` (`2.359 s -> 0.131 s` on 1,000 calls; side-by-side `benchmark.py` `11.519357 s` vs `f10e2b5` `14.595513 s`). Full suite: `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`. Wrote `docs/FINAL_REPORT_0.1.0.md` and `docs/CHATGPT_SUMMARY_0.1.0.md`; aligned `docs/REVIEW_PACKAGE_0.1.0.md`, `docs/release_manifest.json`, and `docs/PROJECT_STATE.md`.

- Round 172 (INQORIS-CRISP-DESIGN-01 Cycle 1): branch `feature/professional-workspace` created from `ad8ed35`; audit and visual baseline only, no UI restyle. 38 baseline screenshots (1366x768 and 1920x1080) in `docs/evidence/design01/before/` plus `CAPTURE_META.json`; script `scripts/round172_design_baseline.py`; audit in `docs/DESIGN_AUDIT_0.1.0.md`. Missing surfaces noted (no sidebar expanded/collapsed, no split workspace, no command palette). Real P0 found: `GET /api/settings` returns HTTP 500 `no such column: om.id` for an organization owner and `.settings-grid` overrides `[hidden]`. Next cycle: Cycle 2 design direction and shell.

- Round 173 (INQORIS-CRISP-DESIGN-01 Cycle 2, branch `feature/professional-workspace`): fixed the Settings 500 at its cause (`GET /api/settings` selected `om.id` / `om.organization_id` from `organization_members`; the table has composite key `(org_id, user_id)`; query now selects `om.user_id AS id` with `WHERE om.org_id = ?`; schema unchanged) with regression test `tests/test_round173_settings_org_owner.py` (4 tests, org owner returns 200 with members, no-org user 200, no password fields, `/settings` `index.html` shell). Fixed `cls` vs `class` in `renderDiagnosticsResult` and `.settings-grid` overriding `[hidden]` (global `.hidden { display:none !important }`). Added `tokens.css` (light/dark/system semantic tokens, spacing 4..64, radii, shadow, type scale, motion), rewrote `theme.js`, added `shell.js` (collapsible sidebar 260/56 px persisted, Ctrl/Cmd+B, right details panel open/resize/close, toast, modal) and `settingsView.js`; rewrote `styles.css` as a tokens-only component layer. `index.html` is now the shell (grouped sidebar with workspace switcher and New operation, top bar with breadcrumb/search/notifications/active operation indicator, main region, right details panel, auth screen separate) and Settings is an in-shell route (`/settings`, `/settings.html`, `/security` serve `index.html`); Security and API keys live inside `#view-settings` and the global Next step, Plan and Usage cards were moved from every view into Settings. `app.js` wires navigation, routing, top bar, project context, details panel and settings loading. Updated test expectations (not deleted): `tests/test_round164_settings_entry.py` (Settings is now `href="/settings" data-route="settings"` and `isSettingsRoute()` instead of a top tab button with `window.location.href = "/settings"`) and `tests/test_phase120_ui_shell.py` (token values are in `tokens.css`; `styles.css` imports it; token names `--color-bg:` etc.). Focused frontend tests pass. Evidence: 24 PNGs plus `CAPTURE_META.json` in `docs/evidence/design01/cycle2/` (home, project workspace, settings, settings plan and usage, sidebar expanded 260 px, sidebar collapsed 56 px at 1366x768 and 1920x1080 in dark and light; exact viewport, unique hashes, zero horizontal overflow, settings error hidden, real org owner values); script `scripts/round173_design_capture.py`. Design system in `docs/DESIGN_SYSTEM.md`. Next: Cycle 3 plain-language inputs and human-readable output, Cycle 4 restyle of remaining views, Cycle 5 command palette on Ctrl/Cmd+K.
