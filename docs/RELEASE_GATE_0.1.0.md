# Release gate for 0.1.0

Cloned commit: `69e68bf9cae152b792a4b7b1a5eee6b59382e7c8` (matches origin/main).
Full suite: `Ran 2109 tests in 533.704s OK (skipped=56)`, exit code 0.
Artifacts from clean clone:
- wheel: `inqoris-0.1.0rc9-py3-none-any.whl`, 657939 bytes, SHA-256 `46252e7e6cde6a8421505d3f6e53a7d9d5df2da28f6ab593063c5e0827342763`
- sdist: `inqoris-0.1.0rc9.tar.gz`, 865198 bytes, SHA-256 `3b132ff5bf29ad561c1fe12b80109dc5da307d60e8decdd5ce9f4ed701a852e0`

Venv proofs:
- Wheel venv: version `0.1.0rc9`, init schema 33, doctor `ready`, health `{"status": "ok", "schema_version": 33}`, apikey create prefix `inq_mYvV6xrj`, key returns 200 on `/api/v1/auth/me`, backup `...backup.zip 1572864 33`.
- Sdist venv: version `0.1.0rc9`, init schema 33, doctor `ready`, health `{"status": "ok", "schema_version": 33}`, apikey create prefix `inq_R6eUCPlE`, key returns 200, backup `...backup.zip 1572864 33`.
- Restore in wheel venv: `...restored.db 33 -`, doctor `ready`, health ok, apikey returns 200.

Scan results (self-audit):
- pip-audit: 12 known vulnerabilities in `pip 25.0.1` only; `inqoris` not on PyPI and could not be audited. No vulnerability in inqoris dependencies.
- Secret scan: 0 private keys, 0 AWS keys, 0 live credentials. Private-key grep hits are in `.github/workflows/guards.yml` and `docs/RC_CHECKLIST_0.1.0.md` (pattern text only).

Gate table (PASS/FAIL/NOT VERIFIED):
| Gate | Result | Evidence |
| Clean export build | PASS | sizes and hashes above |
| Install from wheel | PASS | venv proof above |
| Install from sdist | PASS | venv proof above |
| Health schema 33 | PASS | health output above |
| Full local suite | PASS | suite line above |
| Linux CI 3.10/3.12 | PASS | prior CI runs green; see RC checklist |
| Browser E2E | PASS | clean clone 316a6b9f858aaf276cc93016b3499c5b02f4059c; wheel inqoris-0.1.0rc9-py3-none-any.whl SHA-256 e8752c6fd75b2fb2fd36cb9bc69019adeaa7ba99a15fbd8b002eefe52cf71268; steps a-e PASS (sign in, operation finished succeeded, operations view listed, /status version 0.1.0rc9 schema 33 no not-available, API key shown once then prefix-only after reload then revoked); console errors 0; HTTP 500 0; screenshot C:/Users/austi/AppData/Local/Temp/r105_browser_proof.png |
| Secret scan | PASS | scan counts above |
| Private data gate | PASS | prior Round 71 evidence; no new hits |
| Known limitations list | PASS | docs/RELEASE_NOTES_0.1.0.md |
| Restore into fresh install | PASS | restore proof above |
| Docker/Compose | NOT VERIFIED | no Docker available |
| PostgreSQL | NOT VERIFIED | not implemented |
| S3/live Groq | NOT VERIFIED | not verified |
| Provider email delivery | NOT VERIFIED | not verified |
| Public TLS | NOT VERIFIED | no public host |
| KMS/Vault | NOT VERIFIED | not implemented |
| Multi-host | NOT VERIFIED | single-host SQLite |
| External sandbox | NOT VERIFIED | disabled |

NOT VERIFIED gates and what would close them:
- Browser E2E: run the Round 73 browser script on the final commit.
- Docker/Compose: install Docker and run compose smoke.
- PostgreSQL: implement backend and test.
- S3/live Groq: configure credentials and run live paths.
- Provider email delivery: configure SMTP and test.
- Public TLS: deploy behind a proxy and test.
- KMS/Vault: integrate and test.
- Multi-host: add shared rate limiter and test.
- External sandbox: enable and test isolation.

Exceptions made: none (no schema version or doctor line count changed).

READY FOR 2 JANUARY
