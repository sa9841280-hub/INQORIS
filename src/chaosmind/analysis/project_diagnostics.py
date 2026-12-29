"""Non-invasive software-quality diagnostics for a local project.

This module never executes or imports project code. It parses files, reads
configuration and logs, and reports findings with evidence. It does not scan
for security vulnerabilities or run any project command.
"""

from __future__ import annotations

import ast
import configparser
import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

SUPPORTED_CATEGORIES = [
    "syntax_error",
    "missing_required_file",
    "documentation_completeness",
    "unresolved_local_reference",
    "dependency_inconsistency",
    "duplicate_configuration_entry",
    "configuration_inconsistency",
    "build_log_interpretation",
    "project_structure_summary",
]


_SEVERITY_BY_CATEGORY = {
    "syntax_error": "error",
    "missing_required_file": "error",
    "configuration_inconsistency": "error",
    "documentation_completeness": "info",
    "unresolved_local_reference": "warning",
    "dependency_inconsistency": "warning",
    "duplicate_configuration_entry": "warning",
    "build_log_interpretation": "warning",
    "project_structure_summary": "info",
}


def _rel(root: str, path: str) -> str:
    return os.path.relpath(path, root).replace(os.sep, "/")


def _finding(category, file, line, message, evidence, confidence,
            remediation, limitation):
    raw = "%s|%s|%s|%s" % (category, file, line, message)
    return {
        "id": "diag-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12],
        "category": category,
        "severity": _SEVERITY_BY_CATEGORY.get(category, "warning"),
        "file": file,
        "line": line,
        "message": message,
        "evidence": evidence,
        "confidence": confidence,
        "remediation": remediation,
        "limitation": limitation,
    }


