# Security Policy

INQORIS is a research prototype. It does not execute untrusted workloads.
It is not production-ready.

## Current execution posture

External workload execution is **disabled**.

- `DockerSandbox.run` always returns `UNAVAILABLE`. It starts no container and
  calls no Docker or WSL command.
- `FailClosedSandbox` checks policy, then returns `UNAVAILABLE`. It never
  consumes an authorization grant and never calls a backend execution method.
- `SoftwareDebuggingDomain` is static-only. It parses source text with `ast`
  and never imports target modules, changes module search paths, or executes
  caller-supplied target code. Dynamic test outcomes are explicitly
  unavailable. Parsing is bounded by documented file-size, total-input,
  line-count, AST-node, depth and project-file limits; path and symlink
  escapes are rejected with explicit statuses rather than clean results.
- There is no execution ticket. An importable Python object is not a security
  boundary.
- The WSL root runtime is disabled. No code mounts Windows drives.
- `get_sandbox` and `get_privileged_sandbox` return unavailable sandboxes and
  run no probe.
- Isolation verification is unsupported. `verify_isolation` returns an
  unverified report and runs no probe. `IsolationReport.from_controls` cannot
  produce a verified report or match a backend/policy binding.
- No live host or guest collector exists.

## Trust and evidence posture

- `TrustDecision.synthetic` is always `True`. `authorizes_workload()` always
  returns `False`. Direct construction with `synthetic=False` raises
  `ValueError`.
- `decide(..., synthetic=False)` cannot promote evidence: the result remains
  synthetic and non-authorizing.
- `AuthorizationGate.authorize` is explicitly disabled and raises
  `TrustUnavailable`; no production grant can be issued.
- `AuthorizationGate.consume` uses only the gate's trusted clock. It has no
  public `now` override. A grant must be the exact object issued by that gate,
  must match its issuance snapshot (mutation of a frozen grant is rejected),
  must be unexpired and workload-bound, and is single-use. Malformed grants
  raise `TrustDenied`, not arbitrary exceptions.
- Grant state is in memory and gate-local. There is no cross-process replay
  protection claim.
- `EvidenceLog.append` does not accept caller-asserted channel authentication.
  `EnvironmentVerifier` requires a concrete `ProvenanceIssuer` instance
  (duck-typed and subclass issuers are rejected), refuses
  `allow_unauthenticated=True` and `synthetic=False`, and fails closed on
  malformed observations, timestamps and measurements. Evidence deserialized
  from JSONL is marked `labels_trusted=False`; historical authentication
  labels are not trusted by `decide`. Nested evidence payloads are copied and
  `validate_decision_evidence` recomputes digests and can re-run the decision
  check.
- Missing, rejected and derived observations are not marked
  `channel_authenticated=True`. Verifier logs are sealed after verification;
  decisions bind the canonical evidence digest.
- `Manifest.checks` returns defensive copies. `Manifest.hash_matches()` and
  `computed_sha256` recompute from current canonical content.
- Synthetic evidence can produce a `TRUSTED` test state, but it remains marked
  `synthetic=True` and never authorizes a workload.
- `ProvenanceIssuer(synthetic=False)` and `Channel(..., synthetic=False)` are
  disabled. Provenance channels are process-level objects and are not an
  independent trust anchor.

## Isolation and simulation

- `IsolationReport.from_controls` always returns an unverified report. A
  manually constructed report cannot establish real isolation.
- `verify_isolation` and `get_verified_isolation_report` return empty
  unverified reports without running probes.
- `SimulatedSandbox` sets `simulated=True` on results. It never implies a real
  workload ran. `SimulatedSandbox.is_simulated` is read-only.
  `GenericDebuggingDomain` accepts only an exact `SimulatedSandbox` with
  `allow_simulation=True`; `trusted_sandbox=True` always raises `ValueError`,
  subclasses and arbitrary injected objects are rejected, and
  `execution_available` remains `False`.
- Negative process and listener counts are rejected as invalid measurements.

## What each control is, and is not

1. **Application-level authorization.** `AuthorizationGate` validates grants
   for future use, but production grant issuance is disabled. Object
   identity, snapshots and clock checks are application logic. They do not
   stop malicious code that controls the Python process.
2. **Same-process programming safeguards.** Object identity checks, private
   names and duck-typing checks are programming safeguards. They are not
   security boundaries. Code in the same process can import module names,
   subclass classes and call internals.
3. **Cryptographic integrity.** Ed25519 signatures and SHA-256 hashes detect
   modification. They do not prove who controls the machine. The pure-Python
   Ed25519 code is experimental and is not claimed to be constant-time.
4. **Independently authenticated provenance.** Not implemented. Provenance
   channels are process-level objects. A synthetic channel or fixture is
   marked `synthetic` and production channels are disabled. A real anchor
   outside the untrusted process is required.
5. **OS-enforced isolation.** Not established. No verified sandbox exists.
   Same-process checks are not an isolation boundary.
6. **Host-level security boundary.** Not established. WSL shares the Windows
   kernel. A Docker daemon reachable from the calling process is a privileged
   host runtime.

## Trust limitations

- The trust store is plain JSON at `CHAOSMIND_TRUST_STORE`. A host
  administrator can replace it. It is not an independent trust anchor.
- Grant single-use state is in memory and gate-local. Cross-process replay is
  not prevented.
- Acceptance of a `TRUSTED` state with synthetic fixtures is a test outcome,
  not proof that a real environment is trusted.
- Production authorization is disabled because no independent trust anchor
  exists. This is an intentional `UNAVAILABLE` state, not a temporary bypass.
- Repository-contained demo scripts under `demos/` and benchmark harnesses
  under `benchmarks/` can still run their own fixed local fixtures when
  invoked manually. They are not reachable from the production package, CLI,
  or public debugging domain APIs. Do not run them with untrusted targets.
- The default unit test suite is execution-free for production target code,
  but it is not completely execution-free: `tests/test_diagnosis.py::
  TestDiagnosisBlind` dynamically imports and executes repository-owned
  Python fixtures in-process. It is skipped unless
  `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1`, and CI sets that variable to `0`.
  Benchmark harness helpers require the same opt-in. These fixtures are not
  external targets and are not part of any security claim.

## Threat model

The controls protect against accidental misuse, forged grant objects,
mutated or replayed or expired grants, modified workload fingerprints,
caller-asserted authentication, mutable manifest/evidence state, direct
backend calls through the public API, simulation confusion and misleading
isolation claims. They do not protect against arbitrary malicious code running
in the same Python process, a compromised host, a replaced trust store, a
privileged Docker daemon, or an attacker who can rewrite all local evidence.

## Reporting a vulnerability

Report privately through GitHub's **Report a vulnerability** feature. Do not
open a public issue for a security problem.

## Out of scope

- Issues that require an already-compromised machine.
- Model output quality. That is a research result, not a vulnerability.

## Current security status

The tracked current status summary lives in
[docs/BASELINE_ASSESSMENT_2026-12-26.md](docs/BASELINE_ASSESSMENT_2026-12-26.md)
and [docs/OPERATIONS.md](docs/OPERATIONS.md). Historical security reports are
retained for audit history and may contain superseded claims.
