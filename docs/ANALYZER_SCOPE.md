# Analyzer scope for project diagnostics

## Supported categories

- syntax_error: Python syntax and parse errors (parse only, never execute).
- missing_required_file: missing project manifest (pyproject.toml, setup.py, setup.cfg, requirements.txt, Pipfile, poetry.lock).
- documentation_completeness: missing or empty README, or a README that contains placeholder markers.
- unresolved_local_reference: relative or absolute imports whose target is missing or undeclared.
- dependency_inconsistency: duplicate dependency entries and mismatches between requirements.txt and pyproject.toml.
- duplicate_configuration_entry: duplicate keys in JSON, INI/CFG, TOML, or .env files.
- configuration_inconsistency: invalid JSON, INI, or TOML syntax.
- build_log_interpretation: keyword-based interpretation of a supplied build or test log.
- project_structure_summary: file counts by extension, directory count, top-level entries.

## Import resolution rule

An import is resolved, and not reported, when any of these is true:

1. A matching local file or package exists in the project.
2. The top-level module name is in the standard library.
3. The top-level module name is declared in the project's own requirements.txt or pyproject.toml.

An import is reported only when it is:

1. Local-looking but its file or package is missing, or
2. Not in the standard library and not declared in the project's own dependencies.

The finding message states which rule fired. The check does not use the installed packages on the analysing machine.

## Unsupported categories and why

- security_vulnerability_scan: no security pattern engine is implemented.
- secret_detection: no secret scanning in this analyzer.
- dynamic_code_execution: project code is never executed or imported.
- shell_command_injection_check: requires semantic understanding of subprocess calls; not implemented.
- sql_injection_semantics: requires data-flow analysis beyond the supported scope.
- swallowed_exception_semantics: requires control-flow analysis beyond the supported scope.
- performance_profiling: no runtime measurement is performed.

## Per-check limitation

- syntax_error: only syntax is checked; no execution or import is performed.
- missing_required_file: fixed list of manifest names; other valid layouts may be flagged.
- documentation_completeness: only presence, emptiness and placeholder markers are checked; content quality is not assessed.
- unresolved_local_reference: uses local files, standard library names, and dependencies declared in the project manifest. It does not verify installed packages.
- dependency_inconsistency: compares normalized package names only, not versions.
- duplicate_configuration_entry: only exact key names within a section are compared.
- configuration_inconsistency: only syntax is checked.
- build_log_interpretation: keyword matching only; false positives are possible.
- project_structure_summary: counts only; no quality judgement.

## Severity rule

Every finding carries a `severity` field with value `error`, `warning` or `info`.

- error: syntax_error, missing_required_file, configuration_inconsistency.
- warning: unresolved_local_reference, dependency_inconsistency, duplicate_configuration_entry, build_log_interpretation.
- info: documentation_completeness, project_structure_summary.

An undeclared third-party import is a warning at most. A missing local module is a warning. A syntax error and a missing manifest are errors. A missing README is info.

## Repeat-deduplication rule

One finding is produced per root cause, not per line. An undeclared or missing import that appears on many lines produces one finding for that module, with the first location as the line and the other lines in the evidence. Repeated documentation and manifest findings are also emitted once.
