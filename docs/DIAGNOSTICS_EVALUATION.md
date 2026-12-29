# Diagnostics evaluation

Evaluation runner: `scripts/evaluate_project_diagnostics.py`.
Fixtures: `tests/fixtures/project_diagnostics/` (positive, clean, held_out).
Expected findings: `tests/fixtures/project_diagnostics/expected.json`.

## Fixture counts

- Positive fixtures: 9 (one planted defect each).
- Clean fixtures: 1.
- Held-out fixtures: 1.
- Total fixtures: 11.

## Measured results

- Duration: 0.014 s.
- Overall expected: 10; actual: 10; true positives: 10; false positives: 0; false negatives: 0.
- Overall precision: 1.000.
- Overall recall: 1.000.

## Per category

| Category | Expected | Actual | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|---|---|
| syntax_error | 2 | 2 | 2 | 0 | 0 | 1.00 | 1.00 |
| missing_required_file | 1 | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| documentation_completeness | 2 | 2 | 2 | 0 | 0 | 1.00 | 1.00 |
| unresolved_local_reference | 1 | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| dependency_inconsistency | 1 | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| duplicate_configuration_entry | 1 | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| configuration_inconsistency | 1 | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| build_log_interpretation | 1 | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| project_structure_summary | 0 | 0 | 0 | 0 | 0 | 1.00 | 1.00 |

## Held-out results

- held_out/case1: expected 1, actual 1, fp 0, fn 0.

## Unsupported cases

Security vulnerability scanning, secret detection, dynamic code execution, shell command injection checks, SQL injection semantics, swallowed exception semantics, and performance profiling are not implemented.
