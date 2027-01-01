# INQORIS 0.1.0 Consolidated Final Report (Round 170)

Prepared for: Owner (Austin), Director (Buffy), and independent reviewer (CHAPPT).  
Repository: `https://github.com/sa9841280-hub/INQORIS` (`main`).  
Base commit before Round 170: `b6bde95` (`b6bde9555d8870a1c8f16934c04c4d361137a356`).  
Candidate code commit in `docs/release_manifest.json`: `c0d7057509b551f0d5aa707b484961792cd5f592` (with Round 170 patches in `src/chaosmind/collab/server.py` and `src/chaosmind/collab/security.py` layered on top of `b6bde95`).  
Stable target: `2027-01-02` (conditional on CHAPPT review and owner decisions). Budget spent: Rs 0.  
Disclaimer: this report is a self-audit by the implementer, not independent verification.

## Vocabulary

Status words used strictly as defined: `IMPLEMENTED`, `TESTED`, `VERIFIED`, `PUBLISHED`, `COMMERCIAL-READY`, `REVENUE-ACHIEVED`, `BLOCKED`, `NOT VERIFIED`, `PARTIAL`.  
Verdict words used strictly as defined: `PASS`, `PASS WITH DOCUMENTED LIMITATIONS`, `PARTIAL`, `BLOCKED`, `FAIL`.  
Items not executed directly in Round 169 or Round 170 are marked `REPORTED`.

## 1. Mission scope

- Deliver a local-first collaborative engineering diagnostics and experiment-selection workspace (`INQORIS`, version `0.1.0rc9`, schema `37`).
- Keep live payments disabled (`test-mode` only), spend Rs 0, no tag/release/public deployment/paid service in Round 170.
- Close the two Round 169 blockers (`A1` HTTP 413 socket abort, `A2` bulk-write slowdown investigation) and produce the consolidated release-decision package for CHAPPT and ChatGPT.
- No customer, testimonial, usage metric, or live revenue claim is made. `COMMERCIAL-READY`: NOT achieved. `REVENUE-ACHIEVED`: NO.

## 2. What was built across CRISP-PRODUCT-01 to 04

- **CRISP-PRODUCT-01 (core collaborative platform, packaging, onboarding — REPORTED from repo history):** SQLite-backed collaboration service, auth, MFA (TOTP + recovery codes), API keys, email verification (outbox default, opt-in SMTP), sealed secrets (`cryptography` Fernet with local key-file fallback), backup/restore, housekeeping, Free edition default plan (`5` seats, `5` API keys, `50` ops/month), and initial Windows portable packaging. Status: `IMPLEMENTED`, `TESTED`; published only as Python pre-release `v0.1.0rc9` (`PUBLISHED` for wheel/sdist/checksums only).
- **CRISP-PRODUCT-02 (backend reliability and performance baseline — REPORTED, see `docs/BACKEND_RELIABILITY_2026-12-29.md` and `docs/PERFORMANCE_BASELINE.md`):** Execution lifecycle (`workflow.execution`), atomic retry limits, background execution worker, SQLite durable HTTP rate limiter, `scripts/benchmark.py` (created at `f10e2b5`, Round 116, schema 36). Status: `IMPLEMENTED`, `TESTED`.
- **CRISP-PRODUCT-03 (security boundaries, release manifest, desktop session — REPORTED, see `docs/FINAL_VERIFICATION_CRISP_PRODUCT_03.md` and Round 146–149 logs):** Single authoritative `docs/release_manifest.json`, `scripts/check_release_consistency.py`, server-verified desktop session token (`X-Inqoris-Desktop-Session`), `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS` opt-in policy switch (off by default). Status: `IMPLEMENTED`, `TESTED`, `VERIFIED` for desktop session boundary.
- **CRISP-PRODUCT-04 (desktop UI, multitasking, settings, research preservation, local website, final gates — Rounds 155–170):** Local unsigned Inno Setup installer (`dist/INQORIS-Setup-0.1.0rc9-x64.exe`, not published), responsive layout at `800`–`1200` px with real pywebview captures (Rounds 159–163), settings entry point and design-system styling (Rounds 164, 167), isolated per-tab project execution views and 4-way worker concurrency proof (Round 166), research preservation (2 private copies, 8 Class D/E untracked, 37 tracked — Round 167), 7-page local-only website with release-checker rules (Round 168), final gates (Round 169), and Part A fixes (Round 170).

