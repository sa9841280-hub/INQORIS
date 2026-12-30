# Review package for 0.1.0

Repository: https://github.com/sa9841280-hub/INQORIS
Tag: v0.1.0rc9 (pre-release published; stable 0.1.0 planned for 2027-01-02 and not released)
Candidate commit: c0d7057509b551f0d5aa707b484961792cd5f592 (Round 170 patches in `src/chaosmind/collab/server.py` and `src/chaosmind/collab/security.py` sit on top of `b6bde95`)
Release evidence: `docs/release_manifest.json` is authoritative for version, commit, artifact, test, and CI facts. Consolidated report: `docs/FINAL_REPORT_0.1.0.md`.

## Install and run

```
git clone https://github.com/sa9841280-hub/INQORIS.git
cd INQORIS
python -m venv .venv
.venv/Scripts/python -m pip install .
.venv/Scripts/inqoris init --db data.db
.venv/Scripts/inqoris serve --db data.db
```

## Tests (Round 170 full suite)

```
CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .
```

Result: `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`.

## Route table and security findings

See `docs/SECURITY_REVIEW_0.1.0.md`.

## Five highest-risk areas for independent review

1. Authorization and owner-only organization actions.
2. Session and API key token handling and revocation (including `X-Inqoris-Desktop-Session`).
3. File upload and storage limits (including HTTP 413 bounded drain added in Round 170).
4. Backup and restore integrity (schema 37 row-match verified in Round 169 Gate 4).
5. Rate limiting and request body limits (SQLite single-host rate limiter).

## Verdict table (Round 169 and Round 170 aligned)

| Area | Verdict | Notes |
| --- | --- | --- |
| A Python and web release candidate | PASS WITH DOCUMENTED LIMITATIONS | `0.1.0rc9` wheel (657939 bytes), sdist (865133 bytes), and `SHA256SUMS.txt` (190 bytes) published as GitHub pre-release. Full suite: `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`. Bare wheel venv lacks `cryptography`. |
| B Portable desktop preview | PASS WITH DOCUMENTED LIMITATIONS | Local-only, unsigned, not published (`INQORIS-0.1.0rc9-x64-portable.zip`, 17958898 bytes, SHA-256 `8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89`). Real pywebview lifecycle and session invalidation verified in Round 169 Gate 7. |
| C Windows installer | PASS WITH DOCUMENTED LIMITATIONS | Local-only, unsigned, no auto-updater, not published (`INQORIS-Setup-0.1.0rc9-x64.exe`, 16364845 bytes, SHA-256 `9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a`). Not published because there is no code-signing certificate and the owner decision is pending. |
| D Website | PASS | 7 pages in `site/` local only (not hosted, no analytics, no tracking, no external fonts or scripts). All local links resolve, all 5 copied image hashes match committed `HEAD`, no stale version strings, settings caption updated in Round 169. |
| E Release readiness for 2027-01-02 | PASS WITH DOCUMENTED LIMITATIONS | Conditional on CHAPPT independent review and pending owner decisions. Not commercial-ready; live payments are test-mode only and not authorized. |

## Evidence summary

- Version: `0.1.0rc9` published as GitHub pre-release (`v0.1.0rc9`); stable `0.1.0` planned for 2 January 2027 and not released.
- Full suite (Round 170): `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`.
- Security subset (Round 169 Gate 5): `Ran 313 tests in 91.826s`, `OK (skipped=29)`. HTTP 413 regression tests (Round 170): `17` tests `OK`, including 30 consecutive over-limit requests.
- Desktop lifecycle (Round 169 Gate 7): real window launched, real-input sign-in and execution `6c2fc49c-77d9-4bf7-881f-54e56d97ba1c` succeeded, clean close with zero orphan backend, relaunch invalidated prior desktop session token, zero token leaks in URL, storage, cookie, or logs.
- Performance (Round 170 A2): `redact_data()` hoisted `_known_secret_values()` once per call (`2.359 s -> 0.131 s` on 1,000 calls, 18x faster). Same-machine `scripts/benchmark.py --runs 3 --bulk-count 1000`: Round 170 `11.519357 s` vs baseline commit `f10e2b5` `14.595513 s` (-21%); historical `docs/PERFORMANCE_BASELINE.md` snapshot was `6.017142 s`. Structural costs remaining: 11,053 per-step SQLite commits and `software_debugging/adapter.py:_compute_static`.
- Migration and recovery (Round 169 Gate 4): schema 37 backup and restore returned identical `workflow.execution` rows (`ROWS_MATCH= True`).
- Research preservation (Round 167): 410 working-tree files copied to two private folders with 0 mismatches; 8 Class D/E paths untracked and gitignored; 37 files remain tracked.
- Published release assets: `inqoris-0.1.0rc9-py3-none-any.whl` (657939 bytes, SHA-256 `9b21e0e316dcbece39ada1b895685776829eaf2ffa6430799c96924b26fd3910`), `inqoris-0.1.0rc9.tar.gz` (865133 bytes, SHA-256 `dda4520924caa3b794dc5daeaad51067c342276b9d21285bca042ba316c31af1`), `SHA256SUMS.txt` (190 bytes, SHA-256 `30fedc09929b07896d35403cabfca9643df4ba138fc55c54daccd6415c3f3745`).
- Local-only unsigned artifacts (not published): `INQORIS-0.1.0rc9-x64-portable.zip` (17958898 bytes, SHA-256 `8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89`) and `INQORIS-Setup-0.1.0rc9-x64.exe` (16364845 bytes, SHA-256 `9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a`).

## Remaining owner decisions

1. Whether to untrack any Class C research files (37 files currently tracked; 2 private copies exist).
2. Whether to activate `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS` (off by default, wired to server-verified desktop session).
3. Whether and where to host the website (Freebuff Sites commercial-use and bandwidth terms remain open questions).
4. Code-signing certificate and publication decision for the Windows installer and portable zip.
5. Whether to authorize live payments (currently test-mode only; not authorized).
