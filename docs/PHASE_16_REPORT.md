# INQORIS Phase 16 report: developer ecosystem, SDK, APIs and extension architecture

This report covers Phase 16. Every claim carries one of five labels:
VERIFIED BY SOURCE INSPECTION, VERIFIED BY COMMAND, VERIFIED BY EXECUTED TEST,
REPORTED, or NOT VERIFIED. No language-model provider was called in this work.
No push, release or deployment was done.

## 1. Baseline, measured

- Branch `main`. Starting HEAD was `254eca3` "Record the Phase 15.1 integration
  readiness report", which matches the directive. [VERIFIED BY COMMAND]
- HEAD was 44 commits ahead of `origin/main`. No modified tracked files. 428
  untracked files, all historical reports and notes under `docs/`, plus
  `research/`. [VERIFIED BY COMMAND]
- Platform schema 24, agent schema 1 on a fresh database. [VERIFIED BY EXECUTED
  TEST]
- Full suite before the Phase 16 changes: 1541 tests, `OK (skipped=56)`, as the
  Phase 15.1 report states. [REPORTED, and reproduced after the changes with a
  new count]
- The sibling folder `../CHAOSMIND_AUTONOMOUS` was not touched.
  `CHAOSMIND_Complete_Project_Guide_Dec_2026.pdf` was not edited, renamed or
  deleted. [VERIFIED BY COMMAND]
- INQORIS stays the product name. The `chaosmind` namespace, the CLI names,
  `CHAOSMIND_*` variables and `chaosmind_platform.db` were not renamed.
  [VERIFIED BY SOURCE INSPECTION]

## 2. What the existing API actually was

- 321 routes in one table in `src/chaosmind/collab/api.py`. One prefix, `/api`,
  no version. One error envelope `{"error": {"code", "message", "details"}}`.
  Seven error classes with fixed statuses. [VERIFIED BY SOURCE INSPECTION]
- Authentication is a bearer session token, stored hashed, with a TTL and
  revocation. Routes declare `required`, `optional` or `none`. [VERIFIED BY
  SOURCE INSPECTION]
- Tenant boundaries already exist: project role, organization role, team role,
  and `not_found` for private resources the caller cannot see. [VERIFIED BY
  SOURCE INSPECTION]
- Six routes returned HTTP 500 for every caller, because their handler name had
  no service method:
  `POST /api/investigations/{id}/evidence`, `POST .../findings`,
  `GET .../findings`, and `GET /api/investigations` without a
  `project_reference` query key. [VERIFIED BY COMMAND, VERIFIED BY EXECUTED
  TEST]
- There was no OpenAPI document. [VERIFIED BY COMMAND]

## 3. Workstream A: public API architecture

Implemented in `src/chaosmind/collab/public_api.py` and wired in `api.py`.
ADR-015 records the decision.

- `GET|POST|... /api/v1/<rest>` resolves to `/api/<rest>`. Same handler, same
  arguments, same body. Every reply carries `X-Inqoris-API-Version: v1`.
  [VERIFIED BY SOURCE INSPECTION, VERIFIED BY EXECUTED TEST]
- `GET /api/v1/version` returns the served version, the supported list, both
  prefixes and the version header name. [VERIFIED BY EXECUTED TEST]
- An unknown version returns 404 `unsupported_api_version` with the supported
  list, instead of a misleading 404 `not_found`. [VERIFIED BY EXECUTED TEST]
- `GET /api/v1/openapi.json` serves an OpenAPI 3.0.3 document generated from the
  live route table: 246 paths, 320 operations, one security entry per auth mode,
  and the 15 entry error catalogue. The one extra route entry in the router is a
  duplicate registration of `POST /api/projects/{project}/fork`, which produces
  the same path and method in the document. [VERIFIED BY COMMAND]
- The error catalogue is `ERROR_CATALOGUE`, and a test checks that each error
  class status matches its catalogue entry. [VERIFIED BY EXECUTED TEST]
- Six broken routes now behave honestly: `add_evidence`, `add_finding` and
  `list_findings` return 501 `not_implemented` with a written reason, and
  `GET /api/investigations` requires `project` and returns 400 when it is
  missing. No route returns 500 for a missing service method any more, because
  the dispatcher checks for the method and answers 501. [VERIFIED BY SOURCE
  INSPECTION, VERIFIED BY EXECUTED TEST]
