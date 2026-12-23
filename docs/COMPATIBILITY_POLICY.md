# INQORIS compatibility policy

INQORIS is the active product name. Several technical identifiers keep the older
`chaosmind` spelling so that existing code, data and tooling keep working. This
policy records what is stable and what may change.

## Stable identifiers

| Identifier | Value | Status |
| --- | --- | --- |
| Python namespace | `chaosmind` | Stable. Do not rename |
| Product name | INQORIS | Active |
| CLI command | `inqoris` | Active |
| Legacy CLI command | `chaosmind` | Stable alias |
| Default database file | `chaosmind_platform.db` | Stable |
| Environment variable prefix | `CHAOSMIND_` | Stable |
| Legacy API prefix | `/api` | Stable |
| Public API prefix | `/api/v1` | Versioned |
| Distribution name | `inqoris` | Active |

## Schema versions

| Schema | Version | Where |
| --- | --- | --- |
| Platform | 24 | `collab/migrations.py` |
| Agent | 1 | `collab/agent_schema.py` |
| Extension | 1 | `collab/extension_schema.py` |

A schema change adds a migration and a new version. It never edits an applied
migration. The extension schema creates two tables on first use, so an existing
database upgrades without a data migration.

## Storage and evidence

- Evidence, investigation records, orchestration runs and audit events are
  append-only by design. Nothing in Phase 16 rewrites a stored record.
- Stored orchestration results keep their digest. The Phase 15.1 determinism fix
  sorted `needs_human` by content; results stored before it can differ in that
  field only.
- `scratchpad/` stays ignored. It holds generated databases and federation
  installation keys.

## Test gates

- The full suite runs with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0` by default.
  Eighteen diagnosis tests need `=1` and execute repository code.
- Twenty-five sandbox tests need a Docker backend. Without it the product
  refuses to execute code, which is the fail-closed behaviour those tests check.
- Symlink, FIFO, real-model and Defects4J tests stay gated by their environment.
- The Phase 15.1 report records the exact reasons and counts of the 56 skips.

## Client compatibility

- An SDK release keeps the method names, argument names and model field names
  it published for a given API version. A removal needs a new SDK major version.
- An HTTP route inside `/api/v1` may gain fields. It may not remove or retype
  them without `v2`.
- The legacy `/api` surface follows the same rule as `v1`: additive changes
  only.

## Data that must not be committed

- `scratchpad/` (generated `.db`, `-wal`, `-shm` files, federation private keys)
- Personal or provider credentials
- Temporary exports and logs

`.gitignore` ignores `scratchpad/`, `*.db-wal` and `*.db-shm`.
