# INQORIS extension development guide

An extension is a manifest. INQORIS validates it, stores it, scopes it to one
organization and audits it. INQORIS does not import extension code and does not
run it. `extension.execution.code_execution` is always `not_performed`.

Read `docs/EXTENSION_SECURITY_MODEL.md` before you design an extension, and
`architecture/ADR-016-EXTENSION-CONTRACT.md` for the reasoning.

## Manifest

```json
{
  "manifest_version": "1",
  "name": "acme.latency-check",
  "version": "1.2.0",
  "kind": "external",
  "description": "Reads context and reports a latency note.",
  "capabilities": ["external_service"],
  "permissions": ["read_context"],
  "config_schema": {
    "endpoint": {"type": "string", "required": true},
    "timeout_ms": {"type": "integer"}
  },
  "config": {"endpoint": "https://example.test/latency", "timeout_ms": 500},
  "integration": {"base_url": "https://example.test"},
  "metadata": {"publisher": "acme"}
}
```

| Field | Rules |
| --- | --- |
| `manifest_version` | Must be `"1"` |
| `name` | Lowercase letters, digits and single `-`, `_` or `.` separators, 64 characters or less |
| `version` | `MAJOR.MINOR.PATCH` |
| `kind` | `in_process` or `external` |
| `description` | Optional, 500 characters or less |
| `capabilities` | One or more from the capability table |
| `permissions` | Subset of the budget of the declared capabilities |
| `config_schema` | Object of property name to `{type, required, description}` |
| `config` | Must match `config_schema`; undeclared keys are rejected |
| `integration` | Depends on `kind` |
| `metadata` | Optional object, 4 KiB or less |

Unknown top-level keys are rejected. The whole manifest is capped at 16 KiB and
the config at 64 KiB.

## Capabilities and their permission budget

| Capability | What it declares | Permissions it may grant |
| --- | --- | --- |
| `domain_module` | A domain module | `read_context` |
| `workflow_step` | A workflow step | `read_context`, `create_findings` |
| `agent_adapter` | An agent adapter | `read_evidence`, `read_context`, `create_findings` |
| `evidence_processor` | An evidence processor | `read_evidence` |
| `external_service` | An external service integration | `read_context` |

A capability buys only its own permissions. `run_experiments`,
`raise_challenges`, `propose_tasks` and every administrative permission are
outside the extension budget and are rejected.

## Integration block

`in_process`:

```json
{"module": "acme_ext.latency", "factory": "build", "adapter_id": null}
```

- `module` must be a dotted Python module name. Path separators, `..` and
  symbols are rejected.
- `factory` is an identifier.
- INQORIS records both. It does not import the module.

`external`:

```json
{"base_url": "https://acme.example", "adapter_id": null}
```

- `base_url` must use `https`, or `http` on `127.0.0.1`/`localhost` for local
  development.
- `adapter_id` is optional. When present, the manifest must declare the
  `agent_adapter` capability and the adapter must be registered and available.

## Register and activate

With the SDK:

```python
from inqoris.sdk import InqorisClient

client = InqorisClient("http://127.0.0.1:8000")
client.login("devuser", "password123")
extension = client.register_extension("acme-labs", manifest)
print(extension.id, extension.status, extension.manifest_digest)
client.activate_extension(extension.id)
```

Over HTTP:

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/organizations/acme-labs/extensions \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d @manifest.json
```

Registration returns 201 and the stored extension. Activation returns 200 and
the new status. The organization must exist and the caller must be its `admin`
or `owner`.

## Lifecycle

| Status | Meaning |
| --- | --- |
| `registered` | Stored and validated, not usable |
| `active` | Usable by a caller that passes the authorization boundary |
| `inactive` | Stored, not usable |

`registered` to `active` and back is reversible and audited
(`extension.registered`, `extension.activated`, `extension.deactivated`).

## Using the permission boundary

`authorize_extension_operation` is the only enforcement point. Any future
invoker must call it first:

```python
decision = service.authorize_extension_operation(
    actor_id, extension.id, "external_service", "read_context")
if not decision["allowed"]:
    raise RuntimeError("refused")
```

It requires organization membership, the declared capability, the declared
permission and the active status, and it writes an `extension.authorized` audit
event. It returns a decision record and performs no work.

## Custom agent adapters today

If you need a working adapter now, use the agent registry rather than the
extension registry. Define an adapter that satisfies the agent contract and
register it inside your own process:

```python
from chaosmind.collab.agent_adapters import (
    DeterministicSpecialistAdapter, register_agent_adapter)

class TeamResearcherAdapter(DeterministicSpecialistAdapter):
    adapter_id = "acme_team_researcher"
    adapter_version = "1.0.0"
    provider = "acme-internal-deterministic"
    deterministic = True

register_agent_adapter(TeamResearcherAdapter(), replace=True)
client.register_agent("acme-researcher", "researcher",
                      adapter_id="acme_team_researcher")
```

The registered agent is selected ahead of the built-in agent for its role, and
the orchestration result names the custom provider in `provider_note`. Example 4
runs this path end to end. This is a deployment decision: the code runs in your
server process, so you must trust it.

## Testing an extension

`tests/test_phase16_extensions.py` shows the cases to copy: a valid manifest, an
undeclared capability, a permission outside the budget, a config key outside the
schema, an oversized manifest, a non-member caller, a cross-tenant read attempt
and an activation. Registration must never add your module to `sys.modules`;
one test asserts exactly that.

## Limits

- Nothing consumes an extension yet. There is no invoker for `domain_module`,
  `workflow_step`, `evidence_processor` or `external_service`.
- There is no marketplace, no remote execution and no per-extension quota.
- Registering the same name and version twice in one organization returns 409
  `conflict`. A new version is a new row.