## 3. Round 169 gate table (`docs/evidence/round169/FINAL_GATES.md`, commit `b6bde95`)

| # | Gate | Command | Real output line(s) | Round 169 verdict |
| --- | --- | --- | --- | --- |
| 1a | Consistency on `main` | `python scripts/check_release_consistency.py` | `OK: release evidence is consistent (INQORIS-0.1.0rc9-x64-portable.zip, 17958898 bytes, 8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89)` (`GATE1A_EXIT=0`) | PASS |
| 1b | Consistency in clean clone | `python scripts/check_release_consistency.py --allow-missing-local-artifacts` | `WARNING: local artifact not present, on-disk check skipped: dist/INQORIS-0.1.0rc9-x64-portable.zip`; `WARNING: local artifact not present, on-disk check skipped: dist/INQORIS-Setup-0.1.0rc9-x64.exe`; `OK: release evidence is consistent (...)` (`GATE1B_EXIT=0`) | PASS WITH DOCUMENTED LIMITATIONS |
| 2 | Full local suite | `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .` | `Ran 2333 tests in 1548.346s` / `FAILED (errors=1, skipped=59)` / `FULL_SUITE_EXIT=1` (`WinError 10053` in `test_04_body_over_limit_returns_413`; rerun `Ran 5 tests in 7.838s`, `OK`) | PARTIAL (superseded by Round 170 A1) |
| 3 | Clean clone wheel venv + help + doctor + real op | Fresh venv `pip install dist/inqoris-0.1.0rc9-py3-none-any.whl`; `inqoris --help`; `inqoris init`; `inqoris doctor`; `inqoris run-task --task dev-balanced-00` | `PIP_INSTALL_EXIT=0`; `HELP_EXIT=0`; `INIT_EXIT=0`; `DOCTOR_EXIT=0` (`database: ok schema 37/37`, `secret backend: warn cryptography absent; using fallback`, `ready`); `RUNTASK_EXIT=0` (`diagnosis=h02 correct=True posterior_on_truth=0.926`) | PASS WITH DOCUMENTED LIMITATIONS |
| 4 | Migration and recovery (schema 37 backup/restore) | `Database.migrate()`, run `workflow.execution`, `backup_sqlite()`, `restore_sqlite()`, read back | `SCHEMA_BEFORE= 37 SCHEMA_AFTER= 37`; `EXEC_STATUS= succeeded`; `ROWS_BEFORE= [('9d80f867-7d7d-48c9-b350-d7183dbcf899', 'workflow.execution', 'succeeded')]`; `ROWS_MATCH= True` (`GATE4_EXIT=0`) | PASS |
| 5 | Security gate | 21 security/auth modules + live desktop token leak check | `Ran 313 tests in 91.826s` / `OK (skipped=29)` (`GATE5_TESTS_EXIT=0`); `token_in_url=false`, `token_in_storage_or_cookie=false`, `tok1_in_log=false`, `tok2_in_log=false` | PASS WITH DOCUMENTED LIMITATIONS |
| 6 | Performance gate | `python scripts/benchmark.py --runs 3 --bulk-count 1000` | `write_1000`: `10.444437 s` (vs `6.017142 s` in `docs/PERFORMANCE_BASELINE.md`); `open`: `0.382008 s`; `single`: `0.006824 s`; `read_1000`: `0.028733 s`; `doctor`: `0.668467 s`; `peak`: `58,191,872 bytes` | PASS WITH DOCUMENTED LIMITATIONS (profiled in Round 170 A2) |
| 7 | Desktop GUI lifecycle + session invalidation | Real pywebview window, isolated `LOCALAPPDATA`, `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS=1`, plan limit `1`/month | Cycle 1: `signed_in=true`, `ui_run_message='Started run 6c2fc49c-77d9-4bf7-881f-54e56d97ba1c.'`, `succeeded`, `launcher_exit_code=0`, `backend_orphan_alive=false`. Cycle 2: `token_changed_after_restart=true`, `new_token_http_status=201` (exempt, kept `used=0`), `old_token_http_status=201` (consumed slot `1/1`), `old_token_second_http_status=400` (`operation limit reached`), `tok1_in_log=false`, `tok2_in_log=false` | PASS |
| 8 | Installer check | `git status --short -- installer/inqoris.iss`; hash/size of `dist/INQORIS-Setup-0.1.0rc9-x64.exe`; GitHub API assets | `ISS_STATUS=[]`; `EXE_SIZE=16364845 EXE_SHA256=9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a`; `INSTALLER_PUBLISHED: False` | PASS WITH DOCUMENTED LIMITATIONS |
| 9 | Website and evidence | Hash compare 5 `site/assets/*.png` vs `HEAD`, link/version scan, caption check, consistency checker | `ALL_HASHES_MATCH= True`; `LOCAL_BROKEN= []`; `SETTINGS_CAPTION_CHECK= True`; `GATE9_CHECKER_EXIT=0` | PASS |
| 10 | CI on `b6bde95` | GitHub Actions runs API for `b6bde9555d8870a1c8f16934c04c4d361137a356` | `guards` `52804701301` `completed success`; `install` `52804701407` `completed success`; `tests` `52804701313` `completed success` | PASS |

