# Release Checklist: INQORIS 0.1.0 (draft)

Target public release date: `2027-01-02`
Status recorded at commit: `0ec6a07` (`main`, `0` ahead / `0` behind `origin/main` before Round 70 docs commit)
Latest published pre-release: `v0.1.0rc4` (`b023ba7`, `https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc4`)
Current tree facts: version still `0.1.0rc4` (not bumped to `0.1.0` yet), SQLite schema version `32`, last local full suite `2036` tests (`OK (skipped=56)`, Round 68), latest Linux CI run `52101466263` (`0ec6a07`) green on Python 3.10 and 3.12.

> **Draft checklist:** No `v0.1.0` version bump, tag, build, or GitHub release exists yet. Allowed status words: `IMPLEMENTED`, `TESTED`, `VERIFIED`, `PUBLISHED`, `COMMERCIAL-READY`, `NOT VERIFIED`, `BLOCKED`. Evidence kinds: `BY SOURCE INSPECTION`, `BY COMMAND`, `BY EXECUTED TEST`, `REPORTED`.

## Release gates for `0.1.0`

| Gate | Status | Evidence kind | Evidence & what proves it for `0.1.0` |
| --- | --- | --- | --- |
| Clean export build of wheel and sdist | `NOT VERIFIED` | `REPORTED` | `0.1.0rc4` built cleanly from `git archive` (`f78b044`, `917` files, wheel `642954` B / `208` files, sdist `837300` B) in Round 66. Not yet built for `0.1.0` (version not bumped). To prove: bump to `0.1.0`, export via `git archive HEAD`, build wheel and sdist with `python -m build --wheel --sdist`, and record sizes, SHA-256 values, and wheel file count. |
| Install from the public wheel in a fresh environment | `NOT VERIFIED` | `REPORTED` | `v0.1.0rc4` wheel was downloaded from GitHub Release, checksum-matched, and installed with `--no-deps` (`inqoris --version` → `0.1.0rc4`) in Round 66. Not yet run for `0.1.0`. To prove: publish `v0.1.0`, download wheel + `SHA256SUMS.txt` into a clean temp folder, verify SHA-256, install into a fresh venv, and check imports and `inqoris --version`. |
| Health endpoint with schema 32 | `NOT VERIFIED` | `REPORTED` | `0.1.0rc4` returned `200 {"status": "ok", "schema_version": 32}` on `/api/v1/health` in Round 66. Not yet run from a `0.1.0` install. To prove: start `create_server()` from the installed `0.1.0` wheel on a free local port with a fresh SQLite DB and verify `/api/v1/health` returns `200` with `schema_version: 32` and `Server: INQORISPlatform/0.1.0`. |
| Full local suite | `TESTED` | `REPORTED` | Round 68 (`b900bf1`) recorded `Ran 2036 tests in 493.408s`, `OK (skipped=56)`, exit `0` (`CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, `PYTHONPATH=src`, `C:\Program Files\Git\usr\bin` on `PATH`). Re-run on the final `0.1.0` commit after bumping the version for final release sign-off. |
| Linux CI on 3.10 and 3.12 | `VERIFIED` | `BY COMMAND` | Confirmed in Round 70 via `gh run view 52101466263 --json status,conclusion,jobs` on `0ec6a07`: `test (3.10)` `completed` / `success` (`11:26:30Z`–`11:33:27Z`), `test (3.12)` `completed` / `success` (`11:26:43Z`–`11:32:09Z`). Prior run `52100494738` (`b0a3663`) also passed the OS-process rate limit test on both versions. Must re-pass on the final `0.1.0` commit before tagging. |
| Browser end-to-end journey | `NOT VERIFIED` | `BY EXECUTED TEST` | Round 72 ran against a clean export wheel (`inqoris-0.1.0rc4-py3-none-any.whl`) installed with `--no-deps` on `127.0.0.1:62054` (`/api/v1/health` `200 {"status": "ok", "schema_version": 32}`). Steps 1 and 4–9 `PASS` (sign-in page, org created, project created inside org, Executions tab rendered all 4 operations, `workflow.execution` started and reached `succeeded`, logout/login persisted org, `0` JS console errors, `0` HTTP `500` across `51` requests, `1` `404` on `/favicon.ico`, `0` stderr exceptions, screenshot saved at `%TEMP%\inqoris_e2e\operations.png`). **Exact failing steps:** Step 2 (no email-verification notice in UI — register signs in immediately) and Step 3 (no email-verification form in UI; API confirm via `mail_outbox.jsonl` + `POST /api/v1/auth/email/verification/confirm` returned `200 email_verified=true`).<br>Browser and port: Chrome `159.0.8154.113` over CDP (Node `v24.21.0`) against server port `62054`.<br>Only desktop headless Chrome was used (Firefox, Safari, Edge, and mobile viewports were not tested). |
| Documentation truth sweep | `VERIFIED` | `BY COMMAND` | Ran `git grep -n "1,973"` and `git grep -n "2026-12-26"` in Round 70. Updated current test-count statements in `README.md` (`109`, `165`, `228`) and `docs/GETTING_STARTED.md` (`59`) to `2,036` / `2026-12-27`; left historical `docs/BASELINE_ASSESSMENT_2026-12-26.md:62` and experiment CSV rows untouched. Draft `0.1.0` docs are explicitly marked unreleased. |
| Secret scan of the tree and of the artifacts | `VERIFIED` | `BY COMMAND` | Round 71 scanned the tracked tree (`git grep -n -I -E` for credential prefixes/private-key blocks, literal-assignment Python regex over `src/`, `docs/`, `research/`, `scripts/`), commits since `v0.1.0rc1` (`git log v0.1.0rc1..HEAD -S"<marker>" --oneline`), full history (`git log --all -p -G"BEGIN .*PRIVATE KEY"` → `0` hits), and the extracted `inqoris-0.1.0rc4-py3-none-any.whl` (`208` files, `0` unexpected, `9` non-`.py`, `0` credential hits). All keyword hits were code/test identifiers, pattern names in audit docs, or English words (`task-level`, `../../etc/passwd`). Zero live credentials. Re-scan the final `0.1.0` wheel/sdist once built. |
| Private data gate (tree and wheel) | `VERIFIED` | `BY COMMAND` | Round 71 scanned all tracked text files and the extracted `inqoris-0.1.0rc4-py3-none-any.whl` for owner markers (`sa9841280`, `austi`, `C:\Users\austi`, `sakthivel`), emails, home paths, phone numbers, and internal hosts. Hits ruled intentional/synthetic: public repo URL (`github.com/sa9841280-hub/INQORIS`), copyright/author (`Austin Sakthivel` in `LICENSE`, `pyproject.toml`, ADRs, `RISK_REGISTER.md`), `exhaustion` substring, `68` synthetic/system emails (`*@example.com`, `a@b.co`, `noreply@codebuff.com`, `noreply@inqoris.local`, `system@*.invalid`), `/home/chaosmind-exec` sandbox fixture, redacted `C:/Users/...` placeholders, `0` phone numbers, and `0` real personal emails or user home paths. |
| Known limitations list | `VERIFIED` | `BY SOURCE INSPECTION` | Full honest list written in `docs/RELEASE_NOTES_0.1.0.md` covering storage, secrets/KMS, key rotation, SMTP, TLS proxy, single-host rate limiter, sandbox disablement, unverified external backends, and test skips. |

## Gate summary

- `VERIFIED`: **5** (Linux CI on 3.10 and 3.12, documentation truth sweep, secret scan of tree and `rc4` wheel, private data gate, known limitations list)
- `TESTED`: **1** (full local suite, reported from Round 68; re-run after `0.1.0` version bump)
- `NOT VERIFIED`: **4** (clean export `0.1.0` build, public `0.1.0` wheel install, `0.1.0` `/api/v1/health` schema 32 check, `0.1.0` browser E2E journey)
- `BLOCKED`: **0**

## Needs owner approval before `2027-01-02` publication

- Approving the version bump from `0.1.0rc4` to `0.1.0` and updating `README.md` / `CHANGELOG.md` from draft to released.
- Re-running the clean build, smoke checks, fresh secret scan, browser E2E scripts, and CI gate on the final `0.1.0` commit.
- Tagging `v0.1.0`, pushing to `origin/main`, and publishing the GitHub Release (and keeping the 428 untracked files out of git).
- Any separate decision to install Docker, adopt Redis/multi-host rate limiting, configure KMS/Vault, test live SMTP/Groq/S3/PostgreSQL, or enable billing.
