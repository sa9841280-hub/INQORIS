# Review package for 0.1.0

Repository: https://github.com/sa9841280-hub/INQORIS
Tag: v0.1.0rc9
Commit: 6782c72e517ccd40c64515b1822b370bbcd35590 (main, Round 126 merge)

## Install and run

```
git clone https://github.com/sa9841280-hub/INQORIS.git
cd INQORIS
python -m venv .venv
.venv/Scripts/python -m pip install .
.venv/Scripts/inqoris init --db data.db
.venv/Scripts/inqoris serve --db data.db
```

## Tests

```
CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .
```
Expected: Ran 2216 tests, OK (skipped=59).

## Route table

See docs/SECURITY_REVIEW_0.1.0.md (route table summary and public routes).

## Security findings

See docs/SECURITY_REVIEW_0.1.0.md (findings by severity).

## Release gates already passed

Tests, guards, install jobs green on final commit. Full suite 2216 tests OK. Desktop edition and portable package are on main.


## Round 126 merged state

- Desktop app and portable package are on `main`.
- Free edition is the default plan for new installs.
- Portable zip: `INQORIS-0.1.0rc9-x64-portable.zip`, SHA-256 `4101dc1f0fd8e5b4e6212dcddb57e059d35d0f6a738936d67e35d3151a5b86be`.
- Health returns `schema_version: 37`.

## Five highest-risk areas for independent review

1. Authorization and owner-only organization actions.
2. Session and API key token handling and revocation.
3. File upload and storage limits.
4. Backup and restore integrity.
5. Rate limiting and request body limits.

## Round 138 final release candidate

Candidate commit: final commit on `main` for this round (SHA recorded in the release report).

### Verdict table

| Verdict | Result |
| --- | --- |
| A Python and web release candidate | PASS WITH DOCUMENTED LIMITATIONS |
| B portable desktop preview | PASS |
| C Windows installer | BLOCKED (no compiler) |
| D website | PASS |

### Evidence summary

- Version: 0.1.0rc9 in all stated places.
- Full suite: `Ran 2239 tests in 1313.769s, FAILED (failures=1, skipped=59)`, exit code 1; single timing failure reran OK.
- Security subset: 66 tests, OK (skipped=4); secret scan clean.
- Artifacts: wheel 689857 bytes SHA-256 `c959d489952d209c048d1b303973a685ed6645f122f4ee51607e4eed10aaf6cc`; sdist 926400 bytes SHA-256 `bf223b232fe16b2962a7fbdda48bb2bc8ddbdf68b13de0cf460d253032ecd199`; portable zip 17959393 bytes SHA-256 `ff3aac736dc9036e130df5205c159ad596a0cba1a14394bf4c3d4f51befcbfcc`.
- Portable zip: unsigned; health schema 37; user data written; no leftover process.
- Measurements: idle CPU 0.026 percent of one core (0.0016 percent of all cores); throughput 2 ops 0.022 to 0.026s; 4 ops 0.064 to 0.200s; clean shutdown 0.515 to 0.520s. Worker pickup latency not measured.

### Remaining owner decisions

1. Untrack the 45 files under `research/`.
2. Activate the local policy switch `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS`.
3. Publish the website.
4. Installer tooling and code signing.
