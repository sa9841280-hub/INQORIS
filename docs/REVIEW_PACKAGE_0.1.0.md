# Review package for 0.1.0

Repository: https://github.com/sa9841280-hub/INQORIS
Tag: v0.1.0rc9 (pre-release published; stable 0.1.0 planned for 2027-01-02 and not released; version bump NOT performed in this cycle)
Candidate commit: c0d7057509b551f0d5aa707b484961792cd5f592 (historical Round 170 `0.1.0rc9` manifest code commit in `docs/release_manifest.json`)
Remediation branch for CHAPPT review: `release/0.1.0-remediation` (branched from `main` at `ad8ed358b80c8771ab5f9511ad9e85aa51b13149`; latest code commit `e259e47fe1d191fa94bd13b9d64a4a91088367af`; docs commit sits immediately on top of `e259e47` — verify tip with `git rev-parse origin/release/0.1.0-remediation`)
Paused design branch (not merged, not modified): `feature/professional-workspace` at `f2f4eed2686bc7772ce49ef14d3bd887bbd569fe` (25 commits ahead of `main`: 24 commits in `ad8ed35..8feb15e` plus Round 188 docs close-out `f2f4eed`)
Release evidence: `docs/release_manifest.json` records the published `0.1.0rc9` baseline. Consolidated report: `docs/FINAL_REPORT_0.1.0.md`. Decision sheet: `docs/RELEASE_DECISION_0.1.0.md`.

## Changes on `release/0.1.0-remediation` since `main` (`ad8ed35`)

- `475f393` (`src/chaosmind/collab/settings_handlers.py`, `tests/test_round173_settings_org_owner.py`): fixed `GET /api/settings` HTTP 500 for organization owners by querying `om.user_id AS id` with `WHERE om.org_id = ? ORDER BY om.joined_at ASC` (no schema change).
- `41c7820` (`src/chaosmind/collab/settings_handlers.py`, `tests/test_round175_settings_profile_password.py`): verified `current_password` in constant time (`security.verify_password`) before any profile write or activity event, returning HTTP 403 on mismatch or empty password (HTTP 400 when omitted).
- `e259e47` (`src/chaosmind/collab/server.py`, `tests/test_413_drain_deadline.py`): replaced the per-read socket timeout in `_drain_rejected_body` with a single total 0.5 s monotonic deadline captured when HTTP 413 rejection starts; closes both halves of the connection (`SHUT_RDWR` and `close()`) when the deadline expires, while keeping the existing byte limit and 413 response unchanged.
- Docs correction commit (on top of `e259e47`): updated `docs/RELEASE_DECISION_0.1.0.md`, `docs/FINAL_REPORT_0.1.0.md`, and `docs/REVIEW_PACKAGE_0.1.0.md` with the corrected release order, accepted 78.9 ms start-a-run performance limitation, deferred installer/code-signing status, reconciled branch counts, and 1 January 2027 test evidence.

## Install and run

```
git clone https://github.com/sa9841280-hub/INQORIS.git
cd INQORIS
git checkout release/0.1.0-remediation
python -m venv .venv
.venv/Scripts/python -m pip install .
.venv/Scripts/inqoris init --db data.db
.venv/Scripts/inqoris serve --db data.db
```

## Corrected release order (for 2 January 2027)

1. Confirm branch, clean tree, CHAPPT sign-off, and Austin explicit go decision.
2. **Owner-approved only:** bump version to `0.1.0` FIRST (before final builds, regression tests, checksums, and release verification). Not performed in this cycle.
3. Run the full regression suite (`CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`) and confirm green CI (`guards`, `install`, `tests`) on the bumped `0.1.0` commit.
4. Build final `0.1.0` wheel and sdist from a clean clone and generate `SHA256SUMS.txt` (Python artifacts only; no Windows installer build or signing).
5. Verify fresh-venv install (`inqoris --version`, `inqoris --help`, `inqoris init`, `inqoris doctor`, `inqoris run-task --task dev-balanced-00`) and run `scripts/check_release_consistency.py`.
6. **Owner-approved only:** tag `v0.1.0` and publish GitHub release `v0.1.0` with wheel, sdist, `SHA256SUMS.txt`, and finalized release notes only.

## Tests

**1 January 2027 remediation verification (`release/0.1.0-remediation` at `e259e47`):**

- HTTP 413 focused command:
  `PYTHONPATH=src CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 python -m unittest tests/test_413_drain_deadline.py tests/test_round170_413_connection.py -v`
  Result: `Ran 7 tests in 13.703s`, `OK`, exit `0`.
