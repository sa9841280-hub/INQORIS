# INQORIS

**Collaborative Problem-Solving Infrastructure** — a programmable research
system for discovering, experimenting with and validating engineering
solutions.

Previous identity: **CHAOSMIND**. See
[docs/IDENTITY_TRANSITION_CHAOSMIND_TO_INQORIS.md](docs/IDENTITY_TRANSITION_CHAOSMIND_TO_INQORIS.md)
for compatibility details and retained legacy identifiers.

Status: **research prototype / pre-release candidate, version 0.1.0rc9 (GitHub pre-release published; Linux CI green on Python 3.10 and 3.12)**
Download: [v0.1.0rc9 release page](https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc9)
(target RC date `2026-12-28`). Development and local/self-hosted use only.
No billing, no cloud service, and no live external model backend verified.

## What INQORIS is

INQORIS studies one narrow question on controlled tasks:

> When does information-guided experiment selection outperform logical
> falsification and simpler selection strategies, under heterogeneous
> experiment costs, outcome noise and different budgets?

The first application domain is software engineering and AI workflow
reliability. The long-term vision is general-purpose and extensible. See
[RESEARCH_CHARTER.md](RESEARCH_CHARTER.md) and [VISION.md](VISION.md).

## What currently works

- A deterministic task generator (48 tasks: 24 dev split, 24 eval split).
- Six pre-registered selection policies plus one exploratory policy.
- A follow-up `scripted_shuffled` baseline (Phase 1.1, exploratory only).
- An episode runner with an enforced budget.
- Metrics with bootstrap confidence intervals.
- A command-line interface (`inqoris`; the legacy `chaosmind` command remains available).
- A diagnostic evidence layer v2 prototype (`src/chaosmind/evidence_v2/`).
- A debugging demonstration on a synthetic target with three defects. The
  `SoftwareDebuggingDomain` adapter itself is static-only; dynamic target
  execution is disabled.
- A hidden-defect discovery demonstration using a differential oracle.
- A three-fixture generalization demonstration.
- A universal problem-solving core (domain-independent) with an engineering
  optimization demonstration and a parameter-estimation demonstration.
- Generic static reasoning primitives over source structure (`src/chaosmind/analysis/static_reasoning.py`).
- A program relationship graph and cross-file data-flow evidence
  (`src/chaosmind/analysis/program_graph.py`, `cross_file.py`).
- 2,109 automated tests in the last full suite run on `2026-12-28` (standard library `unittest` only; `OK (skipped=56)` with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, including optional/environment skips plus 18 dynamic repository-fixture tests that require `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1`).
- `SoftwareDebuggingDomain` performs static AST/source inspection only. It
  never imports target modules or executes caller-supplied target code.
- A fail-closed trust and sandbox layer. External workload execution is
  **disabled**. Synthetic evidence never establishes production trust and
  production authorization is disabled (see SECURITY.md).

## What has been experimentally demonstrated

- Phase 1: information-guided selection beats a strong scripted baseline on
  the held-out split at the medium budget. Full numbers in
  [research/PHASE_1_RESULTS.md](research/PHASE_1_RESULTS.md).
- Phase 1.1: the declared task order itself is unusually good; the
  cost-aware selector still wins against a shuffled baseline.
- Phase 2.4-2.12: a development-only diagnostic model study on Defects4J
  (Lang-28, Lang-63, Time-5) plus a local evidence layer v2 prototype.
  Decisions recorded per phase in `research/PHASE_2_*`.
- Debugging demo: SBFL surfaces 2 of 3 defects; the third (calc::divide) has
  no failing test and is invisible until discovery runs.
- Discovery demo: all 3 defects exposed by boundary-value and selected
  strategies; 23 failing tests in the combined suite.
- Generalization demo: all 3 defects exposed in all 3 fixtures by boundary
  and selected strategies (random misses 1 in dataproc).

All demonstrations use synthetic fixtures. No real repository has been
validated.

## What remains unproven

- No experiment on real code beyond a three-bug environment pilot.
- Mapping precision of the diagnostic model is unknown (no independent
  ground truth without dynamic tracing).