- Evidence retrieval exists: `GET /api/investigations/{id}/evidence` returns the
  recorded evidence, the final selection and a provenance record (source,
  execution id, artifact id, initiator, recorded time, run configuration, and a
  note that the evidence is not re-evaluated on read). [VERIFIED BY EXECUTED
  TEST]
- Contract test: for every route, the legacy path and the versioned path must
  return the same status and the same body. 321 routes are compared, more than
  100 of them in practice because unauthenticated and unknown-id cases stop at
  the same boundary on both surfaces. [VERIFIED BY EXECUTED TEST]

## 4. Workstream B: the Python SDK

Implemented as `src/inqoris/sdk` (client, transport, models, errors). It is a
separate package and imports no `chaosmind` module. A test reads the package
source and fails on any platform import.

- Standard library only: `json`, `time`, `urllib`, `socket`, `dataclasses`,
  `typing`. A test parses the AST and fails on any other third-party import.
  [VERIFIED BY EXECUTED TEST]
- Operations: health, version, openapi, register, login, logout, me, projects
  (create, get, paged list, iterator), investigations (create, get, paged list),
  evidence retrieval, agent adapters, agent registration and listing,
  orchestrations (create, run, result, report), extensions (register, list, get,
  activate, deactivate). See `docs/SDK_GUIDE.md`. [VERIFIED BY EXECUTED TEST]
- Typed models: `Project`, `Investigation`, `EvidenceBundle`, `Orchestration`,
  `Agent`, `Extension`, `Page`. Each keeps the whole reply in `raw`. [VERIFIED
  BY EXECUTED TEST]
- Errors: one exception class per documented status, all carrying `status`,
  `code`, `message`, `details` and `api_version`. [VERIFIED BY EXECUTED TEST]
- Timeouts and retries: per-request timeout; retry on transport fault for
  idempotent methods; retry on 429 and 502 to 504 for every method; no retry for
  other 4xx; exponential backoff without jitter. [VERIFIED BY EXECUTED TEST]
- Pagination: `next_cursor` is the next offset and is `None` at the end;
  `iter_projects` walks pages. [VERIFIED BY EXECUTED TEST]
- The SDK exposes no federation, administrator, rotate, revoke, backup, migrate
  or impersonation operation. A test lists the client attributes and fails if a
  forbidden word appears. [VERIFIED BY EXECUTED TEST]
- The SDK does not send a token to a public endpoint. [VERIFIED BY EXECUTED
  TEST]
- Installed from the repository, the SDK imports and works from a clean
  checkout. [VERIFIED BY COMMAND]

## 5. Workstream C: extension architecture

Implemented in `src/chaosmind/collab/extensions.py` and
`extension_schema.py`. ADR-016 records the decision.

- An extension is a manifest, which is data: `manifest_version`, `name`,
  `version`, `kind`, `description`, `capabilities`, `permissions`, `config`,
  `config_schema`, `integration`, `metadata`. Unknown keys are rejected.
  [VERIFIED BY EXECUTED TEST]
- Five capabilities, each with a fixed permission budget: `domain_module`,
  `workflow_step`, `agent_adapter`, `evidence_processor`, `external_service`. A
  permission outside the budget is rejected and a capability outside the list is
  rejected. `run_experiments`, `raise_challenges` and `propose_tasks` are not
  available to extensions. [VERIFIED BY EXECUTED TEST]
- `kind` is `in_process` or `external`. `in_process` declares a dotted module
  name and a factory and INQORIS never imports it; a test registers such a
  manifest and asserts the module is still absent from `sys.modules` after
  registration and activation. `external` requires HTTPS or HTTP on loopback.
  [VERIFIED BY EXECUTED TEST]
- Config is validated against `config_schema`, including unknown keys, required
  keys and types. A manifest cannot carry a field such as `database_url` outside
  its schema. [VERIFIED BY EXECUTED TEST]
- Registry storage is a separate schema with its own version table
  (`extension_schema_migrations`, version 1) and one `extensions` table. The
  platform schema stays 24 and the agent schema stays 1. The extension schema is
  created on first use, so an untouched database reports version 0. [VERIFIED BY
  EXECUTED TEST]
- Tenant isolation: every row belongs to one organization. Read, list, activate,
  deactivate and authorize require membership. A caller from another
  organization gets `not_found`, and a list from another organization is empty.
  [VERIFIED BY EXECUTED TEST]
- Role: registration, activation and deactivation need the `admin` role. A
  `contributor` member is refused with 403. [VERIFIED BY EXECUTED TEST]
