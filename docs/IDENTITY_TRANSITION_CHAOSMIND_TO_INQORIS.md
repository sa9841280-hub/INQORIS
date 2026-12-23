# Identity Transition: CHAOSMIND to INQORIS

- **Previous name:** CHAOSMIND
- **New name:** INQORIS
- **Descriptor:** Collaborative Problem-Solving Infrastructure
- **Transition date:** 2026-12-22
- **Status:** Active product identity changed in this working tree

## Reason for the transition

The project moved from a research-prototype label to a product identity that
describes its collaboration and problem-solving purpose. INQORIS is the active
name for the product, interfaces and current documentation. CHAOSMIND is the
previous identity and remains a legacy technical identifier where compatibility
requires it.

## Affected components

- README, vision, contribution and security documents.
- Current user and platform documentation.
- Command-line help and entry points.
- Collaborative web application title and header.
- HTTP server identity header.
- Package distribution metadata and console scripts.
- Docker and Compose display names.
- Demo and utility output where the product name is shown.
- Tests and HTTP end-to-end checks that assert the visible product name.

## Updated user-facing identifiers

- Product name: **INQORIS**.
- Descriptor: **INQORIS — Collaborative Problem-Solving Infrastructure**.
- Active module command: `python -m inqoris`.
- Active console command: `inqoris`.
- Active web title: `INQORIS — Collaborative Problem-Solving Infrastructure`.
- Active HTTP server identity: `INQORISPlatform/0.1`.

## Retained legacy technical identifiers

These identifiers remain unchanged so existing imports, deployments, stored
data and signed or historical records stay valid:

- Python import namespace: `chaosmind`.
- Legacy module command: `python -m chaosmind`.
- Legacy console command: `chaosmind`.
- Environment-variable prefix: `CHAOSMIND_*` (for example
  `CHAOSMIND_DB_BACKEND`, `CHAOSMIND_TRUST_STORE`,
  `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS`).
- Default SQLite filename: `chaosmind_platform.db`.
- Database schema, table names, column names and migration history.
- API routes, request fields and response fields.
- Federation installation identifiers, key material, signed payloads,
  signatures, digests and provenance references.
- Existing Git history and historical report filenames.
- Current local checkout path (`AR TOOLS GLOBAL/CHAOSMIND`); the remote repository URL is now `https://github.com/sa9841280-hub/INQORIS`.
- The excluded PDF filename:
  `CHAOSMIND_Complete_Project_Guide_Dec_2026.pdf`.

## Compatibility measures

- Added the `inqoris` Python package alias and `python -m inqoris` entry point.
- Added the `inqoris` console script.
- Kept the `chaosmind` console script and `chaosmind` import namespace.
- Kept all `CHAOSMIND_*` environment variables functional.
- Kept the default database filename and all stored data unchanged.
- Kept all API routes and payload fields unchanged.
- Kept all federation identifiers, signed records and hashes unchanged.
- Made no database migration for the rename.
- Kept the existing Docker volume name `chaosmind_data` so stored data stays
  attached.

## Historical records preserved

The following categories were not rewritten:

- `research/` reports, audits, manifests, JSON results and historical evidence.
- `docs/PHASE*`, `docs/PRODUCTION_READINESS_*` and
  `docs/SECURITY_AUDIT_PHASE9.md` historical reports.
- `experiments/` recorded results and frozen configurations.
- Generated demonstration reports and recorded outputs.
- `scratchpad/` backups and immutable candidate artifacts.
- Git history and prior project-identity records.

Historical documents may contain CHAOSMIND because it was the identity at the
time they were written. That is intentional and is not an active-branding
defect.

## Excluded PDF

The file `CHAOSMIND_Complete_Project_Guide_Dec_2026.pdf` is outside this
repository and is excluded from all changes. Its hash is checked before and
after the transition and recorded in the final validation report.

## Validation

- Package imports: `import chaosmind` and `import inqoris` both succeed with
  version `0.1.0`.
- Module startup: `python -m inqoris --help` exits 0 and shows the INQORIS
  description. The legacy `python -m chaosmind --help` also exits 0.
- Web startup: the HTTP app returned status 200, showed the INQORIS title and
  descriptor, and did not contain CHAOSMIND. The health endpoint returned
  `status: ok` and schema version 24.
- Focused tests: `Ran 16 tests`, `OK`, exit 0.
- Full suite: `Ran 1466 tests in 241.730s`, `OK (skipped=56)`, exit 0.
- Migration integrity: the migration-integrity module passed in the focused
  run and in the full suite. No schema or stored-data migration was made.
- Federation end-to-end checks: phase 10.7C `E2E_OK items=1`; phase 10.7D
  `E2E_OK`; both exit 0. Phase 3 HTTP workflow: 16/16 checks passed, exit 0.
- PDF hash before and after:
  `780bc81ecc1aa8d8f99c02f51c7178ead20123216515310ef3f229f41058a183`.
  Size and modification time are unchanged.
- Old-name audit before changes: 2945 case-insensitive occurrences in 632
  text files. After changes: 2889 occurrences in 620 files. The remaining
  occurrences classify as historical 1742, technical legacy 1087,
  intentional previous identity or remote 29, transition record 21, and
  intentional test reference 10. Unresolved active-branding defects: 0.

## Untracked backup files

The two untracked backup files in `scratchpad/phase10_2_backups/` (`api.py`
and `investigations.py`) remain untracked and untouched. The other scratchpad
backup snapshots and the memory-preservation backups were also left untouched.