- SBFL threshold is uncalibrated.
- Hidden defects without a failing test are not detectable by coverage or
  SBFL alone.
- No calibrated accuracy claim is made for any diagnostic component.
- Licensed under the Apache License, Version 2.0 (see LICENSE).

## Requirements

- Python 3.10 or newer (3.12 used for development).
- No GPU, no internet, no API key, no language model, no paid service.
- Standard library only. No third-party Python packages are required.

## Install

Use the active command `inqoris`. The legacy `chaosmind` command and the
`chaosmind` Python import namespace remain available for compatibility. If
your local checkout folder still uses the old name, use that folder path here.

```bash
cd INQORIS
export PYTHONPATH=src            # Windows cmd: set PYTHONPATH=src
# optional editable install:
pip install -e .
```

## Reproduce the core benchmark

```bash
cd INQORIS
export PYTHONPATH=src
python -m unittest discover -s tests -t .          # 2,109 tests (56 skipped), last full run 2026-12-28
python -m inqoris list-tasks
python -m inqoris run-task --task dev-balanced-00
python -m inqoris run --splits dev --replicates 5
```

Reproducibility details: [docs/EXPERIMENT_REPRODUCTION.md](docs/EXPERIMENT_REPRODUCTION.md).

## Reproduce the demonstrations

Debugging demonstration:

```bash
cd INQORIS/demos/debugging_demo
python diagnose.py
python evaluate.py
python discover.py
python evaluate_discovery.py
```

Generalization demonstration:

```bash
cd INQORIS/demos/generalization_demo
python harness.py
python evaluate.py
```

Evidence Layer V2 tests:

```bash
cd INQORIS
PYTHONPATH=src python -m unittest tests.test_evidence_v2 -v
```

## Fresh-checkout status

As of `2026-12-26` (`git ls-files` check):

- `demos/` (40 files) and `tests/fixtures/` (205 files) **are** tracked in git.
- 428 additional docs/research files remain untracked in this working tree, so a
  fresh clone does not contain those untracked reports.
- See [docs/BASELINE_ASSESSMENT_2026-12-26.md](docs/BASELINE_ASSESSMENT_2026-12-26.md)
  and [docs/E2E_JOURNEY_2026-12-26.md](docs/E2E_JOURNEY_2026-12-26.md) for the
  current verified status.

## Repository layout

| Path | Purpose |
| --- | --- |
| `research/` | Research notes, hypotheses, prior-art reviews, experiment protocols |
| `architecture/` | Architecture decisions and design documents |
| `experiments/` | Experiment definitions and recorded results |
| `benchmarks/` | Benchmark definitions and harnesses |
| `docs/` | User and contributor documentation |
| `src/chaosmind/` | Core Python package |
| `tests/` | 2,109 automated tests (`unittest`, standard library only; 56 skipped, last full run `2026-12-28`; dynamic fixture class is opt-in) |
| `demos/` | Debugging, discovery and generalization demonstrations |
| `examples/` | Reserved for runnable examples |
| `plugins/` | Domain and model plugins |

## Architecture

The design is documented in [ARCHITECTURE.md](ARCHITECTURE.md) and
[architecture/DIAGNOSTIC_EVIDENCE_LAYER_V2.md](architecture/DIAGNOSTIC_EVIDENCE_LAYER_V2.md).
The implemented core covers the experiment-selection benchmark, the
diagnostic evidence layer v2 prototype, the collaborative platform API/UI,
operations/workflow execution, and static Python AST/cross-file analysis.
Live external model backends and arbitrary real-code execution remain
unverified or disabled (offline/mock adapters exist); see
[docs/BASELINE_ASSESSMENT_2026-12-26.md](docs/BASELINE_ASSESSMENT_2026-12-26.md).

## Evidence Layer V2

Location: `src/chaosmind/evidence_v2/`.

Modules:

- `evidence.py` — `EvidenceRecord` with provenance, suspiciousness,
  correlation metadata.
- `collection.py` — `StaticCollector`, `DynamicCollector`, `SBFLCollector`.
- `validation.py` — `validate_evidence`, `detect_contradictions`,
  `deduplicate_records`.
- `fusion.py` — `fuse` into per-(test, component) states with direct vs
  inferred edge tracking.
