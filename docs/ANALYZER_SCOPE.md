# Analyzer scope for project diagnostics

## Supported categories

- syntax_error: Python syntax and parse errors (parse only, never execute).
- missing_required_file: missing project manifest (pyproject.toml, setup.py, setup.cfg, requirements.txt, Pipfile, poetry.lock).
- documentation_completeness: missing or empty README.
- unresolved_local_reference: relative or local imports whose target file or package is missing, using sys.stdlib_module_names and importlib.util.find_spec to avoid flagging installed packages.
- dependency_inconsistency: duplicate dependency entries and mismatches between requirements.txt and pyproject.toml.
- duplicate_configuration_entry: duplicate keys in JSON, INI/CFG, TOML, or .env files.
- configuration_inconsistency: invalid JSON, INI, or TOML syntax.
- build_log_interpretation: keyword-based interpretation of a supplied build or test log.
- project_structure_summary: file counts by extension, directory count, top-level entries.

## Unsupported categories and why

- security_vulnerability_scan: no security pattern engine is implemented; the existing analyzer targets type and argument relationships.
- secret_detection: no secret scanning in this analyzer; secret scanning is a separate release-gate activity.
- dynamic_code_execution: project code is never executed or imported.
- shell_command_injection_check: requires semantic understanding of subprocess calls; not implemented.
- sql_injection_semantics: requires data-flow analysis beyond the supported scope.
- swallowed_exception_semantics: requires control-flow analysis beyond the supported scope.
- performance_profiling: no runtime measurement is performed.

## Per-check limitation

- syntax_error: only syntax is checked; no execution or import is performed.
- missing_required_file: fixed list of manifest names; other valid layouts may be flagged.
- documentation_completeness: only presence and emptiness are checked; content quality is not assessed.
- unresolved_local_reference: uses sys.stdlib_module_names and importlib.util.find_spec; some namespace packages may not be detected.
- dependency_inconsistency: compares normalized package names only, not versions.
- duplicate_configuration_entry: only exact key names within a section are compared.
- configuration_inconsistency: only syntax is checked.
- build_log_interpretation: keyword matching only; false positives are possible.
- project_structure_summary: counts only; no quality judgement.
