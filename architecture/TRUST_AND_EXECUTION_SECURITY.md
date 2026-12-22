# Trust, evidence and execution security status

Status: research prototype. Not production-ready.

## Execution

- External workload execution is disabled. `DockerSandbox.run` and
  `FailClosedSandbox.run` return `UNAVAILABLE` and never call a backend
  execution method. `FailClosedSandbox` does not consume a grant.
- `SoftwareDebuggingDomain` is static-only. It reads source text and parses
  AST; it never imports target modules, modifies module search paths, or
  executes caller-supplied target functions. Source analysis is bounded and
  returns explicit statuses for oversized files, excessive lines or AST
  depth/node counts, invalid UTF-8, null bytes, syntax errors, missing files
  and rejected path/symlink escapes.
- No execution ticket exists. Authorization cannot activate execution.

## Evidence and trust decisions

- `TrustDecision.synthetic` is always `True`; `authorizes_workload()` always
  returns `False`. No production trust anchor or live collector exists.
- `decide` cannot promote synthetic evidence through a caller flag.
- `EvidenceLog.append` rejects caller-asserted channel authentication.
  Missing, failed and derived records are not marked authenticated.
- `EnvironmentVerifier` refuses `allow_unauthenticated=True`, rejects
  non-synthetic issuers, and accepts only a concrete `ProvenanceIssuer`
  instance (not duck-typed or subclassed issuers). Verifier logs are sealed
  after verification. Historical serialized authentication labels are marked
  untrusted (`labels_trusted=False`) and cannot produce a trusted decision.
- Decisions bind the exact canonical evidence digest. Manifest checks return
  defensive copies, and manifest hashes recompute from current content.
- `Manifest.checks` and evidence mutation regressions are covered by tests.

## Authorization lifecycle

- `AuthorizationGate.authorize` always raises `TrustUnavailable`; production
  grant issuance is disabled.
- `AuthorizationGate.consume` uses only the gate clock, has no public `now`
  override, rejects malformed grants with `TrustDenied`, checks the immutable
  issuance snapshot, prunes expired issue entries and is single-use.
- State is in memory and gate-local. There is no cross-process replay claim.
- Same-process checks are not a security boundary against malicious
  same-process code.

## Isolation and simulation

- `IsolationReport.from_controls` always returns an unverified report.
  Manually constructed reports cannot verify or match.
- `verify_isolation` and `get_verified_isolation_report` run no probes and
  return unverified reports.
- `SimulatedSandbox` marks every result `simulated=True` and its
  `is_simulated` status is read-only. `GenericDebuggingDomain` accepts only an
  exact `SimulatedSandbox` with `allow_simulation=True`, rejects arbitrary
  injected sandboxes (including with `trusted_sandbox=True`) and sets
  `execution_available=False` for simulation.
- Negative process/listener/route counts are rejected. An empty mount
  allowlist denies every observed mount.

## Residual limits

- No independently verified isolation boundary exists.
- No independent authenticated provenance collector exists.
- Pure-Python Ed25519 and SHA-256 chains are integrity aids, not host trust
  proof.
- Repository-contained demos and benchmark harnesses can run their own fixed
  fixtures when invoked manually; they are not production APIs.