- `uncertainty.py` — `decide_state` with abstention.
- `audit.py` — `AuditTrail` with state and conflict counts.

Key rules:

- Missing evidence is not negative evidence.
- A structurally complete map is not a correct map.
- SBFL is marked correlated with dynamic coverage and never counts as
  independent confirmation.
- Abstention is a valid and preferred outcome.

## Cross-file reasoning

`src/chaosmind/analysis/program_graph.py` builds a source-located graph of
modules, imports, functions, calls, arguments, assignments and returns.
`src/chaosmind/analysis/cross_file.py` adds import-aware evidence chains and
reuses the Phase 6.6 evidence and ranking model. Unresolved imports and calls
stay explicit; no project code is executed.

```bash
PYTHONPATH=src python -m chaosmind.analysis.cross_file INPUT.json OUTPUT.json
```

`INPUT.json` must contain exactly `case_id`, `snapshot_root` and
`source_files`. See [docs/OPERATIONS.md](docs/OPERATIONS.md) for how
`code.review.static` invokes `analyze_program`.

## Tests

```bash
cd INQORIS
PYTHONPATH=src python -m unittest discover -s tests -t .
```

Last full suite run (`2026-12-27`, `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`,
`C:\Program Files\Git\usr\bin` on `PATH` for `openssl` in
`tests.test_phase10_7c`): `Ran 2039 tests in 494.759s`, `OK (skipped=56)`.
Skips include Docker integration tests (execution is disabled), Defects4J
environment tests, optional environment setup, symlink-unavailable tests,
and 18 dynamic repository-fixture tests in
`tests/test_diagnosis.py::TestDiagnosisBlind`. The dynamic fixture tests
execute repository-owned Python fixtures and require an explicit opt-in:

```bash
CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 \
  python -m unittest tests.test_diagnosis.TestDiagnosisBlind -v
```

The default suite and CI run with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`.
The dynamic class is not execution-free and is not part of security claims.

## Limitations

- Synthetic fixtures only. No real repository validated.
- Static analysis is supported where verified. It is bounded by file-size,
  total-input, line-count, AST-node, depth and project-file limits, and it
  rejects path/symlink escapes with explicit statuses. Arbitrary target
execution is disabled: `SoftwareDebuggingDomain` uses AST/source inspection
  only and never imports or executes target Python.
- Production workload execution is disabled. `DockerSandbox.run` and
  `FailClosedSandbox.run` return UNAVAILABLE and start no process. No live
  host or guest collector exists.
- `TrustDecision` is always synthetic and `authorizes_workload()` is always
  False. `AuthorizationGate.authorize` is disabled. Synthetic evidence cannot
  establish production trust.
- Manually constructed isolation reports are always unverified. No
  independently verified isolation boundary currently exists.
- `SimulatedSandbox` results are explicitly marked `simulated=True` and
  cannot be treated as production-trusted execution.
- The custom Ed25519 code is for offline verification only. It is pure Python
  and is not claimed to be constant-time.
- In-process checks (grant snapshots, channels, object identity) are
  application safeguards, not a security boundary against malicious
  same-process code.
- The project is not production-ready.
- Licensed under the Apache License, Version 2.0 (see LICENSE).
- Continuous integration is configured in `.github/workflows/tests.yml`.
- Some documentation still describes an earlier design-only phase.
- Demos are tracked in git; 428 docs/research files remain untracked in this
  working tree (see Fresh-checkout status).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The highest-value contributions are
prior-art reviews, experiment protocols, and small well-tested utilities.

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).

## Technical review

Detailed technical review: [research/CHAOSMIND_V0_1_TECHNICAL_REVIEW.md](research/CHAOSMIND_V0_1_TECHNICAL_REVIEW.md).

## Current security status

The tracked current status summary lives in
[docs/BASELINE_ASSESSMENT_2026-12-26.md](docs/BASELINE_ASSESSMENT_2026-12-26.md)
and [docs/PROJECT_STATE.md](docs/PROJECT_STATE.md). Historical reports in
`research/` are retained for audit history and may contain superseded claims.

First customer runbook: docs/FIRST_CUSTOMER_RUNBOOK.md
