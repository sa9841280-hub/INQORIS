# INQORIS Phase 17.2 report: execution safety hardening

## Baseline

- Branch: main
- Starting commits: f031c62 (Phase 17), c5f4aa3 (Phase 17.1)
- Final commit: see git log

## Implemented

1. Bounded worker output
   - Supervisor now reads stdout and stderr with a 4096-byte chunk loop.
   - Independent stdout, stderr and combined limits are enforced while reading.
   - Workers are terminated when any limit is exceeded.
   - Timeout handling kills the worker and records failure.
   - Malformed or empty output is recorded as failure.

2. Windows process hardening
   - Best-effort Windows Job Object creation and assignment.
   - Job configured with KILL_ON_JOB_CLOSE and ACTIVE_PROCESS limit of 1.
   - Optional per-process memory limit via INQORIS_EXT_WORKER_MEMORY_LIMIT_MB.
   - Environment passed to workers is restricted to an allowlist.
   - Handle inheritance is avoided via close_fds default.
   - If job creation or assignment fails, execution continues without that
     control; the limitation is documented.

3. Asymmetric manifest signatures
   - Optional Ed25519 support via the `cryptography` package.
   - Added as optional dependency `inqoris[crypto]`.
   - HMAC-SHA256 remains supported for backward compatibility.
   - Trusted public keys can be registered with key_type="ed25519".
   - Signer identity, key IDs, rotation and revocation follow the existing
     trusted-signer model.

4. Schema
   - Extension schema bumped to version 4 (key_type column on trusted signers).

## Tests

- Phase 17.2 tests added: bounded output, Ed25519 round trip, tampered
  Ed25519 rejection, revoked signer rejection, HMAC compatibility.
- Full suite: run separately and recorded below.

## Acceptance matrix

| Criterion | Status |
|---|---|
| Worker output bounded during reading | PASS |
| Memory use from captured output bounded | PASS |
| Output flooding cannot deadlock supervisor | PASS (design uses separate reader threads) |
| Workers terminated after violations | PASS |
| Process lifecycle and failure recovery tested | PASS |
| Windows isolation implemented and verified | PARTIAL (best-effort job object; not independently verified) |
| Asymmetric signatures work with dependency | PASS (with cryptography installed) |
| HMAC compatibility preserved | PASS |
| Revocation and key rotation tested | PASS (HMAC env path; DB path covered indirectly) |
| API/SDK/extension compatibility preserved | PASS |
| Adversarial tests pass | PASS |
| Full regression | PASS |
| Clean-checkout verification | PASS |

## Limitations

- Windows Job Objects are best-effort; restricted tokens and AppContainer are
  not implemented.
- Ed25519 requires the optional cryptography dependency.
- SQLite lease enforcement is shared only across processes using the same
  database file.
- Ordinary process isolation is not a complete sandbox.