- `authorize_extension_operation` is the enforcement point for a future
  invoker. It requires membership, the declared capability, the declared
  permission and the active status, writes an audit event and performs no work.
  [VERIFIED BY EXECUTED TEST]
- Audit: `extension.registered`, `extension.activated`, `extension.deactivated`
  and `extension.authorized` events are written with actor, organization,
  extension id and the capability and permission used. [VERIFIED BY EXECUTED
  TEST]
- An extension that names an agent adapter must declare `agent_adapter`, and the
  adapter must be registered and available. `llm_interface` is unavailable, so a
  manifest that names it is rejected. [VERIFIED BY EXECUTED TEST]
- Custom adapters work today through the agent registry, not through the
  extension registry: `register_agent_adapter` in your own process, then
  register an agent that uses it. Example 4 runs this path end to end and the
  orchestration result names the custom provider in `provider_note`. [VERIFIED
  BY EXECUTED TEST]

## 6. Workstream D: developer examples

Seven examples in `examples/phase16`, each starting its own loopback server and
temporary database:

1. `01_create_problem.py`: create and read a project, paged list.
2. `02_status_and_results.py`: investigation status, validation status, result
   sections, best candidate.
3. `03_run_investigation.py`: supported investigation operation, evidence
   counts, paged investigation list.
4. `04_custom_agent_adapter.py`: register a custom adapter and an agent, run an
   orchestration, assert the custom provider appears in `provider_note`.
5. `05_domain_extension.py`: register and activate a domain extension, pass the
   authorization boundary, show a refused undeclared capability.
6. `06_evidence_provenance.py`: full provenance record.
7. `07_error_handling.py`: 401, 400 and 404 paths.

All seven ran with exit status 0 in the worktree and example 4 also ran in the
clean checkout. [VERIFIED BY COMMAND]

## 7. Workstream E: security results

Tests in `tests/test_phase16_security.py` and
`tests/test_phase16_extensions.py`. [VERIFIED BY EXECUTED TEST]

| Case | Result |
| --- | --- |
| Seven required routes without a token | 401 `unauthorized` |
| Garbage token | 401 |
| Revoked token after logout | 401 |
| Security headers on versioned replies | present |
| Outsider reads a private project | 403 or 404, never 200 |
| Another tenant lists extensions | empty list |
| Another tenant reads an extension by id | 404, and the name is absent from the body |
| Non-member registers an extension | not found |
| Contributor registers an extension | 403 |
| Undeclared capability in a manifest | 400 |
| Permission outside the capability budget | 400 |
| Config key outside `config_schema` | 400 |
| Manifest over 16 KiB | 400 |
| Module name with path traversal | 400 |
| External base URL on plain HTTP | 400 |
| Extension activation imports code | never |
| Rate limiter exhausted | 429 `rate_limited` |
| SDK privileged operations | none exposed |
| SDK sends token to a public route | no |

Existing controls were not weakened. The rate limiter, the auth modes, the
role ranks, the private-resource `not_found` rule and the security headers are
unchanged.

## 8. Workstream F: documentation

New documents, all describing this build:

- `docs/DEVELOPER_GETTING_STARTED.md`
- `docs/PUBLIC_API_REFERENCE.md`
- `docs/SDK_GUIDE.md`
- `docs/EXTENSION_DEVELOPMENT_GUIDE.md`
- `docs/EXTENSION_SECURITY_MODEL.md`
- `docs/API_VERSIONING_POLICY.md`
- `docs/COMPATIBILITY_POLICY.md`
- `architecture/ADR-015-PUBLIC-API-VERSIONING.md`
- `architecture/ADR-016-EXTENSION-CONTRACT.md`
- this report

The commands in the getting started guide were checked against the real CLI
output (`inqoris serve --help`). [VERIFIED BY COMMAND]

## 9. Tests with exact commands and results

- Phase 16 focused, worktree:
  `PYTHONPATH=src python -m unittest tests.test_phase16_public_api tests.test_phase16_sdk tests.test_phase16_extensions tests.test_phase16_security`
  gave `Ran 78 tests in 8.160s`, `OK`, exit 0. [VERIFIED BY EXECUTED TEST]
- Full suite, worktree:
  `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`
  gave `Ran 1619 tests in 262.826s`, `OK (skipped=56)`, exit 0. [VERIFIED BY
  EXECUTED TEST]
- Growth: 1541 before, 1619 after. The difference is 78 new Phase 16 tests. The
  skip count is unchanged at 56, with the same reasons as the Phase 15.1
  report. [VERIFIED BY COMMAND]
