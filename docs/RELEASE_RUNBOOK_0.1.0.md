# Release runbook for 0.1.0

Run only after Austin's CHAPPT review passes and Austin gives the go. Do not run before that.

Pre-release decision point: Austin has not decided whether the 45 tracked `research/` files stay tracked. Decide before the release commit. If they are untracked, do it in a separate commit and update `docs/RELEASE_GATE_0.1.0.md`.

1. Bump version to `0.1.0` in the existing version locations: `pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, `src/chaosmind/collab/server.py`, `README.md`. Commit the bump.
2. Run the full suite: `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .` with `C:\Program Files\Git\usr\bin` on PATH. Record the count and result.
3. Push the release commit and wait for CI green (tests, guards, install). Record the run ids.
4. From the release commit, rebuild the wheel, sdist, and portable zip. Record file names, sizes, and SHA-256 in `SHA256SUMS.txt`.
5. Create annotated tag `v0.1.0` on the release commit. Do not move or delete it.
6. Publish a non-prerelease GitHub release titled `0.1.0` with the wheel, sdist, portable zip, and `SHA256SUMS.txt`.
7. Post-release checks: install from wheel and sdist into fresh venvs, `inqoris init`, `inqoris doctor`, health `schema_version` 37, and one succeeded operation end to end. Record evidence in `docs/RELEASE_GATE_0.1.0.md`.

Single owners of facts (do not restate numbers here): `docs/PROJECT_STATE.md`, `docs/RELEASE_GATE_0.1.0.md`, `CHANGELOG.md`, `docs/REVIEW_PACKAGE_0.1.0.md`. Update those instead of duplicating values. No tag, release, or version bump before Austin's go.
## Round 138 candidate

- Candidate commit: final commit on `main` for this round (SHA recorded in the release report).
- Full suite: `Ran 2239 tests in 1313.769s, FAILED (failures=1, skipped=59)`, exit code 1; focused rerun of the single timing failure passed.
- CI run ids: to be recorded after push of the final commit.
