# INQORIS 0.1.0 Release Decision Sheet (2 January 2027)

Go / no-go sheet for Owner (Austin). Director: Buffy. Reviewer: CHAPPT.  
Target release line: `main` (`ad8ed358b80c8771ab5f9511ad9e85aa51b13149`). Release-preparation branch: `release/0.1.0-remediation` (independent of paused design branch `feature/professional-workspace`, currently at `f2f4eed`, 25 commits ahead of `main`: 24 commits in `ad8ed35..8feb15e` plus `f2f4eed`). Current pre-release tag and source version: `0.1.0rc9` (`v0.1.0rc9`; version bump to `0.1.0` has NOT been performed in this cycle). Spend: Rs 0.  
Historical baseline verdicts below come from `docs/FINAL_REPORT_0.1.0.md` and `docs/evidence/round169/FINAL_GATES.md`; release-preparation remediation updates are recorded in `docs/REVIEW_PACKAGE_0.1.0.md`.

## (a) Mandatory gate families

| Gate family | Current verdict | Single command or document that proves it |
| --- | --- | --- |
| Security | PASS WITH DOCUMENTED LIMITATIONS | `docs/FINAL_REPORT_0.1.0.md` section 5 Area A (Round 169 Gate 5: `313` tests `OK (skipped=29)`; Round 170 HTTP 413 fix + `17` tests `OK`); `release/0.1.0-remediation` adds org-owner settings fix (`475f393`), profile password verification (`41c7820`), and single total 0.5 s monotonic HTTP 413 drain deadline (`e259e47`; details in `docs/REVIEW_PACKAGE_0.1.0.md`) |
| Stability and regression | PASS (historical baseline); RE-RUN AFTER `0.1.0` BUMP | Historical Round 170 baseline on `0.1.0rc9`: `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .` (`Ran 2336 tests in 1270.333s`, `OK (skipped=59)`, exit `0`; `docs/release_manifest.json`). Must be re-run after the approved `0.1.0` version bump and final merge. |
| Installation | PASS WITH DOCUMENTED LIMITATIONS | `docs/evidence/round169/FINAL_GATES.md` Gate 3 (clean-clone `0.1.0rc9` wheel venv install, `inqoris --help`, `inqoris init`, `inqoris doctor` `ready`, `inqoris run-task` exit `0`; `cryptography` absent warning in bare wheel venv). Re-verify on the `0.1.0` wheel/sdist after the bump. |
| Release readiness | PASS WITH DOCUMENTED LIMITATIONS | `python scripts/check_release_consistency.py --allow-missing-local-artifacts` (`OK: release evidence is consistent ...`, exit `0`; `docs/FINAL_REPORT_0.1.0.md` section 5 Area E). Note: on-disk local `dist/` checks require the full working tree with `dist/` artifacts. |
| CHAPPT review | NOT VERIFIED | `docs/REVIEW_PACKAGE_0.1.0.md` (independent review of `release/0.1.0-remediation` has not yet signed off) |

## (b) What the release publishes vs must NOT publish

**Would publish (only after explicit owner go decision and `0.1.0` bump):**
- Version `0.1.0` (source version bump happens FIRST once approved; not yet made).
- Python wheel: `inqoris-0.1.0-py3-none-any.whl` (built from clean clone at the bumped commit).
- Source distribution: `inqoris-0.1.0.tar.gz` (built from clean clone at the bumped commit).
- Checksums: `SHA256SUMS.txt` (hashes of the `0.1.0` wheel and sdist only).
- Git tag `v0.1.0`, GitHub release for `v0.1.0`, and finalized release notes.

**Must NOT publish (deferred or excluded):**
- Windows installer (`INQORIS-Setup-*.exe`): installer publication and code signing are **deferred**. No installer build, no signing, and no publishing occur for 0.1.0.
- Windows portable desktop preview (`INQORIS-0.1.0rc9-x64-portable.zip`): unsigned and stays **local for now** (not published).
- Anything else gitignored under `dist/`.
- Any private or untracked research material (`research/` untracked files, Class D/E files, or private backup folders).
- Any secret, key, token, `.env`, `.secret_master.key`, `session.secret`, `desktop.session`, or local database file.

## (c) Go / no-go checklist (exact order of work for 2 January 2027)

The approved stable version bump to `0.1.0` happens **before** final builds, regression testing, artifact checksums, and release verification. Do NOT run the bump, tag, or publish steps until Austin gives explicit go approval and CHAPPT signs off on the remediation branch.

1. **Confirm branch, commit state, and clean working tree:** run `git status --short && git rev-parse HEAD` on the approved release branch.  
   Expected: clean working tree; approved commit hash recorded.
2. **Confirm CHAPPT written sign-off and Austin explicit go decision** (all blocking items in section (e) resolved, including deciding whether to integrate `release/0.1.0-remediation` without merging paused `feature/professional-workspace`).  
   Expected: written go decision recorded by Austin.
3. **OWNER-APPROVED ONLY — bump version to `0.1.0` FIRST** (before final builds, regression tests, checksums, and release verification): update version strings from `0.1.0rc9` to `0.1.0` in source, packaging metadata, manifest, and docs, and commit on the release line.  
   Expected: clean commit with version `0.1.0` (NOT performed in the 1 January 2027 preparation cycle).
