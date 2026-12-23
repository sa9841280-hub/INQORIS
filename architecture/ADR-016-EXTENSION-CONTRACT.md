# ADR-016: A declaration-only extension contract

Status: accepted, implemented in Phase 16.
Related: `src/chaosmind/collab/extensions.py`,
`src/chaosmind/collab/extension_schema.py`,
`docs/EXTENSION_SECURITY_MODEL.md`.

## Context

INQORIS has domain modules, workflow steps, agent adapters and evidence
processors. A developer who wants a new capability currently edits the core
platform. Phase 16 must let a developer declare a capability without editing
the core, and must not turn the platform into an arbitrary code host.

Two facts decide the shape of the contract:

- The platform runs in one process with one database handle. Loading a third
  party's Python module into that process gives it every permission the process
  has. A permission check inside the same interpreter is not a security
  boundary.
- A registry that stores a declaration is useful on its own: it makes
  capabilities, permissions, versions and audit visible, and it gives a future
  invoker a checked boundary to pass.

## Decision

1. An extension is a **manifest**, which is data. It declares a name, a version,
   a kind, capabilities, permissions, a configuration schema and an integration
   description.
2. Registering or activating an extension **never imports a module and never
   calls extension code**. The registry records the manifest, its digest, the
   caller and a timestamp.
3. A capability carries a fixed permission budget. The manifest can declare
   only permissions inside the budget of its declared capabilities. An
   undeclared capability, an unknown permission or an unknown manifest key is
   rejected with HTTP 400.
4. Every registry row belongs to one organization. Reads, writes and
   authorisations require organization membership. A caller from another
   organization receives `not_found`, not `forbidden`, so the registry does not
   confirm that an extension exists elsewhere.
5. `authorize_extension_operation` is the only enforcement point. It requires
   membership, the declared capability, the declared permission and an active
   status, and it writes an audit event. It returns a decision record and
   performs no work.
6. The registry has its own schema version (`extension_schema_migrations`,
   version 1) and two tables. The platform schema stays at 24 and the agent
   schema stays at 1.
7. Two kinds are defined: `in_process` and `external`. `in_process` declares a
   module and factory that INQORIS does not import. `external` declares an
   HTTPS base URL, or HTTP on loopback for local development.
8. Out of scope for this decision: a marketplace, remote code execution,
   process isolation, per-extension resource quotas and payment. Each needs its
   own decision and its own security review.

## Consequences

- A developer can register, list, version, audit and describe an extension
  today, and can learn exactly which permissions it would receive.
- An extension cannot yet do work. Using it needs an invoker that calls
  `authorize_extension_operation` first and then reaches the capability through
  a defined interface. That invoker is Phase 17 work.
- In-process code sharing remains a deployment decision. A team that wants its
  own agent adapter can already register it in its own process with
  `register_agent_adapter` and register an agent that uses it. That path is
  documented in the developer guide and is tested.
- Because the manifest is validated data, the registry is safe to expose to
  clients: nothing in it can run.

## Alternatives considered

- **Import the module at registration and keep the object in memory.**
  Rejected: it executes third party code on a database write, which is exactly
  the failure this phase must prevent.
- **Separate process per extension with IPC.** Deferred: it is the right long
  term answer for untrusted code, but it needs a transport, supervision,
  quotas and a sandbox, which this phase does not have.
- **A plugin directory scanned at start-up.** Rejected: it is an implicit
  execution path with no manifest, no capability budget and no audit.
