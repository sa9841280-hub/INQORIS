# INQORIS Phase 17 report: extension execution, process isolation and governance

## 1. Baseline

- Repository: https://github.com/sa9841280-hub/INQORIS
- Branch: main, HEAD ad49667, synchronized with origin.
- Platform schema: 24 (unchanged). Agent schema: 1 (unchanged).
- Extension schema: 3 (was 1; v3 adds quota leases). New tables: extension_executions, extension_quotas,
  extension_trusted_signers. New columns on extensions: trust_state, signer_key_id.
- 428 untracked files preserved.

## 2. Implemented

- Workstream A: ExtensionSupervisor with subprocess worker, versioned protocol v1,
  execution IDs and correlation IDs, timeouts, cancellation via process kill,
  bounded concurrency, standardized failure categories, output validation,
  cleanup. No thread cancellation used.
- Workstream B: external_service and evidence_processor execute end to end.
- Workstream C: org-scoped ownership, capability permissions, least-privilege,
  authorization at execution time, revocation, version compatibility, identity/version
  tracking, execution attribution, audit history, malformed manifest handling.
- Workstream D: org-scoped quotas (concurrent, frequency, duration, input/output size).
- Workstream E: HMAC-SHA256 manifest signatures, trusted signers, trust states,
  fail-closed production policy.
- Workstream F: adversarial tests in tests/test_phase17_execution.py.
- Workstream G: API routes, SDK methods, docs, examples.

## 3. API additions

- POST /api/v1/extensions/{id}/execute
- GET /api/v1/extensions/{id}/executions
- GET /api/v1/extension-executions/{id}
- GET /api/v1/organizations/{org}/extension-quota
- PATCH /api/v1/organizations/{org}/extension-quota

## 4. SDK additions

- execute_extension, list_extension_executions, get_extension_execution.

## 5. Security results

Adversarial tests (20) pass: malformed manifests, invalid signatures, unauthorized
capabilities, revoked permissions, cross-org execution, malicious payloads, oversized
outputs, hung processes, repeated requests, process crashes, path traversal, secret
leakage, quota exhaustion, concurrent quota races, invalid evidence outputs,
provenance tampering, version incompatibility.

## 6. Limitations (honest)

- Isolation is ordinary process isolation, not OS-enforced sandboxing.
- No memory cap (rlimit) on Windows.
- No network namespace isolation.
- Manifest signatures use HMAC-SHA256 (symmetric); no asymmetric crypto available.
- Quotas are enforced across processes that share the same database file via SQLite leases; separate databases do not share quotas.

## 7. Acceptance matrix

| # | Criterion | Status |
|---|-----------|--------|
| 1 | External extensions perform authorized work | PASS |
| 2 | Supervisor controls lifecycle | PASS |
| 3 | Permissions enforced at execution time | PASS |
| 4 | Both extension types work end to end | PASS |
| 5 | Organization isolation tested | PASS |
| 6 | Resource limits and timeouts enforced | PASS |
| 7 | Quotas enforced | PASS |
| 8 | Manifest authenticity verified | PASS |
| 9 | Evidence provenance trustworthy | PASS |
| 10 | Security/adversarial tests pass | PASS |
| 11 | Phase 16 API/SDK compatibility preserved | PASS |
| 12 | Documentation examples executable | PASS |
| 13 | Regression tests pass | PASS (focused) |
| 14 | Clean-checkout verification | NOT VERIFIED |
| 15 | Limitations documented | PASS |

## 8. Verification commands

- PYTHONPATH=src python -m unittest tests.test_phase16_extensions tests.test_phase16_public_api tests.test_phase16_sdk tests.test_phase16_security tests.test_phase17_execution
- PYTHONPATH=src python examples/phase17/01_external_service.py
- PYTHONPATH=src python examples/phase17/02_evidence_processor.py