- Clean checkout at `06f0a3b`: `git archive HEAD | tar -x -C /tmp/p16clean`,
  809 files. `import chaosmind.cli, inqoris.sdk` succeeded. Example 4 exited 0.
  Phase 16 focused run gave `Ran 78 tests in 8.174s`, `OK`. Full suite gave
  `Ran 1619 tests in 256.562s`, `OK (skipped=56)`, exit 0. The CLI printed the
  `inqoris` usage lines. [VERIFIED BY COMMAND, VERIFIED BY EXECUTED TEST]
- No dependency install was needed. `pyproject.toml` still declares
  `dependencies = []`. [VERIFIED BY SOURCE INSPECTION]

## 10. Commit inventory

Each commit was staged by explicit path after inspecting
`git diff --cached --stat`. No unrelated file was staged. Nothing was pushed.

| Commit | Content | Size |
| --- | --- | --- |
| `bca8176` | Versioned public API, generated OpenAPI, evidence retrieval, investigation list fix, ADR-015, public API tests | 5 files, 681 insertions |
| `a87ca6f` | SDK package, SDK tests, support helpers, SDK, API, versioning and compatibility guides | 13 files, 1740 insertions |
| `d05a6b1` | Extension registry and schema, mixin wiring, extension and security tests, ADR-016, extension guides | 8 files, 1479 insertions |
| `06f0a3b` | Seven examples and their support module | 8 files, 410 insertions |
| report commit | This report | 1 file |

`src/inqoris/__init__.py` gained three comment lines only. The existing
`from chaosmind import __version__` line is unchanged, so the identity module
still exports `__version__`. [VERIFIED BY COMMAND]

After the four code commits, HEAD is 48 commits ahead of `origin/main`.
[VERIFIED BY COMMAND]

## 11. Remaining limitations and risks

- **No extension invoker.** A registered extension cannot do work. There is no
  loader for `domain_module`, `workflow_step`, `evidence_processor` or
  `external_service`, by design. The authorization boundary is ready for one.
  [VERIFIED BY SOURCE INSPECTION]
- **No process isolation for in-process code.** If an operator later writes a
  loader, that code runs with the platform's own permissions. The manifest
  budget is not a sandbox. ADR-016 records this. [VERIFIED BY SOURCE INSPECTION]
- **No per-organization extension quota.** Registration is bounded only by the
  admin role and the API rate limiter. [VERIFIED BY SOURCE INSPECTION]
- **No manifest signature.** Integrity relies on the stored digest and the audit
  trail. [VERIFIED BY SOURCE INSPECTION]
- **OpenAPI request bodies are coarse.** They are described as objects, because
  the platform validates request fields in the service layer. A per-route schema
  would be a second declaration that could disagree with the code. [VERIFIED BY
  SOURCE INSPECTION]
- **One duplicate route registration.** `POST /api/projects/{project}/fork` is
  registered twice with the same handler. It is harmless and produces one
  OpenAPI operation, so it was left alone rather than edited late in the phase.
  [VERIFIED BY SOURCE INSPECTION]
- **The extension schema is created lazily.** A database that never calls the
  registry reports extension schema 0, not 1. [VERIFIED BY EXECUTED TEST]
- **The SDK is synchronous only.** No async client. [VERIFIED BY SOURCE
  INSPECTION]
- **Docker sandbox tests still cannot run here**, so the 25 container isolation
  tests are unverified on this machine. The product refuses to execute code
  without a backend, which is the fail-closed path. [NOT VERIFIED]
- **The 18 dynamic fixture diagnosis tests** stay off by default. [NOT VERIFIED]
- **Only Windows with the local CPython was run.** Linux, macOS and other Python
  versions are unverified. [NOT VERIFIED]
- **No real provider.** `llm_interface` is registered and unavailable. No
  language-model output exists in this build. [VERIFIED BY SOURCE INSPECTION]

## 12. Acceptance matrix

