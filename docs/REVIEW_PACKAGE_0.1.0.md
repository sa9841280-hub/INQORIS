# Review package for 0.1.0

Repository: https://github.com/sa9841280-hub/INQORIS
Tag: v0.1.0rc8
Commit: 91a7ee4f9d01cef7c1a94952ca5ca56426bb6771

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
Expected: Ran 2105 tests, OK (skipped=56).

## Route table

See docs/SECURITY_REVIEW_0.1.0.md (route table summary and public routes).

## Security findings

See docs/SECURITY_REVIEW_0.1.0.md (findings by severity).

## Release gates already passed

Tests, guards, install jobs green on final commit. Full suite 2105 tests OK.

## Five highest-risk areas for independent review

1. Authorization and owner-only organization actions.
2. Session and API key token handling and revocation.
3. File upload and storage limits.
4. Backup and restore integrity.
5. Rate limiting and request body limits.