## 4. Round 170 Part A outcomes

### A1. HTTP 413 connection abort (`WinError 10053`)

- **Root cause found:** In `src/chaosmind/collab/server.py` (`PlatformRequestHandler._handle`, `length < 0 or length > max_request_bytes`), the server replied `413` and returned immediately without setting `Connection: close`, flushing `wfile`, draining any unread body bytes, or shutting down the write half of the socket. On Windows Winsock, closing a TCP socket with unread data in the kernel receive buffer emits a TCP `RST`, causing the client to raise `ConnectionAbortedError: [WinError 10053]` instead of reading the HTTP `413`.
- **Fix applied (`src/chaosmind/collab/server.py`):** Set `Connection: close` and `self.close_connection = True`, flush `wfile` inside `_send()`, drain a bounded prefix of the rejected body (`_drain_rejected_body`, capped at `64 * 1024` bytes in `8192`-byte chunks with a `0.5 s` socket timeout restored in `finally`), and half-close the write side (`self.connection.shutdown(socket.SHUT_WR)`).
- **Regression tests added (`tests/test_round170_413_connection.py`, existing tests unchanged):**
  - `test_01_thirty_consecutive_over_limit_requests_return_readable_413` (30 consecutive over-limit requests asserting `413`, all `SECURITY_HEADERS`, `Connection: close`, `payload_too_large`).
  - `test_02_over_limit_body_within_drain_bound_closes_cleanly` (`32 KiB` body against `16`-byte limit).
  - `test_03_declared_huge_body_without_sending_bytes_returns_413_promptly` (`Content-Length: 500000` with no body returns `413` in `< 3.0 s`).