def analyze_project(root: str, files: Optional[List[str]] = None,
                    log_text: Optional[str] = None,
                    log_path: Optional[str] = None) -> Dict[str, Any]:
    root = os.path.realpath(os.path.abspath(root))
    if not os.path.isdir(root):
        raise ValueError("project root does not exist: %s" % root)

    if files is None:
        discovered = []
        for dirpath, _dirs, filenames in os.walk(root):
            for name in filenames:
                discovered.append(os.path.join(dirpath, name))
        discovered.sort()
        files = [_rel(root, p) for p in discovered]
    else:
        files = [str(item).replace("\\", "/") for item in files]

    host_files = []
    for rel in files:
        host = os.path.join(root, *rel.split("/"))
        if os.path.isfile(host):
            host_files.append((rel, host))

    # Declared dependencies come from the project's own manifests. These are
    # used to decide whether a third-party import is expected, without
    # consulting the analysing machine's installed packages. When the scan
    # root has no manifest, the nearest ancestor directory that holds one is
    # also consulted, so scanning a subdirectory such as src/ does not create
    # false positives for dependencies declared by the parent project.
    declared_dependencies = set()
    manifest_sources = []

    def _normalize_dep_name(value: str) -> str:
        return value.split("==")[0].split(">=")[0].split("<=")[0]             .split("~=")[0].split("!=")[0].split(";")[0].strip()             .lower().replace("_", "-")

    def _parse_pyproject_deps(host: str) -> List[str]:
        deps: List[str] = []
        try:
            try:
                import tomllib
                with open(host, "rb") as handle:
                    data = tomllib.load(handle)
                proj = data.get("project", {}) or {}
                deps.extend(proj.get("dependencies", []) or [])
                for group in (proj.get("optional-dependencies", {}) or {}).values():
                    deps.extend(group or [])
            except ImportError:
                with open(host, "r", encoding="utf-8") as handle:
                    raw = handle.read()
                import re as _re
                for m in _re.finditer(r"=\s*\[(.*?)\]", raw, _re.S):
                    for item in _re.findall(r'''"([^"]*)"|'([^']*)''' , m.group(1)):
                        val = item[0] or item[1]
                        if val:
                            deps.append(val)
        except Exception:
            pass
        return deps

    def _parse_requirements_deps(host: str) -> List[str]:
        deps: List[str] = []
        try:
            with open(host, "r", encoding="utf-8") as handle:
                for raw_line in handle:
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    name = _normalize_dep_name(line)
                    if name:
                        deps.append(name)
        except (OSError, UnicodeError):
            pass
        return deps

    manifest_names = {"pyproject.toml", "setup.py", "setup.cfg",
                      "requirements.txt", "Pipfile", "poetry.lock"}

    # Manifests at the scan root.
    root_manifests = [(rel, host) for rel, host in host_files
                      if os.path.basename(rel) in manifest_names]
    if not root_manifests and os.path.basename(root) == "src":
        # Nearest ancestor directory that holds a manifest.
        parent = os.path.dirname(root)
        while parent and parent != root:
            found = []
            for name in sorted(manifest_names):
                candidate = os.path.join(parent, name)
                if os.path.isfile(candidate):
                    found.append((name, candidate))
            if found:
                root_manifests = [(os.path.relpath(host, root).replace(os.sep, "/"),
                                  host) for _name, host in found]
                break
            next_parent = os.path.dirname(parent)
            if next_parent == parent:
                break
            parent = next_parent

    for rel, host in root_manifests:
        base = os.path.basename(host)
        if base == "requirements.txt":
            for name in _parse_requirements_deps(host):
                declared_dependencies.add(name)
        elif base == "pyproject.toml":
            for dep in _parse_pyproject_deps(host):
                name = _normalize_dep_name(str(dep))
                if name:
                    declared_dependencies.add(name)
        manifest_sources.append(rel)

    manifest_source_label = ", ".join(manifest_sources) if manifest_sources else "(none)"

    findings: List[Dict[str, Any]] = []

    # 1. Syntax and parsing errors (Python files only, parse only).
    py_files = [(rel, host) for rel, host in host_files if rel.endswith(".py")]
    for rel, host in py_files:
        try:
            with open(host, "r", encoding="utf-8") as handle:
                source = handle.read()
        except (OSError, UnicodeError) as exc:
            findings.append(_finding(
                "syntax_error", rel, None,
                "Could not read Python file: %s" % exc,
                str(exc), "low",
                "Check file encoding and permissions.",
                "Only UTF-8 text files are parsed.",
            ))
            continue
        try:
            ast.parse(source, filename=rel)
        except SyntaxError as exc:
            findings.append(_finding(
                "syntax_error", rel, exc.lineno,
                "Python syntax error: %s" % (exc.msg or "invalid syntax"),
                (exc.text or "").strip() or "<no source line>",
                "high",
                "Fix the syntax error before running or importing this file.",
                "Only syntax is checked; no execution or import is performed.",
            ))

    # 2. Project structure summary (informational, not a finding).
    by_ext: Dict[str, int] = {}
    for rel, _host in host_files:
        ext = os.path.splitext(rel)[1].lower() or "(no extension)"
        by_ext[ext] = by_ext.get(ext, 0) + 1
    top_level = sorted({rel.split("/")[0] for rel in files if "/" not in rel})
    dir_count = len({os.path.dirname(rel) for rel in files if "/" in rel})

    # 3. Documentation completeness.
    readme_candidates = [f for f in files if os.path.basename(f).lower()
                        .startswith("readme")]
    ancestor_has_readme = False
    if not readme_candidates and os.path.basename(root) == "src":
        parent = os.path.dirname(root)
        while parent and parent != root:
            try:
                if any(name.lower().startswith("readme")
                       for name in os.listdir(parent)):
                    ancestor_has_readme = True
                    break
            except OSError:
                pass
            next_parent = os.path.dirname(parent)
            if next_parent == parent:
                break
            parent = next_parent
    if not readme_candidates and not ancestor_has_readme:
        findings.append(_finding(
            "documentation_completeness", "project", None,
            "No README file found in the project root.",
            "Expected one of README.md, README.rst, README.txt.",
            "medium",
            "Add a README describing the project and how to run it.",
            "Only presence is checked; content quality is not assessed.",
        ))
    else:
        for rel, host in host_files:
            if os.path.basename(rel).lower().startswith("readme"):
                try:
                    with open(host, "r", encoding="utf-8") as handle:
                        content = handle.read().strip()
                except (OSError, UnicodeError):
                    content = ""
                if not content:
                    findings.append(_finding(
                        "documentation_completeness", rel, 1,
                        "README file is empty.",
                        "File size 0 bytes of meaningful content.",
                        "medium",
                        "Add project documentation to the README.",
                        "Only emptiness is checked; completeness is not assessed.",
                    ))
                else:
                    lowered = content.lower()
                    if any(marker in lowered for marker in (
                            "todo", "tbd", "placeholder", "coming soon",
                            "stub", "lorem ipsum")):
                        findings.append(_finding(
                            "documentation_completeness", rel, 1,
                            "README looks like a stub.",
                            "README content: %s" % content[:80],
                            "medium",
                            "Replace the placeholder text with real project documentation.",
                            "Only placeholder markers are checked; content quality is not assessed.",
                        ))

    # 4. Missing required project files (manifest).
    manifest_names = {"pyproject.toml", "setup.py", "setup.cfg",
                      "requirements.txt", "Pipfile", "poetry.lock"}
    manifests = [f for f in files if os.path.basename(f) in manifest_names]
    if py_files and not manifests and not root_manifests:
        findings.append(_finding(
            "missing_required_file", "project", None,
            "No dependency or project manifest found.",
            "Expected one of: " + ", ".join(sorted(manifest_names)) + ".",
            "high",
            "Add a project manifest (for example pyproject.toml) declaring "
            "dependencies and metadata.",
            "Required-file set is a small fixed list; other valid layouts may "
            "be flagged.",
        ))

    # 5. Unresolved local project references (Python imports).
    top_level_modules = set()
    for rel, _host in host_files:
        if rel.endswith(".py"):
            top_level_modules.add(rel.split("/")[0].replace(".py", ""))
        if "/" in rel:
            top_level_modules.add(rel.split("/")[0])
    stdlib_names = getattr(sys, "stdlib_module_names", set())

    # Collect import issues first, then emit one finding per (file, module,
    # rule) so repeated imports of the same missing module produce one
    # finding, with every location listed in the evidence.
    import_issues = []

    def _walk_imports(node, conditional=False):
        new_conditional = conditional or isinstance(node, (ast.Try, ast.If))
        if isinstance(node, ast.ImportFrom) and not conditional:
            if node.level and node.level > 0:
                parts = rel.split("/")
                package_dir = parts[:-1]
                base_parts = package_dir[:len(package_dir) - (node.level - 1)]                     if node.level - 1 <= len(package_dir) else []
                module_name = node.module or ""
                target_rel = "/".join(base_parts + ([module_name.replace(".", "/")] if module_name else []))
                if not target_rel:
                    target_rel = "/".join(base_parts)
                candidates = [
                    target_rel + ".py",
                    target_rel + "/__init__.py",
                ]
                if not any(c in files for c in candidates if target_rel):
                    import_issues.append({
                        "rel": rel, "line": getattr(node, "lineno", None),
                        "key": "relative:" + (module_name or "."),
                        "rule": "local relative import target is missing",
                        "message": "Relative import target not found: %s"
                        % (module_name or "."),
                    })
            else:
                module_name = node.module or ""
                if module_name:
                    top = module_name.split(".")[0]
                    mod_path = module_name.replace(".", "/")
                    candidates = [mod_path + ".py", mod_path + "/__init__.py"]
                    if not any(c in files for c in candidates):
                        if top not in stdlib_names and top not in declared_dependencies:
                            if top in top_level_modules:
                                rule = "local module expected from project layout but file is missing"
                            else:
                                rule = ("module is not in the standard library and "
                                        "is not declared in project dependencies")
                            import_issues.append({
                                "rel": rel, "line": getattr(node, "lineno", None),
                                "key": "absolute:" + module_name,
                                "rule": rule,
                                "message": "Undeclared or missing import: %s" % module_name,
                            })
        elif isinstance(node, ast.Import) and not conditional:
            for alias in node.names:
                top = alias.name.split(".")[0]
                local_candidates = [top + ".py", top + "/__init__.py"]
                if any(c in files for c in local_candidates):
                    continue
                if top in stdlib_names:
                    continue
                if top in declared_dependencies:
                    continue
                if top in top_level_modules:
                    rule = "local module expected from project layout but file is missing"
                else:
                    rule = ("module is not in the standard library and "
                            "is not declared in project dependencies")
                import_issues.append({
                    "rel": rel, "line": getattr(node, "lineno", None),
                    "key": "absolute:" + alias.name,
                    "rule": rule,
                    "message": "Undeclared or missing import: %s" % alias.name,
                })
        for child in ast.iter_child_nodes(node):
            _walk_imports(child, new_conditional)

    for rel, host in py_files:
        try:
            with open(host, "r", encoding="utf-8") as handle:
                source = handle.read()
            tree = ast.parse(source, filename=rel)
        except (SyntaxError, OSError, UnicodeError):
            continue
        _walk_imports(tree)

    # Deduplicate by (file, issue key, rule).
    grouped: dict = {}
    for issue in import_issues:
        group_key = (issue["rel"], issue["key"], issue["rule"])
        grouped.setdefault(group_key, []).append(issue["line"])

    for (rel, _key, rule), lines in grouped.items():
        lines = sorted(set(line for line in lines if line is not None))
        first_line = lines[0] if lines else None
        line_text = ", ".join(str(line) for line in lines) if lines else "?"
        message = "%s (rule: %s; manifests checked: %s)" % (
            import_issues and [i["message"] for i in import_issues
                               if i["rel"] == rel and i["rule"] == rule
                               and i["key"] == _key][0] or "",
            rule, manifest_source_label)
        findings.append(_finding(
            "unresolved_local_reference", rel, first_line,
            message,
            "import statements at lines %s" % line_text,
            "medium",
            "Declare the dependency, create the missing module, or correct the import.",
            "Resolution uses only local files, standard library names, and "
            "dependencies declared in the project manifest.",
        ))

    # 6. Dependency declaration inconsistencies.
    req_file = None
    for rel, host in host_files:
        if os.path.basename(rel) == "requirements.txt":
            req_file = (rel, host)
            break
    req_packages: List[str] = []
    if req_file:
        rel, host = req_file
        try:
            with open(host, "r", encoding="utf-8") as handle:
                for lineno, raw_line in enumerate(handle, 1):
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    # duplicate detection within requirements.txt
                    name = line.split("==")[0].split(">=")[0].split("<=")[0] \
                        .split("~=")[0].split("!=")[0].split(";")[0].strip() \
                        .lower().replace("_", "-")
                    if name:
                        req_packages.append(name)
        except (OSError, UnicodeError):
            pass
        # duplicate entries
        seen = set()
        dupes = set()
        for name in req_packages:
            if name in seen:
                dupes.add(name)
            seen.add(name)
        for name in sorted(dupes):
            findings.append(_finding(
                "dependency_inconsistency", rel, None,
                "Duplicate dependency declaration: %s" % name,
                "Package appears more than once in requirements.txt.",
                "high",
                "Remove the duplicate dependency line.",
                "Only exact normalized package names are compared.",
            ))

    # pyproject dependencies
    pyproject_file = None
    for rel, host in host_files:
        if os.path.basename(rel) == "pyproject.toml":
            pyproject_file = (rel, host)
            break
    pyproject_packages: List[str] = []
    if pyproject_file:
        rel, host = pyproject_file
        try:
            try:
                import tomllib
                with open(host, "rb") as handle:
                    data = tomllib.load(handle)
                deps = data.get("project", {}).get("dependencies", []) or []
            except ImportError:
                with open(host, "r", encoding="utf-8") as handle:
                    raw = handle.read()
                import re as _re
                m = _re.search(r"dependencies\s*=\s*\[(.*?)\]", raw, _re.S)
                deps = []
                if m:
                    for item in _re.findall(r'"([^"]*)"|\'([^\']*)\'', m.group(1)):
                        val = item[0] or item[1]
                        if val:
                            deps.append(val)
            for dep in deps:
                name = str(dep).split("==")[0].split(">=")[0].split("<=")[0] \
                    .split("~=")[0].split("!=")[0].split(";")[0].strip() \
                    .lower().replace("_", "-")
                if name:
                    pyproject_packages.append(name)
            # duplicate detection
            seen = set()
            dupes = set()
            for name in pyproject_packages:
                if name in seen:
                    dupes.add(name)
                seen.add(name)
            for name in sorted(dupes):
                findings.append(_finding(
                    "dependency_inconsistency", rel, None,
                    "Duplicate dependency declaration: %s" % name,
                    "Package appears more than once in pyproject.toml.",
                    "high",
                    "Remove the duplicate dependency entry.",
                    "Only exact normalized package names are compared.",
                ))
        except Exception as exc:
            findings.append(_finding(
                "configuration_inconsistency", rel, None,
                "Could not parse pyproject.toml: %s" % exc,
                str(exc), "high",
                "Fix the TOML syntax.",
                "Uses the standard library tomllib; older Python may lack it.",
            ))
    # cross-file dependency inconsistency
    if req_file and pyproject_file and req_packages and pyproject_packages:
        req_set = set(req_packages)
        py_set = set(pyproject_packages)
        if req_set != py_set:
            only_req = sorted(req_set - py_set)
            only_py = sorted(py_set - req_set)
            findings.append(_finding(
                "dependency_inconsistency", req_file[0], None,
                "Dependency sets differ between requirements.txt and pyproject.toml.",
                "Only in requirements.txt: %s; only in pyproject.toml: %s"
                % (", ".join(only_req) or "(none)",
                   ", ".join(only_py) or "(none)"),
                "medium",
                "Align the two dependency lists.",
                "Compares normalized package names only, not versions.",
            ))

    # 7. Duplicate configuration entries and config inconsistencies.
    for rel, host in host_files:
        base = os.path.basename(rel).lower()
        if base.endswith(".json"):
            try:
                with open(host, "r", encoding="utf-8") as handle:
                    raw = handle.read()
                # detect duplicate keys
                dup_keys = []

                def _hook(pairs):
                    seen_keys = set()
                    for key, _value in pairs:
                        if key in seen_keys:
                            dup_keys.append(key)
                        seen_keys.add(key)
                    return dict(pairs)
                try:
                    json.loads(raw, object_pairs_hook=_hook)
                except json.JSONDecodeError as exc:
                    findings.append(_finding(
                        "configuration_inconsistency", rel, exc.lineno,
                        "Invalid JSON: %s" % exc.msg,
                        (exc.doc or "").splitlines()[exc.lineno - 1]
                        if exc.lineno and exc.doc else str(exc),
                        "high",
                        "Fix the JSON syntax.",
                        "Only JSON syntax is checked.",
                    ))
                    continue
                for key in sorted(set(dup_keys)):
                    findings.append(_finding(
                        "duplicate_configuration_entry", rel, None,
                        "Duplicate JSON key: %s" % key,
                        "Key appears more than once in the object.",
                        "high",
                        "Remove the duplicate key.",
                        "Nested duplicate keys are reported by key name only.",
                    ))
            except (OSError, UnicodeError) as exc:
                findings.append(_finding(
                    "configuration_inconsistency", rel, None,
                    "Could not read configuration file: %s" % exc,
                    str(exc), "low",
                    "Check file encoding and permissions.",
                    "Only UTF-8 text files are parsed.",
                ))
        elif base.endswith((".ini", ".cfg")):
            try:
                with open(host, "r", encoding="utf-8") as handle:
                    raw_lines = handle.readlines()
            except (OSError, UnicodeError) as exc:
                findings.append(_finding(
                    "configuration_inconsistency", rel, None,
                    "Could not read configuration file: %s" % exc,
                    str(exc), "low",
                    "Check file encoding and permissions.",
                    "Only UTF-8 text files are parsed.",
                ))
                continue
            # duplicate key detection by section
            section = None
            seen_keys: Dict[str, set] = {}
            for lineno, raw_line in enumerate(raw_lines, 1):
                stripped = raw_line.strip()
                if not stripped or stripped.startswith(("#", ";")):
                    continue
                if stripped.startswith("[") and stripped.endswith("]"):
                    section = stripped
                    seen_keys.setdefault(section, set())
                    continue
                if "=" in stripped:
                    key = stripped.split("=", 1)[0].strip()
                    if section is None:
                        section = "(global)"
                        seen_keys.setdefault(section, set())
                    if key in seen_keys.get(section, set()):
                        findings.append(_finding(
                            "duplicate_configuration_entry", rel, lineno,
                            "Duplicate configuration key '%s' in section %s."
                            % (key, section),
                            stripped, "high",
                            "Remove or merge the duplicate entry.",
                            "Only exact key names within a section are compared.",
                        ))
                    seen_keys.setdefault(section, set()).add(key)
            # configparser parse check
            parser = configparser.ConfigParser()
            try:
                parser.read_string("".join(raw_lines))
            except configparser.Error as exc:
                findings.append(_finding(
                    "configuration_inconsistency", rel, None,
                    "Invalid INI configuration: %s" % exc,
                    str(exc), "high",
                    "Fix the configuration syntax.",
                    "Uses configparser; some advanced syntax may differ.",
                ))
        elif base.endswith(".toml"):
            try:
                try:
                    import tomllib
                    with open(host, "rb") as handle:
                        tomllib.load(handle)
                except ImportError:
                    import configparser
                    with open(host, "r", encoding="utf-8") as handle:
                        raw = handle.read()
                    parser = configparser.ConfigParser()
                    parser.read_string(raw)
            except Exception as exc:
                findings.append(_finding(
                    "configuration_inconsistency", rel, None,
                    "Invalid TOML: %s" % exc,
                    str(exc), "high",
                    "Fix the TOML syntax.",
                    "Uses the standard library tomllib.",
                ))
        elif base.endswith(".env"):
            try:
                with open(host, "r", encoding="utf-8") as handle:
                    raw_lines = handle.readlines()
            except (OSError, UnicodeError) as exc:
                continue
            seen_keys = set()
            for lineno, raw_line in enumerate(raw_lines, 1):
                stripped = raw_line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if "=" in stripped:
                    key = stripped.split("=", 1)[0].strip()
                    if key in seen_keys:
                        findings.append(_finding(
                            "duplicate_configuration_entry", rel, lineno,
                            "Duplicate environment variable: %s" % key,
                            stripped, "high",
                            "Remove the duplicate variable.",
                            "Only exact key names are compared.",
                        ))
                    seen_keys.add(key)

    # 8. Build and test log interpretation.
    text = log_text
    if text is None and log_path:
        host_log = log_path
        if not os.path.isabs(host_log):
            host_log = os.path.join(root, *host_log.split("/"))
        if os.path.isfile(host_log):
            try:
                with open(host_log, "r", encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
                log_rel = _rel(root, host_log) if os.path.commonpath(
                    [root, os.path.realpath(host_log)]) == root else host_log
            except OSError:
                text = None
                log_rel = log_path
        else:
            log_rel = log_path
    else:
        log_rel = log_path or "supplied log"
    if text:
        issue_lines = []
        for lineno, raw_line in enumerate(text.splitlines(), 1):
            lowered = raw_line.lower()
            if any(token in lowered for token in (
                    "error", "fail", "traceback", "assertionerror",
                    "modulenotfounderror", "exception")):
                issue_lines.append((lineno, raw_line.strip()))
        if issue_lines:
            sample = "; ".join(line for _, line in issue_lines[:5])
            findings.append(_finding(
                "build_log_interpretation", log_rel, issue_lines[0][0],
                "Build or test log contains %d issue line(s)." % len(issue_lines),
                sample, "medium",
                "Open the log and fix the reported failures.",
                "Only keyword matching is used; false positives are possible.",
            ))

    # Sort findings by file, line, category.
    findings.sort(key=lambda f: (f["file"] or "", f["line"] or 0, f["category"]))

    return {
        "summary": {
            "files_analyzed": len(host_files),
            "findings": len(findings),
            "by_category": {
                cat: sum(1 for f in findings if f["category"] == cat)
                for cat in SUPPORTED_CATEGORIES
            },
            "structure": {
                "total_files": len(host_files),
                "by_extension": by_ext,
                "top_level_entries": top_level,
                "directory_count": dir_count,
            },
            "documentation": {
                "readme_files": readme_candidates,
            },
            "dependencies": {
                "manifests": manifests,
                "requirements_packages": req_packages if req_file else [],
                "pyproject_packages": pyproject_packages if pyproject_file else [],
            },
            "analysis": "project_diagnostics",
        },
        "findings": findings,
        "provenance": {
            "root": root,
            "files": [
                {"path": rel, "bytes": os.path.getsize(host)}
                for rel, host in host_files
            ],
        },
        "limits": {
            "max_findings": None,
            "skipped": [],
        },
        "generated_at": None,
    }