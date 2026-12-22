# Getting started

This page gets a beginner from a fresh clone to a first result in about five minutes.

## What you need

- Python 3.10 or newer. Python 3.12 was used to develop and run the benchmark.
- No GPU, no internet connection, no API key, no language model, no paid service.
- Nothing else. The package uses the Python standard library only.

Check your version:

```bash
python --version
```

## Step 1 — get the code

```bash
git clone https://github.com/sa9841280-hub/CHAOSMIND.git INQORIS
cd INQORIS
```

The remote repository keeps its CHAOSMIND name until the owner approves a
remote rename. The local checkout uses the active INQORIS identity.

## Step 2 — make the package importable

The code lives in `src/chaosmind/`, so Python must be told where to look. Pick one of these.

**Option A — set `PYTHONPATH` for the session (no install):**

```bash
# Linux, macOS, Git Bash
export PYTHONPATH=src

# Windows cmd.exe
set PYTHONPATH=src

# Windows PowerShell
$env:PYTHONPATH = "src"
```

**Option B — install in editable mode (needs pip):**

```bash
pip install -e .
inqoris list-tasks
```

Option A is enough. Option B also gives you the short `inqoris` command.

## Step 3 — check that the tests pass

```bash
python -m unittest discover -s tests -t .
```

You should see `Ran 776 tests` and `OK` (54 skips in this environment (last independently verified figures; actual counts may differ):
Docker integration, Defects4J, optional setup, one unavailable symlink test,
and 18 dynamic repository-fixture tests that are skipped unless
`CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1`). All tests are standard-library
`unittest` tests. The dynamic fixture class executes repository-owned Python
fixtures only when explicitly opted in; it is not execution-free. Passing
unit tests do not prove OS-level isolation.

## Step 4 — look at the tasks

```bash
python -m inqoris list-tasks
```

This prints 48 tasks: 24 on the `dev` split and 24 on the `eval` split. Each row shows the number
of competing explanations (`H`), the number of experiments (`E`), the noise level, the cost spread
and the medium budget.

## Step 5 — run one task

```bash
python -m inqoris run-task --task dev-balanced-00
```

You get one line per policy:

```
eig_cost_aware         experiments= 2 cost=  2.57/6.00 stop=threshold      diagnosis=h03 correct=True ...
```

Read it as: how many experiments the policy ran, what it cost, why it stopped, what it concluded,
whether that was right, and how long the policy spent thinking.

## Step 6 — run the whole benchmark

```bash
python -m inqoris run --splits dev --replicates 5
```

This takes a few seconds. It writes the results to `experiments/phase1/run-<timestamp>/`.

## Step 7 — build the report

```bash
python -m inqoris report --results experiments/phase1/run-<timestamp>
```

The report is written next to the results as `report.md`.

## What the numbers mean

- **BCCT** — budget-censored cost to threshold. Lower is better. A run that never resolves its
  task is charged the whole budget.
- **resolved** — the fraction of runs where the probability on the true explanation reached the
  threshold before the budget ran out.
- **95% CI** — a bootstrap interval over the 24 tasks. If it contains zero, the difference is not
  evidence of anything.

See [BENCHMARK_GUIDE.md](BENCHMARK_GUIDE.md) for the full metric list.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `ModuleNotFoundError: chaosmind` | `PYTHONPATH` not set | Do step 2 |
| `Ran 0 tests` | Wrong discovery root | Run `python -m unittest discover -s tests -t .` from the repo root |
| `unknown split 'd'` | The `--splits` value was parsed as letters | Use `--splits dev` (one name, or a comma list) |
| Report says `no summary.json` | The directory has no run in it | Check the run id printed by `run` |



## Unified problem-solving interface

List available domains:

```bash
python -m inqoris domains
```

Run a domain through the universal core:

```bash
python -m inqoris solve --domain engineering --seed 1
python -m inqoris solve --domain scientific --seed 1
python -m inqoris solve --domain software_debugging --seed 1
```

Each run writes a JSON and a Markdown report to `out/`.

The `software_debugging` domain is static-only. It inspects source with AST
parsing and never imports or executes target code. Dynamic test outcomes are
unavailable by design.



## Debug a local Python project

```bash
python -m inqoris debug --project <path>
```

This ingests the project and checks sandbox availability. External workload
execution is disabled globally; production authorization is also disabled
because no independent trust anchor exists. The command refuses execution
and writes a trust-unavailable report. No host execution occurs.

## Where to read next

- [BENCHMARK_GUIDE.md](BENCHMARK_GUIDE.md) — the task model and the metrics in detail.
- [ALGORITHM_DESIGN.md](ALGORITHM_DESIGN.md) — the mathematics and its limits.
- [EXPERIMENT_REPRODUCTION.md](EXPERIMENT_REPRODUCTION.md) — rerunning a published result.
- `../research/PHASE_1_BENCHMARK_SPEC.md` — the pre-registered design.

## Current security status

See `research/FINAL_REMEDIATION_COMPLETION_DECISION.md` for the current
authoritative security status. Historical reports are not authoritative.
