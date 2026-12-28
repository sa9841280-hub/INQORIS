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
git clone https://github.com/sa9841280-hub/INQORIS.git INQORIS
cd INQORIS
```

The remote repository is named INQORIS, matching the active project identity.
The local checkout also uses the INQORIS identity.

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

Last full suite run (`2026-12-27`, with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`
and `openssl` on `PATH`): `Ran 2039 tests in 494.759s` and `OK (skipped=56)`
(Docker integration, Defects4J, optional setup, symlink-unavailable tests,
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

## See and run executions from the command line

Use the `executions` command group. Each subcommand takes `--db` (default: `CHAOSMIND_DB_PATH`, then `CHAOSMIND_PLATFORM_DB`, then `chaosmind_platform.db`), the same database as the platform server.

```bash
python -m chaosmind.cli executions list --project <project-id> [--status queued|running|succeeded|failed|unknown|cancelled] [--limit N] [--db <path>]
python -m chaosmind.cli executions show <execution-id> [--db <path>]
python -m chaosmind.cli executions retry <execution-id> [--db <path>]
python -m chaosmind.cli executions run-once --project <project-id> [--threads N] [--limit N] [--db <path>]
```

`list` prints one line per row with short id, status, attempt/max, created_at and failure_code (`-` when none). `show` prints the row keys and the request, result and error JSON. `retry` uses the existing retry path on a failed row. `run-once` drains queued rows once and prints the worker stats dict.

Exit codes: `0` success, `1` execution or project not found, `2` invalid input (bad id, bad status, bad number), `3` refused because of a conflict or a retry limit. Errors print one sentence on stderr.

Worked example from a fresh database to a succeeded row (bash):

```bash
export PYTHONPATH=src
DB=inqoris_demo.db
rm -f "$DB"
read PROJECT EXECUTION <<< "$(python - <<'PY'
import json
from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService
svc = PlatformService(db_path="inqoris_demo.db")
reg = svc.register("demo", "demo@example.com", "password123")
project = svc.create_project(reg["user"]["id"], "Demo Project", visibility="private")
api = PlatformAPI(svc)
status, _, body = api.dispatch(
    "POST", "/api/projects/%s/executions" % project["id"],
    headers={"Authorization": "Bearer " + reg["token"],
             "Content-Type": "application/json"},
    body=json.dumps({"domain": "software_debugging", "request": {},
                     "idempotency_key": "demo-1", "max_attempts": 3}).encode())
execution = json.loads(body.decode())
print(project["id"], execution["id"])
svc.close()
PY
)"
python -m chaosmind.cli executions list --project "$PROJECT" --db "$DB"
# abcdef12  queued     0/3  2026-12-24T00:00:00Z  -
python -m chaosmind.cli executions run-once --project "$PROJECT" --db "$DB"
# {"claimed": 1, "failed": 0, "recovered": 0, "skipped": 0, "succeeded": 1, "timed_out": 0}
python -m chaosmind.cli executions show "$EXECUTION" --db "$DB"
# status: succeeded, workflow_id: <id>, Request: {}, Result: {...}, Error: -
```

`retry` applies to failed rows only; a failed row under its attempt limit is accepted and run again. A row in `unknown` state is refused with exit code 3.

## Executions in the web page

The web page served by `python -m inqoris serve` has an Executions section. Enter a project id, choose a status, click Refresh to list rows, and click Retry on a failed row.

To check this section in a real browser with no extra libraries, start Chrome headless with a remote debugging port, then run the Node script (Node 24 or later):

```bash
"/c/Program Files/Google/Chrome/Application/chrome.exe" --headless=new --remote-debugging-port=9222 --user-data-dir=<temp dir> --no-first-run --disable-gpu about:blank &
node scripts/ui_check.mjs --cdp http://127.0.0.1:9222 --url http://127.0.0.1:8000 --project <project-id> --user <username> --password <password> [--screenshot <path>]
```

The script signs in, opens the Executions tab, fills the project field with the project id, clicks Refresh, prints the table HTML and row count, clicks Retry on a failed row, and exits non-zero if any step fails.

## Platform status page

Signed-in operators can open `GET /status` to read the counts from `/api/metrics`
on one page: package and schema version, uptime, user, organization, project and
workspace counts, pending verification tokens, execution counts by state, rate
limiter backend and bucket count, sandbox flag, and email transport.

## Where to read next

- [BENCHMARK_GUIDE.md](BENCHMARK_GUIDE.md) — the task model and the metrics in detail.
- [ALGORITHM_DESIGN.md](ALGORITHM_DESIGN.md) — the mathematics and its limits.
- [EXPERIMENT_REPRODUCTION.md](EXPERIMENT_REPRODUCTION.md) — rerunning a published result.
- `../research/PHASE_1_BENCHMARK_SPEC.md` — the pre-registered design.

## Current security status

See [BASELINE_ASSESSMENT_2026-12-26.md](BASELINE_ASSESSMENT_2026-12-26.md) for
the tracked current security and capability status. Historical reports are not
authoritative.

## First run

After installing the package, create the database and check readiness:

```bash
inqoris init --db chaosmind_platform.db
inqoris doctor --db chaosmind_platform.db
```

The first command prints `initialised ... schema 33`. The second prints `ready`
with exit code `0`. To start the server:

```bash
inqoris serve --host 127.0.0.1 --port 8000 --db chaosmind_platform.db
```


## API keys

API keys can also be managed from the signed-in web page.

Create a revocable key for a script or customer:

```bash
inqoris apikey create --db chaosmind_platform.db --user you@example.com --name my-key --scope read
```

The key is printed once. Use it as `Authorization: Bearer <key>`. List or revoke with
`inqoris apikey list` and `inqoris apikey revoke`.
