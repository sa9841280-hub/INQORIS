# Round 169 final verification gates (Workstream 11 Part A)

Date: 2026-12-30  
Branch: `main`  
Tested commit before Round 169 doc/caption commit: `826e41173853e6f59033944b59841f6b1989a2d8`

Pre-gate website fix (included in this commit):
- `site/index.html` caption for `assets/screenshot-settings.png` changed from `(round 166 capture)` to `(capture refreshed in round 167)`.
- `site/docs.html` updated to note `(settings capture refreshed in round 167)`.
- Verified the other four screenshot captions against `git log`:
  - `docs/evidence/round162/signin-1200x800.png`: `31d6070` (Round 162) — caption accurate.
  - `docs/evidence/round162/workspace-1200x800.png`: `31d6070` (Round 162) — caption accurate.
  - `docs/evidence/round166/action-tab-a-selected.png`: `3975e3f` (Round 166) — caption accurate.
  - `docs/evidence/round166/action-tab-a-detail.png`: `3975e3f` (Round 166) — caption accurate.
  - `docs/evidence/round166/action-concurrency-setting.png`: `e8699b7` (Round 167) — caption fixed.

## Gate table

| # | Gate | Command | Real output line(s) | Verdict |
| --- | --- | --- | --- | --- |
| 1a | Consistency on `main` | `python scripts/check_release_consistency.py` | `OK: release evidence is consistent (INQORIS-0.1.0rc9-x64-portable.zip, 17958898 bytes, 8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89)` (`GATE1A_EXIT=0`) | PASS |
| 1b | Consistency in clean clone (`--allow-missing-local-artifacts`) | `python scripts/check_release_consistency.py --allow-missing-local-artifacts` (in fresh clone at `826e41173853e6f59033944b59841f6b1989a2d8`) | `WARNING: local artifact not present, on-disk check skipped: dist/INQORIS-0.1.0rc9-x64-portable.zip`; `WARNING: local artifact not present, on-disk check skipped: dist/INQORIS-Setup-0.1.0rc9-x64.exe`; `OK: release evidence is consistent (INQORIS-0.1.0rc9-x64-portable.zip, 17958898 bytes, 8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89)` (`GATE1B_EXIT=0`) | PASS WITH DOCUMENTED LIMITATIONS |
| 2 | Full local suite | `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .` | `Ran 2333 tests in 1548.346s` / `FAILED (errors=1, skipped=59)` / `FULL_SUITE_EXIT=1`. Single error: `test_04_body_over_limit_returns_413 (tests.test_phase19_5_39_security_headers.SecurityHeadersTests.test_04_body_over_limit_returns_413)` raised `ConnectionAbortedError: [WinError 10053]`. Focused rerun (`python -m unittest tests.test_phase19_5_39_security_headers -v`): `Ran 5 tests in 7.838s`, `OK` (`RERUN_EXIT=0`). | PARTIAL |
| 3 | Clean clone wheel venv + help + doctor + real op | Fresh venv `pip install dist/inqoris-0.1.0rc9-py3-none-any.whl`; `inqoris --help`; `inqoris init --db ...`; `inqoris doctor --db ...`; `inqoris run-task --task dev-balanced-00` | `PIP_INSTALL_EXIT=0`; `HELP_EXIT=0 HELP_FIRST=usage: inqoris [-h] [--version]`; `INIT_EXIT=0`; `DOCTOR_EXIT=0` (`database: ok schema 37/37`, `secret backend: warn cryptography absent; using fallback`, `rate limiter: warn sqlite backend, single host only`, `sandbox: warn disabled`, `ready`); `RUNTASK_EXIT=0` (`eig_cost_aware ... diagnosis=h02 correct=True posterior_on_truth=0.926`). | PASS WITH DOCUMENTED LIMITATIONS |
| 4 | Migration and recovery (schema 37 backup/restore) | `Database.migrate()`, seed user/project, create+run `workflow.execution`, `backup_sqlite()`, `restore_sqlite()`, read back from restored DB | `SCHEMA_BEFORE= 37 SCHEMA_AFTER= 37`; `EXEC_STATUS= succeeded`; `ROWS_BEFORE= [('9d80f867-7d7d-48c9-b350-d7183dbcf899', 'workflow.execution', 'succeeded')]`; `ROWS_AFTER= [('9d80f867-7d7d-48c9-b350-d7183dbcf899', 'workflow.execution', 'succeeded')]`; `ROWS_MATCH= True` (`GATE4_EXIT=0`). | PASS |
| 5 | Security gate (auth/security tests + desktop session token check) | 21 security/auth test modules (`unittest`) plus Gate 7 live URL/storage/cookie/log token checks | `Ran 313 tests in 91.826s` / `OK (skipped=29)` (`GATE5_TESTS_EXIT=0`). Live window check: `token_in_url=false`, `token_in_storage_or_cookie=false`, `tok1_in_log=false`, `tok2_in_log=false`. | PASS WITH DOCUMENTED LIMITATIONS |
| 6 | Performance gate vs Round 112 baseline | `python scripts/benchmark.py --runs 3 --bulk-count 1000` | See comparison table below. `doctor` returned `ready` on all 3 runs (`secret backend: ok cryptography present`). | PASS WITH DOCUMENTED LIMITATIONS |
| 7 | Desktop GUI lifecycle + session invalidation | Real pywebview window (isolated `LOCALAPPDATA`, `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS=1`, plan limit `1`/month): cycle 1 real-input sign-in + start run + `WM_CLOSE`; cycle 2 relaunch, test `tok2` then `tok1` | Cycle 1: `signed_in=true`, `ui_run_message='Started run 6c2fc49c-77d9-4bf7-881f-54e56d97ba1c.'`, `succeeded`, `launcher_exit_code=0`, `session_file_removed_after_close=true`, `lock_file_removed_after_close=true`, `backend_orphan_alive=false`. Cycle 2: `token_changed_after_restart=true`, `new_token_http_status=201` (exempt, kept `used=0`), `old_token_http_status=201` (not exempt, consumed slot `1/1`), `old_token_second_http_status=400` (`operation limit reached for this plan (1 per month); current usage 1`), `tok1_in_log=false`, `tok2_in_log=false`, `launcher_exit_code=0`, `backend_orphan_alive=false`. | PASS |
| 8 | Installer check | `git status --short -- installer/inqoris.iss`; SHA-256 & size of `dist/INQORIS-Setup-0.1.0rc9-x64.exe`; GitHub release assets query | `ISS_STATUS=[]`; `EXE_SIZE=16364845 EXE_SHA256=9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a`; `GITHUB_ASSETS: ['inqoris-0.1.0rc9-py3-none-any.whl', 'inqoris-0.1.0rc9.tar.gz', 'SHA256SUMS.txt']`; `INSTALLER_PUBLISHED: False`. | PASS WITH DOCUMENTED LIMITATIONS |
| 9 | Website and evidence | Hash compare 5 `site/assets/*.png` vs `HEAD`, parse local links, scan version strings, verify caption fix, run `check_release_consistency.py` | `ALL_HASHES_MATCH= True`; `LOCAL_BROKEN= []`; `VERSIONS= {'docs.html': ['0.1.0', '0.1.0rc9'], 'download.html': ['0.1.0', '0.1.0rc9'], 'feedback.html': ['0.1.0', '0.1.0rc9'], 'index.html': ['0.1.0', '0.1.0rc9'], 'install.html': ['0.1.0', '0.1.0rc9'], 'privacy.html': ['0.1.0rc9'], 'security.html': ['0.1.0', '0.1.0rc9']}`; `SETTINGS_CAPTION_CHECK= True`; `GATE9_CHECKER_EXIT=0`. | PASS |
| 10 | CI | `gh run list --commit <pushed_sha>` after push | Not yet run at commit creation time; recorded in the Round 169 reply for the exact pushed commit. | NOT VERIFIED |

