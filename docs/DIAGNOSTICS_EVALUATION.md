# Diagnostics evaluation

Evaluation runner: `scripts/evaluate_project_diagnostics.py`.
Fixtures: `tests/fixtures/project_diagnostics/` (positive, clean, held_out).
Expected findings: `tests/fixtures/project_diagnostics/expected.json`.

## Fixture inventory

- Positive fixtures: 15 (some contain two or three defects).
- Clean fixtures: 6.
- Held-out fixtures: 8.
- Total fixtures: 29.
- Expected findings total: 20.

Positive fixtures: bad_json, build_log, build_log_two, config_multi, dep_mismatch, duplicate_config, empty_readme, missing_manifest, missing_readme, multi_defect, nested_src, readme_stub, syntax_error, unresolved_multi, unresolved_ref.

Clean fixtures: basic, data_only, declared_not_installed, nested_readme, src_layout, unusual_imports.

Held-out fixtures: agree_manifests, case1, empty_log, eval_comment, import_string, readme_title_only, valid_relative.

## Measured results on author-written fixtures

- Duration: 0.036 s.
- Overall expected: 20; actual: 20; true positives: 20; false positives: 0; false negatives: 0.
- Overall precision: 1.000.
- Overall recall: 1.000.
- `project_structure_summary` shows n/a for precision and recall because it has no findings and no denominator.

Per category:

| Category | Expected | Actual | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|---|---|
| syntax_error | 4 | 4 | 4 | 0 | 0 | 1.000 | 1.000 |
| missing_required_file | 3 | 3 | 3 | 0 | 0 | 1.000 | 1.000 |
| documentation_completeness | 3 | 3 | 3 | 0 | 0 | 1.000 | 1.000 |
| unresolved_local_reference | 5 | 5 | 5 | 0 | 0 | 1.000 | 1.000 |
| dependency_inconsistency | 1 | 1 | 1 | 0 | 0 | 1.000 | 1.000 |
| duplicate_configuration_entry | 2 | 2 | 2 | 0 | 0 | 1.000 | 1.000 |
| configuration_inconsistency | 2 | 2 | 2 | 0 | 0 | 1.000 | 1.000 |
| build_log_interpretation | 2 | 2 | 2 | 0 | 0 | 1.000 | 1.000 |
| project_structure_summary | 0 | 0 | 0 | 0 | 0 | n/a | n/a |

Matching is exact by category, file and line.

## Held-out results

All 8 held-out cases produced their expected result (0 unexpected findings).

## Important limitation

These fixtures are written by the same author as the checks. A score of 1.000 on them is a self-test. It is not independent third-party ground truth and it is not evidence of real-world precision.

## Real-corpus audit

Run on `examples/sample_project/`:
- Duration: 0.002 s.
- Files: 4. Findings: 1.
- Finding: `missing_required_file`, project, no manifest. Verdict: correct.
- False positives: 0. Precision: 1/1 = 1.000.

Run on this repository's `src/` tree:
- Duration: 0.962 s.
- Files: 422. Findings: 14.
- 12 findings are `unresolved_local_reference` for third-party modules (cryptography, boto3, webview, pycparser, tomli). Verdict: false positives, because `src/` was scanned without the repository root manifest that declares those dependencies.
- 1 finding is `documentation_completeness`, no README in `src/`. Verdict: true for a standalone scan of `src/`, but expected in this repository because the README is at the repository root.
- 1 finding is `missing_required_file`, no manifest in `src/`. Verdict: true for a standalone scan of `src/`, but expected in this repository because the manifest is at the repository root.
- False positives: 12. Precision: 3/15 = 0.200 if the two project-level findings are accepted, or 1/15 = 0.067 if `src/` is not treated as a standalone project.

## Unsupported cases

Security vulnerability scanning, secret detection, dynamic code execution, shell command injection checks, SQL injection semantics, swallowed exception semantics, and performance profiling are not implemented.
