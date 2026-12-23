# INQORIS extension security model

This model covers the extension registry of this build. It describes what is
enforced and what is not.

## Trust levels

| Kind | Declared content | Executed by INQORIS |
| --- | --- | --- |
| `in_process` | Module name and factory name | No |
| `external` | HTTPS base URL | No |

The registry stores a `trust_level` of `in_process_declared` or
`external_declared`. Neither value means that code ran. Both extension kinds
report `execution.code_execution = "not_performed"`.

## What is enforced

1. **No execution on registration.** `register_extension` validates and stores
   data. No `import`, no `importlib`, no `eval`, no subprocess. A test registers
   a manifest whose module does not exist and asserts the module is absent from
   `sys.modules` after registration and after activation.
2. **Manifest validation.** The manifest must be a JSON object under 16 KiB with
   exactly the documented keys. `manifest_version` must be `"1"`, the name and
   version must match their patterns, and the kind must be known.
3. **Capability budget.** The capabilities must be declared from a fixed list.
   The permissions must be a subset of the union of the budgets of those
   capabilities. An undeclared capability and an over-budget permission are both
   rejected with 400.
4. **Config containment.** `config` may contain only keys declared in
   `config_schema`, each with the declared type, and required keys must be
   present. This stops a manifest from carrying a field such as `database_url`
   that a future invoker might read.
5. **Integration containment.** An `in_process` module name must be a dotted
   identifier, so path traversal is not expressible. An `external` base URL must
   be HTTPS, or HTTP on loopback. An `adapter_id` must name a registered,
   available agent adapter.
6. **Tenant isolation.** Every row has one `org_id`. Read, list, activate,
   deactivate and authorize all require organization membership. A caller from
   another organization gets `not_found`, so the registry does not confirm that
   the extension exists. A test checks that another organization's list is empty
   and that a direct get returns 404 without the name.
7. **Role requirement.** Registration, activation and deactivation require the
   `admin` or `owner` organization role. A `contributor` member is refused with
   403.
8. **Audit attribution.** Registration, activation, deactivation and every
   authorization write an `activity_events` row with the actor, the
   organization, the extension id and the capability and permission used.
9. **Single version per name.** The table has a unique constraint on
   `(org_id, name, version)`. Re-registering returns 409.
10. **Authorization gate.** `authorize_extension_operation` requires declared
    capability, declared permission, active status and membership. It records a
    decision and performs no work.

## What is not enforced

- **No process isolation.** If an operator later writes a loader that imports
  `in_process` modules, that code runs with the platform's own permissions. The
  manifest budget is not a sandbox. ADR-016 states this and defers a separate
  process to a later phase.
- **No network policy for `external`.** The registry records an HTTPS base URL.
  Nothing calls it yet, so no outbound request is made. A future invoker must
  enforce allow lists, timeouts and response size limits.
- **No resource quota per extension.** The manifest has no rate or CPU field.
- **No signature on manifests.** Integrity comes from the stored digest and the
  audit trail, not from a publisher signature.
- **No revocation propagation.** Deactivation stops authorization immediately
  because status is read from the database on each call, but nothing notifies an
  external system.
- **Operators can read every tenant.** This build has no super-administrator
  role inside the extension registry; database access is the only cross-tenant
  path.

## Attack surface review

| Risk | Status |
| --- | --- |
| Registration abuse (many rows) | Bounded by the admin role and by the API rate limiter. No per-organization quota yet |
| Malformed manifest | Rejected before storage with 400 |
| Oversized manifest | Rejected at 16 KiB (config 64 KiB, metadata 4 KiB) |
| Permission escalation through manifest | Rejected: capability budget is exact |
| Path traversal through a module name | Not expressible: dotted identifiers only |
| Cross-tenant read | `not_found` for non-members |
| Secret in a manifest | Blocked only by the config schema; do not put secrets in a manifest, keep them in the environment |
| Code execution at registration | Impossible in this build |
| Denial of service through activation loops | Idempotent: a no-change activation returns `changed: false` |
| Token theft | Session tokens are stored hashed, expire and can be revoked |

## Reporting

Send a security report to the project owner. Do not open a public issue for a
suspected vulnerability.

## Phase 17 execution additions

- External work runs in a supervised separate process.
- Authorization is re-checked at execution time.
- Quotas are organization-scoped and atomic within the process.
- Manifests may be signed with HMAC-SHA256.
- Evidence findings from extensions are marked generated, never verified.
- Isolation is ordinary process isolation, not an OS sandbox (see
  `docs/ISOLATION_LIMITATIONS.md`).