## Gate 6 comparison: Round 169 vs Round 112 (`docs/PERFORMANCE_BASELINE.md`)

Machine: Windows 11 AMD64, Python 3.12.10, 16 logical CPUs, 25,383,882,752 bytes total RAM (~23.6 GiB).

| Measurement | Round 112 middle | Round 169 middle (range min to max) | Note |
| --- | ---: | ---: | --- |
| Open database and service | 0.336966 s | 0.382008 s (0.381245 to 0.465263) | +13% |
| Single simple operation end to end | 0.005797 s | 0.006824 s (0.005674 to 0.014459) | +18% |
| Write 1,000 operations | 6.017142 s | 10.444437 s (10.083103 to 12.305539) | ~1.74x slower |
| Read 1,000 operations | 0.023546 s | 0.028733 s (0.027780 to 0.040896) | +22% |
| Write plus read 1,000 operations | 6.040688 s | 10.485332 s (10.111836 to 12.333319) | ~1.74x slower |
| Database file size after 1,000 ops | 8,114,176 bytes | 8,130,560 bytes (8,126,464 to 8,142,848) | +0.2% |
| `inqoris doctor` | 0.470299 s | 0.668467 s (0.657048 to 0.674798) | +42% |
| Peak memory of benchmark process | 57,589,760 bytes | 58,191,872 bytes | +1.0% |

Note: the slower bulk write time (10.44 s vs 6.02 s) is recorded as a documented limitation; this round did not profile or optimize it.

## Gate notes

- **Gate 1b**: used `--allow-missing-local-artifacts` because `dist/INQORIS-0.1.0rc9-x64-portable.zip` and `dist/INQORIS-Setup-0.1.0rc9-x64.exe` are gitignored and not present in a clean clone.
- **Gate 3**: installed the local wheel without `[crypto]`, so `doctor` printed `secret backend: warn cryptography absent; using fallback`.
- **Gate 5**: `29` tests skipped (sandbox/optional dependencies); the security boundary warnings from `doctor` remain documented limitations (`sandbox: warn disabled`, `rate limiter: warn sqlite backend, single host only`).
- **Gate 7**: in the first attempt (`task-127`) the test harness used a wrong selector (`#login-identifier`), and in a later attempt (`task-145`) the HTTP payload omitted `"domain"` and hit the `used >= limit` check before `quota_exempt` was evaluated. The final clean run (`task-180`, 17 s) used exact selectors and tested `tok2` before `tok1`; mathematically `tok2` kept `used=0` (exempt) while `tok1` consumed slot `1/1` (not exempt) and failed with `400` on its next call.
- **Gate 8**: installer is local only, unsigned, and not published because there is no code-signing certificate and the owner decision is pending.

## Not run and why

- **Dynamic fixture tests (`CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1`)**: not run; standard suite command sets `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`.
- **External live integrations (live SMTP, S3/object storage, PostgreSQL, live Groq/LLM backend, live payments, public TLS, Docker/Compose, KMS/Vault, multi-host rate limiter)**: not run; disabled, unconfigured, or not implemented.
- **Code signing and installer publication**: not run; no code-signing certificate and owner decision is pending.
- **Re-capturing `docs/evidence/round168/` PNGs after the one-line caption edit**: not run; the HTML/link/hash check passed on `site/index.html` and `site/docs.html` without regenerating Round 168 images.
- **Consolidated final report and `docs/REVIEW_PACKAGE_0.1.0.md` verdict updates**: explicitly out of scope for this round.
- **CI runs for the pushed Round 169 commit**: cannot exist inside the commit itself; checked after push via `gh` and reported in the Round 169 reply.
