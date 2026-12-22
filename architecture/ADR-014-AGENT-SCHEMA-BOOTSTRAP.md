# ADR-014: Agent Schema Bootstrap

- Date: 2026-12-22
- Status: Accepted
- Deciders: Austin Sakthivel (owner), Buffy (technical oversight)

## Context

Phase 15 added a multi-agent orchestration engine with nine new tables:
`agent_runs`, `agent_tasks`, `agent_task_dependencies`, `agent_run_evidence`,
`agent_findings`, `agent_challenges`, `agent_messages`,
`agent_execution_events` and `agents`.

The platform already has a migration chain in `migrations.py` that ends at
`schema_version` 24. Many existing installations are at version 24. A schema
change inside that chain would force a platform migration on every
installation, would couple agent work to the platform version number, and
would change a reviewed and tested migration path.

`agent_schema.py` names this record in its module docstring. This ADR is that
record.

## Decision

Give the agent tables their own schema version table, `agent_schema_migrations`,
starting at version 1.

- The bootstrap function is `ensure_agent_schema(db)` in
  `src/chaosmind/collab/agent_schema.py`.
- It is called once from `PlatformBase.__init__` in
  `src/chaosmind/collab/base.py`, so every service instance has the tables.
- The platform `schema_version` stays 24.
- The agent schema version is reported separately by `agent_schema_version()`.

## Reasons

- The agent tables are additive. They add no column to a platform table and
  change no platform query, so they do not belong to the platform chain.
- A separate version lets the agent schema change on its own schedule without
  renumbering the platform chain.
- Two independent version numbers keep the platform migration tests and the
  Phase 15 tests separate, so a failure names its own subsystem.
- A second call is idempotent: it creates nothing and returns an empty list.

## Consequences

- Two version numbers describe one database. Any health check must read both.
  The API reports the platform schema version and the agent schema version
  separately.
- A future platform migration must not create these tables, and a future agent
  migration must not touch a platform table. A change that needs both must be
  split into one migration on each side.
- `ensure_agent_schema` runs on every service start. It must stay cheap and
  idempotent. It currently reads one version row and returns.
- The bootstrap is not transactional with the platform migration chain. If it
  fails, the service constructor fails and no service is returned.

## What the bootstrap creates

- Table `agent_schema_migrations`, which holds the applied agent migrations.
- Table `agents`, the agent registry: role, adapter id, provider, model id,
  determinism flag, permissions, status and owner.
- Table `agent_runs`, one row per orchestration run: objective, context,
  limits, seed, config fingerprint, status, result and digest.
- Table `agent_tasks`, one row per task: role, task type, status, attempt,
  timeout, output and error.
- Table `agent_task_dependencies`, the task graph edges.
- Table `agent_run_evidence`, the evidence record a run may cite. Agents
  cannot add rows to it.
- Table `agent_findings`, append-only finding content: statement, claim id,
  evidence support and evidence against.
- Table `agent_challenges`, structural challenges and their verification.
- Table `agent_messages`, the structured message log.
- Table `agent_execution_events`, the execution event log.
- Five triggers that reject an update or a delete on the append-only columns of
  `agent_messages`, `agent_execution_events`, `agent_findings` and the two
  evidence lists, so a recorded finding cannot be rewritten after the fact.

## Where the code sits

- `src/chaosmind/collab/agent_schema.py`: DDL, migration list, triggers,
  `ensure_agent_schema`, `agent_schema_version`.
- `src/chaosmind/collab/base.py` line 80: the single bootstrap call.
- `src/chaosmind/collab/agent_schema.py` is imported lazily inside
  `PlatformBase.__init__`, so an import cycle cannot start at module load.

## Conditions that justify a change

1. An agent table needs a column that a platform table also needs. Trigger: one
   column must exist in both table families.
2. The agent schema must roll back without the platform schema. Trigger: a
   release must remove agent tables and keep platform tables.
3. A platform migration must read or join an agent table. Trigger: one SQL
   statement names both families.
4. `ensure_agent_schema` takes longer than 50 ms on a warm database. Trigger: a
   measured service start delay from the bootstrap above 50 ms.