- Security, auth, settings, release, and HTTP 413 suite (32 modules):
  `PYTHONPATH=src CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 python -m unittest tests.test_413_drain_deadline tests.test_approval_loader_security tests.test_authorization_hardening tests.test_evidence_jsonl_security tests.test_isolation tests.test_phase115_security_closeout tests.test_phase13_workspace_isolation tests.test_phase16_security tests.test_phase19_3_provider_security tests.test_phase19_5_13_execution_auth tests.test_phase19_5_25_workspace_auth_ai_ui tests.test_phase19_5_26_mfa_totp tests.test_phase19_5_27_mfa_ui tests.test_phase19_5_29_secret_storage tests.test_phase19_5_30_sealed_secrets tests.test_phase19_5_31_durable_rate_limit tests.test_phase19_5_32_rate_limit_os_processes tests.test_phase19_5_36_secret_rotation tests.test_phase19_5_39_security_headers tests.test_release_consistency tests.test_release_consistency_checker tests.test_round148_desktop_session_security tests.test_round153_settings tests.test_round164_settings_entry tests.test_round166_tab_view_isolation tests.test_round167_settings_design tests.test_round170_413_connection tests.test_round173_settings_org_owner tests.test_round175_settings_profile_password tests.test_security_containment tests.test_security_remediation tests.test_trust_security`
  Result: `Ran 286 tests in 176.604s` (`WALL_SECONDS=177.431`), `OK (skipped=4)`, exit `0`.
- Not re-run in this cycle: the full repository discovery suite (`tests/`), dynamic fixture tests (`CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1`), and clean-clone wheel/sdist build. Those must run after the approved `0.1.0` version bump.

**Historical baseline (Round 170 full suite on `0.1.0rc9`):**

```
CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .
```

Result: `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`.

## Route table and security findings

See `docs/SECURITY_REVIEW_0.1.0.md`.

## Five highest-risk areas for independent review

1. Authorization and owner-only organization actions (including `GET /api/settings` org-owner query fix `475f393` and `_h_settings_profile` password check `41c7820`).
2. Session and API key token handling and revocation (including `X-Inqoris-Desktop-Session`).
3. File upload and storage limits (including HTTP 413 single total 0.5 s monotonic drain deadline `e259e47`).
4. Backup and restore integrity (schema 37 row-match verified in Round 169 Gate 4).
5. Rate limiting and request body limits (SQLite single-host rate limiter).

## Verdict table (aligned with Round 169, Round 170, and 1 January 2027 remediation)

| Area | Verdict | Notes |
| --- | --- | --- |
| A Python and web release candidate | PASS WITH DOCUMENTED LIMITATIONS | `0.1.0rc9` wheel (657939 bytes), sdist (865133 bytes), and `SHA256SUMS.txt` (190 bytes) published as GitHub pre-release. Historical Round 170 full suite: `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`; 1 Jan 2027 32-module remediation suite: `Ran 286 tests in 176.604s`, `OK (skipped=4)`, exit `0`. Bare wheel venv lacks `cryptography`. |
| B Portable desktop preview | PASS WITH DOCUMENTED LIMITATIONS | Local-only, unsigned, stays local for now, not published (`INQORIS-0.1.0rc9-x64-portable.zip`, 17958898 bytes, SHA-256 `8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89`). Real pywebview lifecycle and session invalidation verified in Round 169 Gate 7. |
| C Windows installer | DEFERRED | Installer publication and code signing are deferred (no code-signing certificate). Local unsigned `INQORIS-Setup-0.1.0rc9-x64.exe` (16364845 bytes, SHA-256 `9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a`) is not published; no installer build, signing, or publishing occurs for 0.1.0. |
| D Website | PASS | 7 pages in `site/` local only (not hosted, no analytics, no tracking, no external fonts or scripts). All local links resolve, all 5 copied image hashes match committed `HEAD`, no stale version strings, settings caption updated in Round 169. |
| E Release readiness for 2027-01-02 | PASS WITH DOCUMENTED LIMITATIONS | Conditional on CHAPPT independent review, Austin go decision, and the `0.1.0` version bump before final build/verification. Not commercial-ready; live payments are test-mode only and not authorized. |

## Accepted limitations