4. **Run the full regression suite on the bumped `0.1.0` commit:** `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`  
   Expected: all tests pass (`OK`, exit `0`, skipped count recorded).
5. **Confirm CI on the bumped `0.1.0` commit is green** (`guards`, `install`, `tests`).  
   Expected: all three workflows report `completed success`.
6. **Build final `0.1.0` wheel and sdist from a clean clone and generate `SHA256SUMS.txt`:** build `inqoris-0.1.0-py3-none-any.whl` and `inqoris-0.1.0.tar.gz`, then hash only those two files into `SHA256SUMS.txt`. Do not build or sign the Windows installer.  
   Expected: wheel, sdist, and `SHA256SUMS.txt` created; exact byte sizes and SHA-256 digests recorded.
7. **Verify clean-venv install and release consistency on the bumped `0.1.0` commit:** install `inqoris-0.1.0-py3-none-any.whl` in a fresh venv, run `inqoris --version`, `inqoris --help`, `inqoris init`, `inqoris doctor`, and `inqoris run-task --task dev-balanced-00`; run `python scripts/check_release_consistency.py` (or `--allow-missing-local-artifacts` in a clean clone).  
   Expected: `inqoris --version` reports `0.1.0`, `doctor` prints `ready`, `run-task` exits `0`, and consistency checker exits `0`.
8. **OWNER-APPROVED ONLY — tag release:** `git tag -a v0.1.0 -m "INQORIS 0.1.0"` and `git push origin v0.1.0`  
   Expected: annotated tag `v0.1.0` pushed to `origin` (irreversible public reference).
9. **OWNER-APPROVED ONLY — create GitHub release:** publish GitHub release `v0.1.0` attaching only the `0.1.0` wheel, sdist, `SHA256SUMS.txt`, and finalized release notes.  
   Expected: GitHub release `v0.1.0` live with only those Python artifacts and no Windows `.exe` or portable `.zip`.

## (d) Open limitations travelling with the release (from `docs/FINAL_REPORT_0.1.0.md` section 6)

- **Start-a-run performance (accepted limitation):** measured at **78.9 ms median, p95 94.3 ms** (DESIGN-02 Cycle 6 run on Windows 11, 20 trials). This is an accepted, documented performance limitation for the 0.1.0 release. The original **60 ms** engineering target is NOT met and remains the target for future optimisation.
- **Installer publication and code signing (deferred):** installer publication and code signing are deferred (no code-signing certificate). No installer build, no signing, and no publishing occur for 0.1.0.
- **Portable desktop preview (local-only, unsigned):** the unsigned portable desktop preview (`INQORIS-0.1.0rc9-x64-portable.zip`) stays local for now and is not published.
- **Payments / billing:** test-mode only; live payments are NOT authorized and `BLOCKED` by owner authorization.
- **Website hosting:** `site/` is local only (not hosted, no domain, no deploy). Freebuff Sites commercial-use terms and bandwidth limits remain open questions (`docs/HOSTING_TERMS_FREEBUFF_SITES.md`).
- **External integrations (`NOT VERIFIED`):** live SMTP delivery, S3/object storage, PostgreSQL, live Groq/LLM backend, public TLS reverse proxy, Docker/Compose, KMS/Vault, multi-host rate limiter.
- **Dynamic fixture tests:** `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1` not run (`59` tests skipped in standard suite).
- **Research tree:** `37` files remain tracked under `research/` (`410` total in working tree; 2 private copies preserved outside release tree with 0 mismatches per `docs/RESEARCH_INVENTORY_2026-12-30.md`; 8 Class D/E untracked and ignored; Class C untouched).
- **Uninstall behaviour:** existing local Windows installer leaves `%LOCALAPPDATA%\INQORIS` in place (by design) and is known to leave an empty folder behind.
- **Independent review:** historical reports are self-audits. CHAPPT independent review has not yet signed off.
- **Pre-existing dirty files:** `docs/evidence/round162/` local modifications in the main repo working tree were left untouched and uncommitted.

## (e) Open owner decisions

**Blocking 2 January 2027:**
1. CHAPPT independent review sign-off on the exact `release/0.1.0-remediation` commit documented in `docs/REVIEW_PACKAGE_0.1.0.md`.
2. Explicit go/no-go approval by Austin to integrate the remediation fixes onto `main`, perform the `0.1.0` version bump FIRST, run final regression tests and builds, tag `v0.1.0`, and publish the GitHub release with the documented limitations above (without live payments, installer publication, or unsigned portable desktop publication).

**Deferred / non-blocking for 2 January 2027 (can follow after release):**
1. Installer publication and code signing (deferred; unsigned portable desktop preview stays local for now).
2. Future optimisation toward the 60 ms start-a-run target (current accepted 0.1.0 measurement: 78.9 ms median, p95 94.3 ms on Windows 11, 20 trials).
3. Whether to untrack any Class C `research/` files (37 currently tracked; 2 private copies exist).
4. Whether to activate `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS` by default (currently off).
5. Whether and where to host `site/` (confirm Freebuff Sites commercial-use and bandwidth terms first).
6. Whether to authorize live payments (currently test-mode only; not authorized).
7. Whether to keep or discard pre-existing local edits in `docs/evidence/round162/` in the main repo working tree.