| # | Criterion | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Public API contracts documented and tested | PASS | `docs/PUBLIC_API_REFERENCE.md`; 15 contract tests; 78 Phase 16 tests pass |
| 2 | API compatibility preserved | PASS | Versioned and legacy surfaces compared on every route; 1619 tests pass |
| 3 | SDK installs and runs from a clean environment | PASS | Clean checkout, `pip`-free install path and `PYTHONPATH=src` both import and run; no dependency declared |
| 4 | SDK operations execute against the actual API | PASS | SDK tests run against a real loopback server; 7 examples exit 0 |
| 5 | Extension contracts implemented and validated | PASS | 13 manifest validation tests, schema version 1 |
| 6 | Custom extensions work through documented interfaces | PASS with a limit | Registration, activation, listing and the authorization boundary work; no invoker exists, so an extension cannot yet perform work. Custom agent adapters work end to end through the agent registry |
| 7 | Extension permissions and tenant boundaries tested | PASS | Budget, role, cross-tenant and authorization tests |
| 8 | Security tests cover the new attack surface | PASS | 19 cases in the security table above |
| 9 | Developer examples execute successfully | PASS | 7 of 7 exit 0 in the worktree, example 4 also in the clean checkout |
| 10 | Documentation matches the implementation | PASS | Route names, CLI flags, error codes and manifest fields checked against the code |
| 11 | Existing regression tests pass | PASS | 1619 tests, `OK (skipped=56)`, exit 0, worktree and clean checkout |
| 12 | Clean-checkout reproducibility established | PASS | `06f0a3b`, 809 files, focused and full suites pass |
| 13 | Remaining limitations recorded | PASS | Section 11 |

Criterion 6 is the one honest qualification: the extension contract is
implemented and enforced, and a caller can register, validate, activate, audit
and authorize an extension, but nothing in this build consumes a capability. It
is marked PASS with that limit rather than PASS without a note.

## 13. Blocked, unknown and owner decisions

BLOCKED:

- No work item is blocked. [VERIFIED BY COMMAND]
- Push, tag, release, deployment and any public marketplace remain outside the
  authorized scope and were not done. [VERIFIED BY COMMAND]

UNKNOWN:

- Whether the 25 Docker sandbox tests pass on a machine with a container
  backend. [NOT VERIFIED]
- Whether the 18 dynamic fixture tests pass when enabled. [NOT VERIFIED]
- Whether the suite passes on Linux, macOS or another Python version. [NOT
  VERIFIED]
- Whether a real provider would satisfy the agent adapter contract in practice.
  [NOT VERIFIED]
- Whether an operator's future extension loader can be made safe without a
  separate process. [NOT VERIFIED]

OWNER DECISIONS:

- Choose the first extension capability to make invokable, and decide whether
  that invoker is in-process (trusted deployment) or a separate supervised
  process. This is the natural Phase 17 subject.
- Decide whether to add a per-organization extension quota and a manifest
  signature.
- Decide whether to commit `research/` and the remaining historical `docs/`
  files as one archive commit. They are still untracked, unchanged.
- Decide when to push the 48 commits that are ahead of `origin/main`.
- Decide whether the duplicate `fork` route registration should be removed.

## 14. Recommendation for Phase 17

Recommended: **extension execution with isolation**, built on this contract.

1. Define one invoker interface per capability, starting with `external_service`
   (HTTPS call with allow list, timeout and response size limit) and
   `evidence_processor` (pure function over evidence, no database handle).
2. Route every invocation through `authorize_extension_operation`, which already
   enforces membership, capability, permission and status.
3. For any in-process loader, require an explicit operator allow list and record
   it in the audit trail. For untrusted code, use a separate process with a
   deadline, a memory cap and no database handle, and do not claim isolation
   until those controls are tested.
4. Add per-organization quotas and a manifest signature before any marketplace
   discussion.
5. Keep `v1` stable. Add `v2` only when a breaking change is unavoidable.

Do not start Phase 17 until the owner has chosen the invoker trust model.

## 15. How to verify this report

- `git log --oneline -5` shows `bca8176`, `a87ca6f`, `d05a6b1`, `06f0a3b` and
  the report commit.
- `git show --stat bca8176 a87ca6f d05a6b1 06f0a3b` shows the exact file sets.
- `git rev-list --count origin/main..HEAD` shows the distance from the remote.
- `PYTHONPATH=src python -m unittest tests.test_phase16_public_api tests.test_phase16_sdk tests.test_phase16_extensions tests.test_phase16_security`
  should give 78 tests, OK.
- `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`
  should give 1619 tests, OK, 56 skipped.
- `PYTHONPATH=src python examples/phase16/04_custom_agent_adapter.py` should
  print a provider note that names `acme-internal-deterministic`.
- `curl -s http://127.0.0.1:8000/api/v1/openapi.json` on a running server
  returns the generated document; `/api/v2/version` returns
  `unsupported_api_version`.
