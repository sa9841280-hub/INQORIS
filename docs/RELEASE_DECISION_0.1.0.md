# INQORIS 0.1.0 Release Decision Sheet (2 January 2027)

Go / no-go sheet for Owner (Austin). Director: Buffy. Reviewer: CHAPPT.  
Current branch: `main`. Current pre-release tag: `v0.1.0rc9`. Spend: Rs 0.  
All verdicts below come from `docs/FINAL_REPORT_0.1.0.md` and `docs/evidence/round169/FINAL_GATES.md`.

## (a) Mandatory gate families

| Gate family | Current verdict | Single command or document that proves it |
| --- | --- | --- |
| Security | PASS WITH DOCUMENTED LIMITATIONS | `docs/FINAL_REPORT_0.1.0.md` section 5 Area A (`313` tests `OK (skipped=29)` in Round 169 Gate 5; HTTP 413 fix + `17` tests `OK` in Round 170) |
| Stability and regression | PASS | `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .` (`Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`; `docs/release_manifest.json`) |
| Installation | PASS WITH DOCUMENTED LIMITATIONS | `docs/evidence/round169/FINAL_GATES.md` Gate 3 (clean-clone wheel venv install, `inqoris --help`, `inqoris init`, `inqoris doctor` `ready`, `inqoris run-task` exit `0`; `cryptography` absent warning in bare wheel venv) |
| Release readiness | PASS WITH DOCUMENTED LIMITATIONS | `python scripts/check_release_consistency.py` (`OK: release evidence is consistent ...`, exit `0`; `docs/FINAL_REPORT_0.1.0.md` section 5 Area E) |
| CHAPPT review | NOT VERIFIED | `docs/FINAL_REPORT_0.1.0.md` section 6 (independent review has not yet signed off) |

## (b) What the release publishes vs must NOT publish

**Would publish (only after go decision):**
- Version `0.1.0` (source version bump, not yet made).
- Python wheel: `inqoris-0.1.0-py3-none-any.whl` (built from clean clone).
- Source distribution: `inqoris-0.1.0.tar.gz` (built from clean clone).
- Checksums: `SHA256SUMS.txt` (hashes of wheel and sdist only).
- Git tag `v0.1.0`, GitHub release for `v0.1.0`, and release notes.

**Must NOT publish:**
- Windows installer (`dist/INQORIS-Setup-0.1.0rc9-x64.exe`) and Windows portable zip (`dist/INQORIS-0.1.0rc9-x64-portable.zip`) while there is no code-signing certificate and owner decision is pending.
- Anything else gitignored under `dist/`.
- Any private or untracked research material (`research/` untracked files, Class D/E files, or private backup folders).
- Any secret, key, token, `.env`, `.secret_master.key`, `session.secret`, `desktop.session`, or local database file.

## (c) Go / no-go checklist (run in order on 2 January 2027)

1. Confirm branch and clean status: `git status --short && git rev-parse --short HEAD`  
   Expected: branch `main`; only expected pre-existing `docs/evidence/round162/` files if not yet decided; recorded HEAD SHA.
2. Check release consistency on `main`: `python scripts/check_release_consistency.py`  
   Expected: `OK: release evidence is consistent (...)` and exit `0`.
3. Check consistency in a clean clone: `python scripts/check_release_consistency.py --allow-missing-local-artifacts`  
   Expected: `OK: release evidence is consistent (...)` and exit `0` (two warnings for gitignored local `dist/` files).
4. Confirm latest CI on `main` is green (guards, install, tests): check GitHub Actions for HEAD.  
   Expected: `guards` `completed success`, `install` `completed success`, `tests` `completed success`.
5. Run the full local test suite (if source changed after `30a6adb`): `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`  
   Expected: `Ran N tests in Ts` and `OK (skipped=59)` with exit `0`.
6. Build wheel and sdist from a clean clone, generate `SHA256SUMS.txt`, and verify fresh venv install (`inqoris --help`, `inqoris init`, `inqoris doctor`, `inqoris run-task --task dev-balanced-00`).  
   Expected: wheel and sdist created, hashes recorded, `doctor` prints `ready`, `run-task` exits `0`.
7. Confirm CHAPPT written sign-off is received and all blocking owner decisions below are resolved.  
   Expected: written go decision recorded by Austin.
8. **OWNER-APPROVED ONLY — tag release:** `git tag -a v0.1.0 -m "INQORIS 0.1.0"` and `git push origin v0.1.0`  
   Expected: annotated tag `v0.1.0` pushed to `origin` (irreversible public reference).
9. **OWNER-APPROVED ONLY — create GitHub release:** publish GitHub release `v0.1.0` attaching only the wheel, sdist, `SHA256SUMS.txt`, and release notes.  
   Expected: GitHub release `v0.1.0` live with exactly those three assets and no Windows `.exe` or portable `.zip`.

## (d) Open limitations travelling with the release (from `docs/FINAL_REPORT_0.1.0.md` section 6)

- **Payments / billing:** test-mode only; live payments are NOT authorized and `BLOCKED` by owner authorization.
- **Code signing and Windows artifact publication:** `BLOCKED` (no code-signing certificate; owner decision pending).
- **Website hosting:** `site/` is local only (not hosted, no domain, no deploy). Freebuff Sites commercial-use terms and bandwidth limits remain open questions (`docs/HOSTING_TERMS_FREEBUFF_SITES.md`).
- **External integrations (`NOT VERIFIED`):** live SMTP delivery, S3/object storage, PostgreSQL, live Groq/LLM backend, public TLS reverse proxy, Docker/Compose, KMS/Vault, multi-host rate limiter.
- **Dynamic fixture tests:** `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1` not run (`59` tests skipped in standard suite).
- **Research tree:** `37` files remain tracked under `research/` (`410` total in working tree; 2 private copies preserved outside release tree with 0 mismatches per `docs/RESEARCH_INVENTORY_2026-12-30.md`; 8 Class D/E untracked and ignored; Class C untouched).
- **Uninstall behaviour:** Windows installer leaves `%LOCALAPPDATA%\INQORIS` in place (by design) and is known to leave an empty folder behind.
- **Independent review:** this report is a self-audit. CHAPPT independent review has not yet signed off.
- **Pre-existing dirty files:** `docs/evidence/round162/` local modifications were left untouched and uncommitted.

## (e) Open owner decisions

**Blocking 2 January 2027:**
1. CHAPPT independent review sign-off.
2. Explicit go/no-go approval by Austin to bump version to `0.1.0`, tag `v0.1.0`, and publish the GitHub release with documented limitations (and without live payments or Windows binaries).

**Non-blocking for 2 January 2027 (can follow after release):**
1. Code-signing certificate and publication decision for the Windows installer and portable zip.
2. Whether to untrack any Class C `research/` files (37 currently tracked; 2 private copies exist).
3. Whether to activate `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS` by default (currently off).
4. Whether and where to host `site/` (confirm Freebuff Sites commercial-use and bandwidth terms first).
5. Whether to authorize live payments (currently test-mode only; not authorized).
6. Whether to keep or discard pre-existing local edits in `docs/evidence/round162/`.
