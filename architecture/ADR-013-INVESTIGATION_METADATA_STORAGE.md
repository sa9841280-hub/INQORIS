# ADR-013: Investigation Metadata Storage

- Date: 2026-12-21
- Status: Accepted
- Deciders: Austin Sakthivel (owner), Buffy (technical oversight)

## Context

Phase 13 added evidence, hypotheses, experiments and validation results inside
`investigations.result_json` and `investigations.evidence_json`. Links to
knowledge assets are stored in `investigation_knowledge_links`.

## Decision

Keep these items as JSON inside the investigation record. Do not normalize them
into separate tables now.

## Reasons

- The existing repository already stores the same shapes as JSON, for example
  `investigation_templates.hypotheses_json` and `experiments_json`, and
  `problem_workflows.result_json`, `reusable_json` and `validation_json`.
- A table split would need a migration and a dual-write path.
- The data is read whole with the investigation and is never queried by field.
- The change cost is low later, because a future migration can read the JSON
  and fill new tables.

## Conditions that justify normalization

1. A query that filters or joins on an inner evidence, hypothesis or experiment
   field becomes a frequent operation. Trigger: the same field filter or join
   appears in more than one request path, or runs on every list request.
2. An investigation record grows past 1 MB of JSON. Trigger: `result_json` plus
   `evidence_json` is more than 1,048,576 bytes in any row.
3. More than one process must update different parts of the same JSON at the
   same time. Trigger: two or more writers must update different keys of one
   row in separate transactions.
4. A report or export needs a field-level index. Trigger: a report or export
   query needs an index on an inner field, or scans more than 10,000 rows to
   find one value.
5. More than three code sites parse the same JSON key set. Trigger: four or
   more files read the same key set.
6. An external consumer needs a stable relational schema. Trigger: a consumer
   needs a fixed table and column contract and cannot read JSON.

## Consequences

- Record size grows with evidence.
- There are no field-level indexes on inner evidence, hypothesis, experiment or
  validation fields.
- Readers must tolerate missing keys.
- A JSON schema version key must be kept, and must be bumped when a shape
  changes. Current records have no such key. Add it when the shape next
  changes.

## Where the evidence sits

### Stored columns and keys

- `investigations.result_json` holds the full result of
  `chaosmind.unified.runner.run_domain`. Top-level keys: `run_id`,
  `timestamp`, `problem_fingerprint`, `environment`, `domain`, `seed`,
  `problem` (`name`, `description`, `variables`, `objectives`, `constraints`,
  `assumptions`, `knowledge`), `analysis` (`validation`,
  `missing_information`, `knowledge`, `uncertainty`), `candidates` (each has
  `id`, `values`, `rationale`, `method`), `experiments` (`n_planned`,
  `strategy`, `estimated_cost`, `cost_budget`, `notes`), `execution_records`
  (list with `candidate_id`, `inputs`, `outputs`, `feasible`,
  `constraint_violations`, `cost`, `seed`, `elapsed_seconds`, `error`),
  `evidence` (`ranking`, `contradictions`, `uncertainty`), `final` (`best`,
  `alternatives`, `tradeoffs`, `abstain`, `reason`, `reference`),
  `limitations`, `elapsed_seconds`, `extensions` (`adaptive`, `diagnosis`,
  `static_diagnosis`, `evidence_v2`, `model`, `ai_assistance`).
- Adaptive loop results sit in `extensions.adaptive`: `requested`, `attempted`,
  `executed`, `status`, `strategy`, `stopped_reason`, `abstained`, `steps`,
  `selected`, `failed_experiments`, `total_cost`, `posterior`,
  `evidence_records`.
- `investigations.evidence_json` holds a copy of four top-level keys from the
  result: `evidence`, `final`, `limitations`, `analysis`.
- `investigations.validation_status` is a column. `run_investigation` computes
  it from `final.abstain`, `final.best.feasible` and
  `evidence.contradictions`. The full validation result is also inside
  `analysis.validation` (from `chaosmind.core.analysis.analyze_problem`).
- `investigations.ai_assisted` is a column set from `extensions.model.executed`.
- `investigation_knowledge_links` columns: `id`, `investigation_id` (no foreign
  key), `knowledge_id` (references `knowledge_assets(id)`), `influence_type`
  (default `'retrieved'`), `note`, `created_at`.

### Writers

- `src/chaosmind/unified/runner.py` builds the result dict (lines 289-341).
- `src/chaosmind/collab/investigations.py`: `run_investigation` serializes
  `result_json` (line 169) and `evidence_json` (lines 174-180), inserts both
  (lines 189-197), and computes `validation_status` (lines 59-65) and
  `ai_assisted` (lines 170-173).
- `src/chaosmind/collab/knowledge_evolution.py`:
  `link_knowledge_to_investigation` writes `investigation_knowledge_links`
  (lines 464-487).

### Readers

- `src/chaosmind/collab/investigations.py`: `_investigation_detail` loads
  `result_json` and `evidence_json` (lines 96-97); `get_public_investigation`
  loads `result_json` (line 338) and returns `analysis`, `final`, `evidence`,
  `limitations` (lines 354-357), and reads `extensions.ai_assistance` and
  `extensions.model` (lines 340-370).
- `src/chaosmind/collab/research.py` (lines 408-421) reads
  `result_json.final.best` for recommendations and contradictions.
- `src/chaosmind/collab/knowledge_analytics.py` (line 257) reads
  `evidence_json` only to check whether it is empty.
- `src/chaosmind/collab/autonomous.py` (lines 760-762) reads
  `evidence.contradictions` and `result.experiments.estimated_cost` from the
  output of `run_investigation`.
- `src/chaosmind/collab/knowledge_evolution.py` (lines 490-506) lists
  `investigation_knowledge_links` rows.
- `src/chaosmind/unified/report.py` (lines 36-52) reads `experiments`,
  `contradictions`, `uncertainty` and `limitations` when it renders a result.
- `src/chaosmind/collab/investigation_collab.py`:
  `promote_investigation_finding` reads the `validation_status` and
  `ai_assisted` columns, not JSON fields.
- `src/chaosmind/collab/investigation_model.py` returns the model dict without
  loading `result_json` or `evidence_json`.
