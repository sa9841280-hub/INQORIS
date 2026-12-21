# Experiments, Runs, Comparisons and Validations

This document describes the Phase 14 experiment layer. It covers investigation
lifecycle states, experiment states, adapters, API routes, CLI commands and
provenance rules.

Execution success never means scientific validation. An overall validation
value of `met` means only that the declared criteria were met by that run's
recorded data. A simulated run is never a real-world experiment.

## 1. Investigation lifecycle

An investigation record has one `lifecycle_state`:

`draft`, `active`, `concluded`, `cancelled`, `archived`.

The legacy `status` field stays paired with it: `draft` -> `pending`,
`active` -> `active`, `concluded` -> `completed`, `cancelled` -> `cancelled`,
`archived` -> `archived`.

A reason needs at least 3 non-space characters.

| From | To | Minimum role | Reason required | Notes |
| --- | --- | --- | --- | --- |
| draft | active | contributor | no | progress |
| draft | cancelled | admin | yes | cancel |
| draft | archived | admin | yes | archive |
| active | concluded | contributor | no | progress |
| active | cancelled | admin | yes | cancel |
| active | archived | admin | yes | archive |
| concluded | active | admin | yes | reopen |
| concluded | archived | admin | yes | archive |
| cancelled | active | admin | yes | reopen |
| cancelled | archived | admin | yes | archive |
| archived | state before archive | admin | yes | restore only |

Any other transition is refused with a validation error. A record can be
archived only when the minimum role is admin. Restore uses the state recorded
before archiving.

## 2. Experiment states and transitions

An experiment has one `state`:

`draft`, `planned`, `queued`, `running`, `completed`, `failed`, `cancelled`.

| From | To | Minimum role | Reason required |
| --- | --- | --- | --- |
| draft | planned | contributor | no |
| draft | cancelled | admin | yes (at least 3 non-space characters) |
| planned | queued | contributor | no |
| planned | cancelled | admin | yes |
| queued | running | contributor | no |
| queued | cancelled | admin | yes |
| running | completed | contributor | no |
| running | failed | contributor | no |
| failed | queued | admin | yes |
| running | cancelled | admin | yes |

`completed` and `cancelled` have no outgoing transitions. A failed experiment
can only go back to `queued` by an admin with a reason.

Archiving is separate from the state machine. `archive_experiment` sets
`archived_at` and needs the admin role and a reason of at least 3 non-space
characters. An archived experiment cannot change state, change execution mode,
change dependencies, or start a run.

### Dependency rule for `queued`

An experiment cannot move to `queued` until every dependency in
`experiment_dependencies` is in state `completed`. A missing dependency counts
as not completed. The refusal names the dependency and its state.

Dependencies must be in the same project. Self-dependency, cycles and duplicate
dependencies are refused. A dependency cannot be archived. A contributor can
add and remove dependencies.

## 3. Execution adapters

| Adapter id | Version | Mode | Deterministic | Notes |
| --- | --- | --- | --- | --- |
| `deterministic_simulation` | `1` | `simulated` | yes | Uses `SyntheticEnvironment` and `plan_experiments` with strategies `all`, `first_k:k`, `random_k:k`. Output has `execution_mode: simulated`, `evidence_label: SIMULATED`, `real_world_validation: false` and a stable digest. |
| `solver_workflow` | `1` | `automated` | yes | Calls `solve_problem` on a registered domain. A `WorkflowError` becomes a failed outcome with the error message. |

No external adapter is installed. `execution_mode` value `external` is refused
when a run starts with a validation error saying that no external adapter is
installed. Adding an external adapter is future work.

Adapters register explicitly with `register_adapter`. No adapter is discovered
from the filesystem.

Limits:

- Default timeout is 30 seconds. A timeout above 300 seconds is clamped to 300
  and the clamp is written to run warnings.
- A timed-out run gets status `timeout` and the experiment moves to `failed`
  with reason `execution timed out`.
- The timeout uses a daemon worker thread. Python cannot kill a thread, so the
  worker may keep running after the timeout. Its result is discarded.
- Inputs or parameters larger than 64 KB serialised are refused with a
  validation error.
- Non-JSON-serialisable inputs give a failed outcome, not an escaping
  exception.
- The database enforces `real_world_claim = 0`, so a physical-validation claim
  is impossible at the database level.

## 4. API routes

### Common behaviour

All experiment routes use the normal Bearer token authentication. Route
handlers call the same platform service methods as the CLI. Success responses
are JSON. Error responses have this shape:

```json
{"error": {"code": "validation_error", "message": "..."}}
```

`details` appears when the error carries extra data.

Failure codes and causes:

