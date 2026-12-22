# INQORIS

**Collaborative Problem-Solving Infrastructure** — a programmable research
system for discovering, experimenting with and validating engineering
solutions.

Status: **research prototype, version 0.1**. Development only. Evaluation
remains closed. No paid APIs, no cloud services, no external repositories.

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
- A debugging demonstration on a synthetic target with three defects.
- A hidden-defect discovery demonstration using a differential oracle.
- A three-fixture generalization demonstration.
- 194 automated tests (standard library `unittest` only).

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
python -m unittest discover -s tests -t .          # 194 tests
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

Verified on 2026-12-12 with a clean worktree at commit `e83e327`
(Phase 2.9):

- `PYTHONPATH=src python -m unittest discover -s tests -t .` ran 171 tests,
  all pass.
- Core Phase 1 and Phase 2.1-2.9 commands work from a fresh checkout.

The following are **not** in the committed history and require the current
working tree:

- Phase 2.10, 2.11, 2.12 reports and the Phase 2.12 evidence layer changes
  (23 additional tests, 194 total).
- All files under `demos/` and `tests/fixtures/`.

So a fresh clone reproduces the core prototype but not the latest diagnostic
work or the demonstrations. This is a known gap until the working tree is
committed.

## Repository layout

| Path | Purpose |
| --- | --- |
| `research/` | Research notes, hypotheses, prior-art reviews, experiment protocols |
| `architecture/` | Architecture decisions and design documents |
| `experiments/` | Experiment definitions and recorded results |
| `benchmarks/` | Benchmark definitions and harnesses |
| `docs/` | User and contributor documentation |
| `src/chaosmind/` | Core Python package |
| `tests/` | 194 automated tests (`unittest`, standard library only) |
| `demos/` | Debugging, discovery and generalization demonstrations |
| `examples/` | Reserved for runnable examples |
| `plugins/` | Domain and model plugins |

## Architecture

The design is documented in [ARCHITECTURE.md](ARCHITECTURE.md) and
[architecture/DIAGNOSTIC_EVIDENCE_LAYER_V2.md](architecture/DIAGNOSTIC_EVIDENCE_LAYER_V2.md).
The implemented core covers the experiment-selection benchmark and the
diagnostic evidence layer v2 prototype. Hypothesis generation, model
backends, and real-code execution are not implemented.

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

## Tests

```bash
cd INQORIS
PYTHONPATH=src python -m unittest discover -s tests -t .
```

Expected: 194 tests collected; 192 pass and 2 optional skips without
Defects4J, 194 pass when Defects4J is configured via
CHAOSMIND_DEFECTS4J_DIR (on the current working tree).

## Limitations

- Synthetic fixtures only. No real repository validated.
- Licensed under the Apache License, Version 2.0 (see LICENSE).
- Continuous integration is configured in `.github/workflows/tests.yml`.
- Some documentation still describes an earlier design-only phase.
- Demos require the uncommitted working tree (see Fresh-checkout status).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The highest-value contributions are
prior-art reviews, experiment protocols, and small well-tested utilities.

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).

## Technical review

Detailed technical review: [research/CHAOSMIND_V0_1_TECHNICAL_REVIEW.md](research/CHAOSMIND_V0_1_TECHNICAL_REVIEW.md).
