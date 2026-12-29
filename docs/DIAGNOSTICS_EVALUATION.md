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

## Severity rule

Every finding carries a `severity` field with value `error`, `warning` or `info`.

- error: syntax_error, missing_required_file, configuration_inconsistency.
- warning: unresolved_local_reference, dependency_inconsistency, duplicate_configuration_entry, build_log_interpretation.
- info: documentation_completeness, project_structure_summary.

An undeclared third-party import is a warning at most. A missing local module is a warning. A syntax error and a missing manifest are errors. A missing README is info.

## Repeat-deduplication rule

One finding is produced per root cause, not per line. An undeclared or missing import that appears on many lines produces one finding for that module, with the first location as the line and the other lines in the evidence. Repeated documentation and manifest findings are also emitted once.

## Three-corpus measurement

| Corpus | Duration | Files | Findings | Findings per 1000 files | Hand verdict |
|---|---|---|---|---|---|
| examples/sample_project/ | 0.002 s | 4 | 1 | 250.0 | 1 correct (missing manifest), 0 false positives. Precision 1.000. |
| src/ | 0.963 s | 422 | 0 | 0.0 | No findings. Precision n/a (no findings). |
| repository root | 3.556 s | 7299 | 1096 | 150.2 | 1084 undeclared-import warnings, 5 syntax errors, 2 invalid JSON, 2 duplicate keys, 3 info README stubs/empty. Most warnings are true under the rule but come from tests, demos, research and scratchpad files. The 7 errors are intentional fixture defects or a scratch file. Precision on the root is not a useful customer number because the scan mixes project code with tests, demos, fixtures and build artifacts. |

## Important limitation

The fixtures are written by the same author as the checks. A score of 1.000 on them is a self-test. It is not independent third-party ground truth and it is not evidence of real-world precision. The repository root scan is the real-world sample, and it shows that the import rule is noisy on mixed trees; scanning `src/` alone gives 0 findings and 0 false positives.

## Unsupported cases

Security vulnerability scanning, secret detection, dynamic code execution, shell command injection checks, SQL injection semantics, swallowed exception semantics, and performance profiling are not implemented.