| Failure code | HTTP | Cause |
| --- | --- | --- |
| `validation_error` | 400 | Invalid field, unknown body key, missing required body key, refused transition, refused comparison or validation rule. |
| `forbidden` | 403 | The actor is a member but the role is too low, or an independent verification actor rule fails. |
| `not_found` | 404 | Unknown experiment, run, validation, dependency, project or resource, and hidden resources for outsiders. |
| `conflict` | 409 | Duplicate dependency, existing evidence link for the same run, or duplicate unique record. |
| `version_conflict` | 409 | Stale `base_version` on experiment update or a concurrent version change. |
| `too_large` | 413 | Request body exceeds the API body size limit. The HTTP layer sends code `payload_too_large` for this too-large case. |

Body parsing rejects unknown top-level keys and missing required keys with a
`validation_error`. The existing API body size limit applies.

### Experiment routes

| Method and path | Permission | Request body | Success | Main failures |
| --- | --- | --- | --- | --- |
| `POST /api/projects/{project_id}/experiments` | contributor | required `investigation_id`, `title`; optional `objective`, `hypothesis_id`, `group_id`, `strategy`, `execution_mode`, `inputs`, `parameters`, `constraints`, `success_criteria`, `metrics` | 201 experiment | 400 `validation_error`, 403 `forbidden`, 404 `not_found`, 413 `too_large` |
| `GET /api/projects/{project_id}/experiments` | viewer | no body; query `investigation_id`, `group_id`, `state`, `include_archived` | 200 `{project_id, items, total}` | 400 `validation_error`, 403 `forbidden`, 404 `not_found` |
| `GET /api/experiments/{experiment_id}` | viewer | no body | 200 experiment | 403 `forbidden`, 404 `not_found` |
| `PATCH /api/experiments/{experiment_id}` | contributor | optional `title`, `objective`, `hypothesis_id`, `group_id`, `strategy`, `inputs`, `parameters`, `constraints`, `success_criteria`, `metrics`, `base_version` | 200 experiment | 400 `validation_error`, 403 `forbidden`, 404 `not_found`, 409 `version_conflict`, 413 `too_large` |
| `POST /api/experiments/{experiment_id}/transition` | contributor, or admin for cancel and failed retry | required `to_state`; optional `reason` | 200 experiment | 400 `validation_error`, 403 `forbidden`, 404 `not_found`, 409 `version_conflict` |
| `POST /api/experiments/{experiment_id}/archive` | admin | required `reason` | 200 archived experiment | 400 `validation_error`, 403 `forbidden`, 404 `not_found` |
| `GET /api/experiments/{experiment_id}/state-events` | viewer | no body | 200 `{experiment_id, items, total}` | 403 `forbidden`, 404 `not_found` |
| `POST /api/experiments/{experiment_id}/dependencies` | contributor | required `depends_on_id` | 201 dependency | 400 `validation_error`, 403 `forbidden`, 404 `not_found`, 409 `conflict` |
| `DELETE /api/experiments/{experiment_id}/dependencies/{depends_on_id}` | contributor | no body | 200 `{..., removed: true}` | 400 `validation_error`, 403 `forbidden`, 404 `not_found` |
| `GET /api/experiments/{experiment_id}/dependencies` | viewer | no body | 200 `{experiment_id, dependencies, items, total}` | 403 `forbidden`, 404 `not_found` |
| `POST /api/experiments/{experiment_id}/runs` | contributor | optional `adapter_id`, `timeout_seconds`, `parent_run_id` | 201 run | 400 `validation_error`, 403 `forbidden`, 404 `not_found`, 413 `too_large` |
| `GET /api/experiments/{experiment_id}/runs` | viewer | no body | 200 `{experiment_id, items, total}` | 403 `forbidden`, 404 `not_found` |
| `GET /api/experiment-runs/{run_id}` | viewer | no body | 200 run | 403 `forbidden`, 404 `not_found` |
| `POST /api/projects/{project_id}/experiment-comparisons` | viewer | required `run_ids`; optional `metrics` | 200 comparison JSON plus `report_markdown` | 400 `validation_error`, 403 `forbidden`, 404 `not_found`, 413 `too_large` |
| `GET /api/experiments/{experiment_id}/validations` | viewer | no body | 200 `{experiment_id, items, total}` | 403 `forbidden`, 404 `not_found` |
| `GET /api/experiment-validations/{validation_id}` | viewer | no body | 200 validation | 403 `forbidden`, 404 `not_found` |
| `POST /api/experiment-validations/{validation_id}/human-review` | admin | optional `notes` | 201 new `human_review` validation row | 400 `validation_error`, 403 `forbidden`, 404 `not_found` |
| `POST /api/experiment-validations/{validation_id}/independent-verification` | admin and a different actor from the experiment creator and the human reviewer | optional `notes` | 201 new `independent_verification` validation row | 400 `validation_error`, 403 `forbidden`, 404 `not_found` |
| `POST /api/experiment-runs/{run_id}/evidence` | contributor | required `hypothesis_id`, `relation` (`supports` or `contradicts`); optional `note` | 201 evidence link | 400 `validation_error`, 403 `forbidden`, 404 `not_found`, 409 `conflict` |
| `GET /api/experiment-runs/{run_id}/evidence` | viewer | no body | 200 `{run_id, items, total}` | 400 `validation_error`, 403 `forbidden`, 404 `not_found` |