- **Start-a-run performance:** measured at **78.9 ms median, p95 94.3 ms** (DESIGN-02 Cycle 6 run on Windows 11, 20 trials). Accepted and documented for 0.1.0; the original **60 ms** engineering target is NOT met and remains the target for future optimisation.
- **Installer publication and code signing:** deferred; no installer build, no signing, and no publishing occur for 0.1.0.
- **Portable desktop preview:** unsigned and stays local for now (not published).
- **Payments / billing:** test-mode only; live payments are not authorized.
- **External integrations (`NOT VERIFIED`):** live SMTP delivery, S3/object storage, PostgreSQL, live Groq/LLM backend, public TLS reverse proxy, Docker/Compose, KMS/Vault, multi-host rate limiter.
- **Dynamic fixture tests:** `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1` not run (`59` tests skipped in historical standard suite; `4` skipped in the 32-module suite).
- **Website hosting:** `site/` is local only (not hosted, no domain, no deploy).
- **Research tree:** `37` files remain tracked under `research/` (2 private copies preserved with 0 mismatches; 8 Class D/E untracked and ignored).
- **Pre-existing dirty files:** main repo working tree has 3 modified `docs/evidence/round162/` files and 439 untracked paths left untouched; release clone is clean.

## Evidence summary

- Version: `0.1.0rc9` published as GitHub pre-release (`v0.1.0rc9`); stable `0.1.0` planned for 2 January 2027 and not released.
- Full suite (Round 170 historical baseline): `Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`.
- Security subset (Round 169 Gate 5): `Ran 313 tests in 91.826s`, `OK (skipped=29)`. HTTP 413 regression tests (Round 170): `17` tests `OK`.
- 1 January 2027 remediation tests (`e259e47`): 7/7 focused HTTP 413 tests (`13.703s`), 286/286 tests across 32 security/auth/settings/release/413 modules (`176.604s`, `skipped=4`, exit `0`).
- Desktop lifecycle (Round 169 Gate 7): real window launched, real-input sign-in and execution `6c2fc49c-77d9-4bf7-881f-54e56d97ba1c` succeeded, clean close with zero orphan backend, relaunch invalidated prior desktop session token, zero token leaks in URL, storage, cookie, or logs.
- Performance (Round 170 A2): `redact_data()` hoisted `_known_secret_values()` once per call (`2.359 s -> 0.131 s` on 1,000 calls, 18x faster). Same-machine `scripts/benchmark.py --runs 3 --bulk-count 1000`: Round 170 `11.519357 s` vs baseline commit `f10e2b5` `14.595513 s` (-21%); historical `docs/PERFORMANCE_BASELINE.md` snapshot was `6.017142 s`. Structural costs remaining: 11,053 per-step SQLite commits and `software_debugging/adapter.py:_compute_static`.
- Migration and recovery (Round 169 Gate 4): schema 37 backup and restore returned identical `workflow.execution` rows (`ROWS_MATCH= True`).
- Research preservation (Round 167): 410 working-tree files copied to two private folders with 0 mismatches; 8 Class D/E paths untracked and gitignored; 37 files remain tracked.
- Published release assets: `inqoris-0.1.0rc9-py3-none-any.whl` (657939 bytes, SHA-256 `9b21e0e316dcbece39ada1b895685776829eaf2ffa6430799c96924b26fd3910`), `inqoris-0.1.0rc9.tar.gz` (865133 bytes, SHA-256 `dda4520924caa3b794dc5daeaad51067c342276b9d21285bca042ba316c31af1`), `SHA256SUMS.txt` (190 bytes, SHA-256 `30fedc09929b07896d35403cabfca9643df4ba138fc55c54daccd6415c3f3745`).
- Local-only unsigned artifacts (not published): `INQORIS-0.1.0rc9-x64-portable.zip` (17958898 bytes, SHA-256 `8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89`) and `INQORIS-Setup-0.1.0rc9-x64.exe` (16364845 bytes, SHA-256 `9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a`).

## Remaining open items and owner decisions

1. CHAPPT independent review sign-off on `release/0.1.0-remediation`.
2. Austin explicit go/no-go approval to integrate `release/0.1.0-remediation`, bump version to `0.1.0` FIRST, run the full regression suite and clean-clone builds/checksums, tag `v0.1.0`, and publish Python artifacts only.
3. Non-blocking observations from settings review (not modified): `_h_settings_get` derives `two_factor_enabled` from `user_preferences` rather than active `user_mfa` rows, and `_h_settings_member_remove` queries `organization_members` by `om.user_id` without scoping to `org_id`.
4. Deferred: installer publication and code signing (unsigned portable build stays local for now).
5. Deferred: performance optimisation from 78.9 ms median (p95 94.3 ms) toward the 60 ms start-a-run target.
6. Whether to untrack any Class C research files (37 files currently tracked; 2 private copies exist).
7. Whether to activate `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS` (off by default, wired to server-verified desktop session).
8. Whether and where to host the website (Freebuff Sites commercial-use and bandwidth terms remain open questions).
9. Whether to authorize live payments (currently test-mode only; not authorized).
