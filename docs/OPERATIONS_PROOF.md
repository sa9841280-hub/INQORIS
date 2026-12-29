# Round 117 operations proof

Date: 2026-12-28.

## Scope and limits

- Sample project: `examples/sample_project/` with 4 files (`app.py`, `db.py`,
  `helpers.py`, `README.md`) and 5 planted defects. Size: about 60 lines of
  Python. It is demo data only; it is not a benchmark of real-world coverage.
- The static review analyzer (`analyze_program`) targets structural and
  cross-file type/argument relationships, not security patterns. The 5 planted
  defects (hardcoded secret, `shell=True`, `eval`, SQL string interpolation,
  swallowed exception) are not among the evidence types it emits. Therefore the
  run reports 0 findings and 0 matches against the planted defects. This is
  recorded as a limitation, not a redesign.
- No version bump, release, tag, branch, reset, or clean. Schema stays 36.
- No new runtime dependency, external service, or live AI.

## Server

Command:

```
rm -f /tmp/round117.db /tmp/round117.db-*
/tmp/inqoris-venv/Scripts/python -m inqoris serve --db /tmp/round117.db --host 127.0.0.1 --port 8123 --storage /tmp/round117-uploads
```

Server log lines (from the running process stdout):

```
INQORIS collaborative platform listening on http://127.0.0.1:8123
Database: <temp>/round117.db
Storage: <temp>/round117-uploads
Press Ctrl+C to stop.
```

Built wheel: `inqoris-0.1.0rc9-py3-none-any.whl` installed into `/tmp/inqoris-venv`.
Sample root used for allowed-root confinement:
`C:/Users/austi/AppData/Local/INQORIS/sample_project` (inside the INQORIS user data folder).

## Operations run

Client script: `/tmp/round117_client_fixed.py` (normal HTTP API, no stubs).

| Operation | Run id | Final status | Findings |
|---|---|---|---|
| `code.review.static` | `b076e362-2f11-461f-aa24-7ccc88c6697b` | succeeded | 0 |
| `code.review.report` | `e4fcaead-ec97-4a7e-9109-8394eab56a4a` | succeeded | 0 |
| `workflow.code.review` | `9e94b360-bbf9-49f9-8d4c-b79618068ec7` | succeeded | 0 |

Refusal proof (root `C:/Windows`): run id `eab82d0c-fc7d-4909-bdfa-ae5e3593eede`,
final status `failed`, error `root is outside the allowed analysis roots`.

## Workflow chaining

Steps for `9e94b360-bbf9-49f9-8d4c-b79618068ec7` (from `/api/executions/{id}/steps`):

1. `review` / `code.review.static` / succeeded
2. `report` / `code.review.report` / succeeded

The report step consumed the review step output (0 findings) and wrote:

- Report path: `<localappdata>/INQORIS/sample_project/code-review-...md`
- Report size: 285 bytes
- Workflow report path: `<localappdata>/INQORIS/sample_project/code-review-...md`
- Workflow report size: 280 bytes

Because there are 0 findings, the "links every finding to a file and a line"
claim holds vacuously; the report still records root, file count, and provenance.

## Browser proof

Headless Chrome 1366x768 over CDP (port 9223), Node 24 script:
`/tmp/round117_browser.mjs`. Signed in as `browser117`, started
`workflow.code.review` from the UI against the sample project root, watched it
reach `succeeded`, opened result and report view.

- Console error count: 0
- HTTP 500 response count: 0
- Screenshots:
  - `docs/evidence/round117-workflow-complete.png`
  - `docs/evidence/round117-report.png`

## Tests

Full suite:

```
CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .
```

with `C:\Program Files\Git\usr\bin` on PATH:

```
Ran 2172 tests in 858.091s
OK (skipped=57)
```

Exit code: 0.

## Evidence classification

- Proven by command: server start, HTTP run ids/statuses, refusal failure, report
  file path and size, test line.
- Proven by test: full suite pass.
- Proven by browser: screenshots, console error count 0, HTTP 500 count 0.
- Not proven: real-world coverage of the sample project (stated size and limits above).

## Round 130 project diagnostics

Date: 2026-12-29.

Operations available:
- `project.structure.summary`
- `project.diagnostics`
- `project.diagnostics.report`
- `workflow.project.diagnostics`

Honest result on `examples/sample_project/` (4 files, 5 planted defects):
- `code.review.static`: 0 findings (planted defects are outside supported scope).
- `project.diagnostics`: 1 finding: missing required project manifest (no pyproject.toml, setup.py, setup.cfg, requirements.txt, Pipfile, or poetry.lock).
- The 5 planted defects (hardcoded secret, `shell=True`, `eval`, SQL string interpolation, swallowed exception) are not detected because security vulnerability scanning, shell injection checks, SQL injection semantics, and swallowed-exception semantics are unsupported by design.

Full suite: `Ran 2221 tests in 893.220s`, `OK (skipped=59)`, exit code 0.
