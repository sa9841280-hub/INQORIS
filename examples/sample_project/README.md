# Sample project for the INQORIS demo

This folder is a small Python package with planted defects on purpose.
The defects exist so the static review and report operations have something
to find during the end-to-end proof.

Planted defects:
- a hardcoded secret value (`FAKE_EXAMPLE_ONLY_hardcoded_token`)
- a `subprocess.run(..., shell=True)` call
- an unsafe `eval`
- a SQL string built with `%` formatting
- a swallowed exception in `except Exception`

This is demo data only. It is not a benchmark of real-world coverage.
PY