# Reproducing an experiment

Every published number in this repository can be rebuilt from the repository, offline, on a
laptop.

## 1. The full confirmatory run

```bash
export PYTHONPATH=src            # Windows cmd: set PYTHONPATH=src
python -m inqoris run --splits dev,eval --replicates 30 --out experiments/phase1
python -m inqoris report --results experiments/phase1/<run-id>
```

`<run-id>` is printed at the end of the `run` command and is stored in `manifest.json`.

Expected wall clock on an ordinary desktop without a GPU: under one minute. The 2026-12-11
confirmatory run took the time recorded in its `manifest.json`.

## 2. What makes it reproducible

| Mechanism | Where |
| --- | --- |
| Fixed master seed `20260101` for task generation | `benchmark/generator.py` |
| Task ids derived from the split, family and index | `benchmark/generator.py` |
| Replicate seeds derived by SHA-256 from task, policy, budget and replicate | `reproducibility/seeding.py` |
| One `random.Random` stream per episode, seeded from that value | `experiments/runner.py` |
| Deterministic tie-breaking in every policy | `policies/*.py` |
| Fixed bootstrap seed for every interval | `evaluation/stats.py` |
| Environment fingerprint in `manifest.json` | `reproducibility/seeding.py` |

Two runs with the same specification produce identical `runs.csv` files. This is checked by the
test suite (`tests/test_runner.py::TestReproducibility`) and can be checked by hand:

```bash
python -m inqoris run --splits dev --replicates 2 --out /tmp/a --run-id a
python -m inqoris run --splits dev --replicates 2 --out /tmp/b --run-id b
diff /tmp/a/a/runs.csv /tmp/b/b/runs.csv && echo "identical"
```

The `run_id` appears in a column, so compare after stripping it:

```bash
cut -d, -f2- /tmp/a/a/runs.csv > /tmp/a.csv
cut -d, -f2- /tmp/b/b/runs.csv > /tmp/b.csv
diff /tmp/a.csv /tmp/b.csv && echo "identical apart from the run id"
```

## 3. Reproducing one number

Pick a row of `runs.csv`. It contains the task id, the policy, the budget level and the seed, which
is everything needed to replay that exact episode:

```bash
python -m inqoris run-task --task dev-noisy-01 --policy eig_cost_aware --budget-level medium
```

The `run-task` command derives its seed from the task, the policy, the level and `--seed` (which
is a replicate index, not a raw seed). Use `--seed` equal to the replicate index of the row to get
the same episode. The full trace, including every posterior, is in `runs.csv` under `experiments`
and `outcomes`, and can be read again with the posterior code in `hypotheses/posterior.py`.

## 4. Files written by a run

| File | Content |
| --- | --- |
| `runs.csv` | One row per run: task, policy, seed, counts, cost, overhead, stop reason, diagnosis, correctness, experiment and outcome sequence |
| `summary.json` | Aggregates, intervals, comparisons, calibration, per-family table, task catalogue |
| `manifest.json` | Run id, spec, wall clock, environment fingerprint, the command to rerun |
| `report.md` | Human-readable tables generated from `summary.json` |

Nothing is overwritten. A second run with the same `--run-id` would overwrite, so use the default
timestamped directory unless you are deliberately re-running.

## 5. Checking that the environment is comparable

`manifest.json` records:

```json
"environment": {"python": "3.12.10", "implementation": "CPython", "platform": "Windows-11-...", "machine": "AMD64"}
```

A different Python minor version can change floating-point tie-breaking in rare cases, and a
different platform can change wall-clock measurements. The *decisions* are not expected to change,
because no policy depends on timing. Timing comparisons across machines are not meaningful.

## 6. Rerunning the tests

```bash
python -m unittest discover -s tests -t .
```

194 tests, no network, no fixtures on disk. A failure here means the recorded results should not
be trusted until it is understood.

## 7. Rules for new results

- Keep failed runs. They are rows with `stop_reason=error` and they count as failures to resolve.
- Never edit a saved result to improve it. Produce a new run and describe what changed.
- Record a change to the design in the amendments table of
  `research/PHASE_1_BENCHMARK_SPEC.md` before looking at the new numbers.
- If a change is made after seeing a result, say so in the results document.
