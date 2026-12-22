# Security baseline v1

This directory holds the versioned security baseline for the dedicated
execution distribution.

## Files

- `manifest.example.json`: schema template only. It has **no approval**
  (`"approval": null`) and it does not describe an approved environment. It
  must not be used to authorize execution.

## Rules

- A baseline becomes authoritative only when a signed approval names its exact
  `manifest_sha256`, `baseline_id`, `baseline_version` and one `run_nonce`.
  The signature key must be pinned in a trust store named by
  `CHAOSMIND_TRUST_STORE`. There is no default key and no unsigned fallback.
- `baseline_version` is monotonic. A trust store can pin a minimum accepted
  version per baseline id to block rollback.
- The repository copy, the host copy and the guest copy are compared by the
  verifier. Matching bytes do not create independence.
- The current host ACL of `C:\WSL\chaosmind-exec` allows `Authenticated Users`
  to modify the VHDX. Until that is fixed, the host anchor is weak.
- The example manifest expects `network.mode = "none"`. The real environment
  currently uses NAT, so it would fail verification. That is intentional: an
  unverified environment must not look approved.
- No bootstrap script is implemented yet; `bootstrap.script_sha256` is a
  placeholder.