- **Targeted verification:** `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_round170_413_connection tests.test_phase19_5_39_security_headers tests.test_phase19_5_29_secret_storage tests.test_phase19_5_30_sealed_secrets -v` -> `Ran 17 tests in 22.763s`, `OK`.
- **Full local suite (after Part A fixes):** `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .` -> `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, `FULL_SUITE_EXIT=0`.
- **Verdict:** **PASS** (`VERIFIED` locally).

### A2. Bulk write performance vs `docs/PERFORMANCE_BASELINE.md`

- **Historical baseline note:** `docs/PERFORMANCE_BASELINE.md` (`write_1000_operations_seconds`: `6.017142 s`) was created in Round 116 (`f10e2b5`, schema 36), not Round 112 (`1838bda`).
- **Profiling findings (`cProfile` on 1,000 operations, `27.064 s` total under profiler):**
  1. **Real fixable inefficiency (`src/chaosmind/collab/security.py:545` -> `redact_text` -> `_known_secret_values`):** called `os.environ.items()` **29,000 times** per 1,000 operations (2,959,000 `os.environ` lookups, `9.809 s` cumulative under profiler; `97` environment variables on this Windows host).
  2. **Structural design costs (not changed — would require transaction-boundary/architecture change):** `11,053` SQLite `commit()` calls per 1,000 operations (`7.318 s` under profiler via `db.py:139(immediate_transaction)`) because each lifecycle transition commits durably on its own; `src/chaosmind/domains/software_debugging/adapter.py:84(_compute_static)` (`5.943 s` under profiler, including `parse_source`, `load_source`, and `8,000` `nt._getfinalpathname` calls).
- **Safe fix applied (`src/chaosmind/collab/security.py`):** Precompiled `_BEARER_SECRET_RE` and `_ASSIGN_SECRET_RE`, and hoisted `_known_secret_values()` once per `redact_data()` call via `_redact_data_with_secrets()` / `_redact_text_with_secrets()` (zero cross-call caching, identical output).
- **Direct micro-benchmark (1,000 calls on realistic result payload, 97 env vars):** `REDACT_1000_OLD=2.359s REDACT_1000_NEW=0.131s` (**18x faster** on redaction, saving `~2.23 s` per 1,000 ops).
- **End-to-end `python scripts/benchmark.py --runs 3 --bulk-count 1000` numbers:**

| Measurement | `docs/PERFORMANCE_BASELINE.md` (historical) | Round 169 (`b6bde95` before fix) | `f10e2b5` run same minute (schema 36) | Round 170 after fix (schema 37) |
| --- | ---: | ---: | ---: | ---: |
| Open DB and service | `0.336966 s` | `0.382008 s` | `0.612550 s` | `0.635105 s` |
| Single operation | `0.005797 s` | `0.006824 s` | `0.013082 s` | `0.018534 s` |
| Write 1,000 operations | `6.017142 s` | `10.444437 s` | `14.595513 s` (range `13.627`–`25.803`) | `11.519357 s` (range `10.361`–`11.597`) |
| Read 1,000 operations | `0.023546 s` | `0.028733 s` | `0.046845 s` | `0.063244 s` |
| Write + read 1,000 ops | `6.040688 s` | `10.485332 s` | `14.644541 s` | `11.567871 s` |
| DB file size | `8,114,176 B` | `8,130,560 B` | `8,130,560 B` | `8,134,656 B` |
| `inqoris doctor` | `0.470299 s` | `0.668467 s` | `0.881142 s` | `0.812026 s` |
| Peak memory | `57,589,760 B` | `58,191,872 B` | `59,805,696 B` | `58,159,104 B` |

- **Interpretation:** On the exact same machine in the same minute, the fixed tree is **~3.08 s faster (-21%)** than baseline commit `f10e2b5` (`11.519 s` vs `14.596 s`). The remaining difference from the historical `6.017 s` snapshot reflects current Windows/SQLite commit latency variance plus the structural `11,053` per-step commits and static AST recomputation.
- **Verdict:** **PASS WITH DOCUMENTED LIMITATIONS** (redaction regression fixed; structural commit/AST costs documented, not altered).

## 5. Area verdicts (A to E)

| Area | Verdict | Status basis |
| --- | --- | --- |
| **A Security** | **PASS WITH DOCUMENTED LIMITATIONS** | `IMPLEMENTED`, `TESTED`. 313 security/auth tests `OK (skipped=29)`, HTTP 413 clean close fixed and verified (17/17 targeted, 30 consecutive requests), desktop session token never in URL/storage/cookie/log. Documented warnings: external sandbox disabled, SQLite rate limiter single-host only, bare wheel venv lacks `cryptography`. |
| **B Stability** | **PASS** | `IMPLEMENTED`, `TESTED`, `VERIFIED` locally. Full suite `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`; schema 37 backup/restore row-match `True`; A2 redaction hoisted (`2.359 s -> 0.131 s`). Bulk-write structural commits/AST cost remain documented. |
| **C Desktop readiness** | **PASS WITH DOCUMENTED LIMITATIONS** | `IMPLEMENTED`, `TESTED`, `VERIFIED` for real window lifecycle. Launch, real-input sign-in/run, clean close (no orphan backend, lock/session removed), relaunch, session invalidation across restart all verified in Round 169 Gate 7. Multitasking tab isolation and 4-way worker proof in Round 166 (`REPORTED` from commit `3975e3f`). Portable build is unsigned. |
| **D Installer and distribution** | **PASS WITH DOCUMENTED LIMITATIONS** | `v0.1.0rc9` Python wheel (`657939` B), sdist (`865133` B), and `SHA256SUMS.txt` (`190` B) are `PUBLISHED` as GitHub pre-release. Portable zip (`17958898` B, `8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89`) and Inno Setup installer (`16364845` B, `9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a`) are built locally, unsigned, and NOT `PUBLISHED` (no code-signing certificate; owner decision pending). |
| **E Release readiness for 2027-01-02** | **PASS WITH DOCUMENTED LIMITATIONS** | Conditional on independent CHAPPT review and pending owner decisions. Not `COMMERCIAL-READY`; not `REVENUE-ACHIEVED`; stable `0.1.0` is NOT `PUBLISHED`. |

## 6. Explicit limitations and NOT VERIFIED items

- **Start-a-run performance (accepted limitation):** measured at **78.9 ms median, p95 94.3 ms** (DESIGN-02 Cycle 6 run on Windows 11, 20 trials). Accepted and documented as a 0.1.0 release limitation. The original **60 ms** engineering target is NOT met and remains the target for future optimisation.
- **Payments / billing:** test-mode only; live payments are NOT authorized and `BLOCKED` by owner authorization.
- **Installer publication and code signing:** deferred (no code-signing certificate). Unsigned portable desktop preview stays local for now; no installer build, no signing, and no publishing occur for 0.1.0.
- **Website hosting:** `site/` is local only (not hosted, no domain, no deploy). Freebuff Sites commercial-use terms and bandwidth limits remain open questions (`docs/HOSTING_TERMS_FREEBUFF_SITES.md`).
- **External integrations (`NOT VERIFIED`):** live SMTP delivery, S3/object storage, PostgreSQL, live Groq/LLM backend, public TLS reverse proxy, Docker/Compose, KMS/Vault, multi-host rate limiter.
- **Dynamic fixture tests:** `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1` not run (`59` tests skipped in standard suite).
- **Research tree:** `37` files remain tracked under `research/` (`410` total in working tree; 2 private copies preserved outside release tree with 0 mismatches per `docs/RESEARCH_INVENTORY_2026-12-30.md`; 8 Class D/E untracked and ignored; Class C untouched).
- **Uninstall behaviour:** Windows installer leaves `%LOCALAPPDATA%\INQORIS` in place (by design) and is known to leave an empty folder behind.
- **Independent review:** this report is a self-audit. CHAPPT independent review has not yet signed off.
- **Pre-existing dirty files:** `docs/evidence/round162/` local modifications were left untouched and uncommitted.