Unknown top-level body keys and missing required body keys are refused on the
routes that accept a body, including comparison, reviews and evidence.

## 5. Run, comparison and validation

- **Run**: one execution of one experiment by an adapter. The run records the
  adapter, seed, input snapshot, parameter snapshot, status, output, metrics,
  warnings and error.
- **Comparison**: a read-only calculation over completed runs in one project
  and one experiment group. It reports per-metric values, the best run for each
  metric, missing data and uncertainty. Missing values are `null`, never zero.
  A metric with no values has `best_run_id: null`. Comparisons are not stored.
- **Validation**: a stored check of one completed run against declared
  criteria. Each criterion has a name, metric, operator, value, optional
  tolerance for `within_tolerance`, and `required`. Overall values are `met`,
  `not_met` or `insufficient_data`. Only required criteria decide the overall
  value.

Rules:

- An execution that succeeded is not scientific validation.
- `met` means only that the declared criteria were met by that run's recorded
  data.
- A simulated run is never a real-world experiment. Simulated output carries
  `evidence_label: SIMULATED` and `real_world_validation: false`.
- Validation kinds are `automated`, `human_review` and
  `independent_verification`. The automated evaluation path writes only
  `automated`.
- Recording a human review or an independent verification inserts a new row.
  It never updates an earlier row and never changes `overall`.

## 6. Run provenance and append-only history

Each `experiment_runs` row stores:

`id`, `experiment_id`, `run_number`, `adapter_id`, `adapter_version`,
`execution_mode`, `status`, `started_at`, `finished_at`, `duration_ms`, `seed`,
`inputs_json`, `parameters_json`, `config_fingerprint`, `output_json`,
`metrics_json`, `warnings_json`, `error_json`, `parent_run_id`, `created_by`,
`real_world_claim`.

These fields make a run reproducible and auditable. A validation row points to
the exact run it evaluated. An evidence link points to the exact run and the
investigation hypothesis. This history is append-only because:

- no service method updates or deletes an experiment run, a validation row or
  an evidence link;
- new reviews and independent verifications insert a new validation row;
- the new validation module contains no SQL `UPDATE` or `DELETE` statement;
- the database refuses `real_world_claim = 1`.

## 7. CLI

The CLI has one new subcommand, `experiment`. It uses these common options:

- `--actor USER_ID` selects the acting user. The experiment layer has no
  separate actor option in the old CLI, so `--actor` was added. It works before
  or after the action word.
- `--db PATH` selects the platform SQLite database. The default is
  `CHAOSMIND_PLATFORM_DB` from the environment, or `chaosmind_platform.db`.

JSON options accept a JSON string or `@path` to read JSON from a file. Every
action prints JSON to stdout so it can be piped. A refused call prints a clear
error to stderr and exits non-zero.

Worked examples (use your real ids):

```bash
# create: JSON options accept strings or @file
python -m chaosmind experiment create --actor user-1 --db chaosmind_platform.db \
  --project project-1 --investigation inv-1 --title "Thermal run" \
  --objective "Check the thermal model" --hypothesis hyp-1 --group grp-a \
  --strategy manual --execution-mode simulated \
  --inputs '{"x": 1}' --parameters '{"family": "easy"}' \
  --criteria '[{"name":"x high","metric":"x","operator":">=","value":1,"required":true}]' \
  --metrics '[{"name":"x","direction":"higher_is_better","unit":"units"}]'

# list
python -m chaosmind experiment list --actor user-1 --db chaosmind_platform.db \
  --project project-1 --state planned --include-archived

# show
python -m chaosmind experiment show --actor user-1 --db chaosmind_platform.db exp-1

# transition
python -m chaosmind experiment transition --actor user-1 --db chaosmind_platform.db exp-1 \
  --to-state planned --reason "ready for review"

# run
python -m chaosmind experiment run --actor user-1 --db chaosmind_platform.db exp-1 \
  --adapter deterministic_simulation --timeout 30

# runs
python -m chaosmind experiment runs --actor user-1 --db chaosmind_platform.db exp-1

# compare
python -m chaosmind experiment compare --actor user-1 --db chaosmind_platform.db \
  --project project-1 run-1 run-2 \
  --metrics '[{"name":"x","direction":"higher_is_better","unit":"units"}]'

# validate
python -m chaosmind experiment validate --actor user-1 --db chaosmind_platform.db run-1

# evidence
python -m chaosmind experiment evidence --actor user-1 --db chaosmind_platform.db run-1 \
  --hypothesis hyp-1 --relation supports --note "matches H1"
```
