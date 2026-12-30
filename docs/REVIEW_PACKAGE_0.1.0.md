# Review package for 0.1.0

Repository: https://github.com/sa9841280-hub/INQORIS
Tag: v0.1.0rc9
Commit: c0d7057509b551f0d5aa707b484961792cd5f592 (main, current candidate code commit)
Release evidence: docs/release_manifest.json is authoritative for version, commit, artifact, test, and CI facts.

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
Expected: Ran 2256 tests, 0 errors, 0 failures, 59 skipped.

## Route table

See docs/SECURITY_REVIEW_0.1.0.md (route table summary and public routes).

## Security findings

See docs/SECURITY_REVIEW_0.1.0.md (findings by severity).

## Release gates already passed

Tests, guards, install jobs green on final commit. Historical suite 2216 tests OK. Desktop edition and portable package are on main.


## Round 126 merged state

- Desktop app and portable package are on `main`.
- Free edition is the default plan for new installs.
- Historical portable zip (Round 126 build): `INQORIS-0.1.0rc9-x64-portable.zip`, 17957162 bytes, SHA-256 `e02740fe3c6ed6782b452431387a780af66485b72a50ff5c1c4cf1bb6fbb1f36` (superseded; not a published release asset).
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
| C Windows installer | PASS (local-only, unsigned, not published) |
| D website | PASS |

### Evidence summary

- Version: 0.1.0rc9 in all stated places.
- Historical suite: `Ran 2239 tests in 1313.769s, FAILED (failures=1, skipped=59)`, exit code 1; single timing failure reran OK.
- Security subset: 66 tests, OK (skipped=4); secret scan clean.
- Artifacts: published release assets wheel 657939 bytes SHA-256 `9b21e0e316dcbece39ada1b895685776829eaf2ffa6430799c96924b26fd3910`; sdist 865133 bytes SHA-256 `dda4520924caa3b794dc5daeaad51067c342276b9d21285bca042ba316c31af1`; current verified portable build 17958898 bytes SHA-256 `8baba30e3a2c4545fdf357bdd029a6788d01ecede052101dd85afa04b1246c89` (not a published release asset).
- Portable zip: unsigned; health schema 37; user data written; no leftover process.
- Installer: local-only, unsigned, no auto-updater, not published; size 16364845 bytes; SHA-256 9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a.
- Measurements: idle CPU 0.026 percent of one core (0.0016 percent of all cores); throughput 2 ops 0.022 to 0.026s; 4 ops 0.064 to 0.200s; clean shutdown 0.515 to 0.520s. Worker pickup latency not measured.

### Remaining owner decisions

1. Untrack the 45 files under `research/`.
2. Activate the local policy switch `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS` (opt-in; now genuinely wired to a server-verified desktop session in Round 149; off restores original accounting).
3. Publish the website.
4. Installer tooling and code signing: local installer exists (unsigned, not published); signing still pending.
Installer: local-only, unsigned, no auto-updater, not published; size 16364845 bytes; SHA-256 9d1ab320a843d54674f0ee679e25feaa06ee95fd70a1722ba8f4fff45de8d71a.
