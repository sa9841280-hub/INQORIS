"""Static Python source code review operation.

Operation name: ``code.review.static``.

The operation uses the existing analysis functions in
``chaosmind.analysis.cross_file`` (``analyze_program``) and does not
reimplement parsing or analysis. ``analyze_program`` calls ``analyze_tree``
from ``chaosmind.analysis.static_reasoning`` first and adds cross-file evidence
from the program graph. It is used for every file count, including one file,
so the output has one consistent shape.

Provenance is kept in the result JSON only. The collab layer has no generic
per-execution evidence table: ``evidence_v2`` records are in memory, and the
existing evidence columns belong to investigations, reviews and agent runs.
"""
from __future__ import annotations

import hashlib
import os
import time
from typing import Any, Dict, List

from chaosmind.analysis.cross_file import analyze_program
from chaosmind.paths import PathContractError, resolve_in_root

from .operations import Operation, register
from .security import user_key_dir

OPERATION_NAME = "code.review.static"
MAX_FILES = 200
MAX_FINDINGS_DEFAULT = 200
MAX_FINDINGS_LIMIT = 500
ALLOWED_KEYS = frozenset({"root", "files", "max_findings"})
SEVERITY_BY_CLASS = {"direct": "high", "inferred": "medium", "heuristic": "low"}
SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}
ANALYSIS_FUNCTION = "analyze_program"


def _inqoris_user_data_dir() -> str:
    return os.path.dirname(user_key_dir())


def _analysis_root_env_entries() -> List[str]:
    entries: List[str] = []
    for name in ("CHAOSMIND_ANALYSIS_ROOT", "CHAOSMIND_ANALYSIS_ROOTS"):
        raw = os.environ.get(name)
        if not raw or not raw.strip():
            continue
        if name.endswith("ROOTS"):
            entries.extend(part.strip() for part in raw.split(os.pathsep)
                           if part.strip())
        else:
            entries.append(raw.strip())
    return entries


def _allowed_roots() -> List[str]:
    entries = _analysis_root_env_entries()
    if not entries:
        entries = [_inqoris_user_data_dir()]
    # The INQORIS user data folder is always an allowed base.
    entries.append(_inqoris_user_data_dir())
    roots = []
    seen = set()
    for entry in entries:
        root = os.path.normcase(
            os.path.realpath(os.path.abspath(entry)))
        if root not in seen:
            seen.add(root)
            roots.append(root)
    return roots


def _default_analysis_root() -> str:
    entries = _analysis_root_env_entries()
    if entries:
        return entries[0]
    return _inqoris_user_data_dir()


def _protected_analysis_paths() -> List[str]:
    paths = [user_key_dir()]
    db_path = os.environ.get("CHAOSMIND_DB_PATH", "chaosmind_platform.db")
    paths.append(os.path.abspath(db_path))
    result = []
    for path in paths:
        try:
            result.append(os.path.normcase(
                os.path.realpath(os.path.abspath(path))))
        except OSError:
            result.append(os.path.normcase(os.path.abspath(path)))
    return result


def _root_contains_protected_path(root: str) -> bool:
    target = os.path.normcase(os.path.realpath(os.path.abspath(root)))
    # The default INQORIS user data folder is allowed even though it
    # contains the key folder; explicit roots that contain protected
    # paths are refused.
    if target == os.path.normcase(
            os.path.realpath(os.path.abspath(_inqoris_user_data_dir()))):
        return False
    for protected in _protected_analysis_paths():
        try:
            if os.path.commonpath([target, protected]) == target:
                return True
        except ValueError:
            continue
    return False


def _within_allowed_base(path: str) -> bool:
    target = os.path.normcase(os.path.realpath(os.path.abspath(path)))
    for base in _allowed_roots():
        try:
            if os.path.commonpath([base, target]) == base:
                return True
        except ValueError:
            continue
    return False


def _is_absolute_file_path(path: str) -> bool:
    if os.path.isabs(path):
        return True
    if os.path.splitdrive(path)[0]:
        return True
    return path.startswith(("/", "\\"))


def _discover_python_files(root: str) -> List[str]:
    discovered: List[str] = []

    def _onerror(exc: OSError) -> None:
        raise OSError(
            "analysis root is not readable: %s (%s)" % (root, exc)) from exc

    for dirpath, _dirnames, filenames in os.walk(root, onerror=_onerror):
        for name in filenames:
            if name.endswith(".py"):
                full = os.path.join(dirpath, name)
                relative = os.path.relpath(full, root).replace(os.sep, "/")
                discovered.append(relative)
    discovered.sort()
    return discovered


def _require_readable_root(root: str) -> str:
    real_root = os.path.realpath(os.path.abspath(root))
    if not os.path.isdir(real_root):
        raise ValueError(
            "analysis root does not exist or is not a directory: %s" % root)
    if not _within_allowed_base(real_root):
        raise ValueError(
            "analysis root is outside the allowed analysis roots: %s" % root)
    if _root_contains_protected_path(real_root):
        raise ValueError(
            "analysis root must not contain the INQORIS database or key folder: %s"
            % root)
    try:
        os.listdir(real_root)
    except OSError as exc:
        raise OSError(
            "analysis root is not readable: %s (%s)" % (root, exc)) from exc
    return real_root


class CodeReviewStaticOperation(Operation):
    """Static review of a Python source tree through the real analysis path."""

    name = OPERATION_NAME

    def validate(self, request: Any) -> List[str]:
        if not isinstance(request, dict):
            return ["request must be an object"]
        errors: List[str] = []
        for key in sorted(request.keys()):
            if key not in ALLOWED_KEYS:
                errors.append("unknown request key: %s" % key)

        root = request.get("root")
        if root is None or (isinstance(root, str) and not root.strip()):
            root = None
        elif not isinstance(root, str):
            errors.append("root must be a string")
        elif not os.path.isabs(root):
            errors.append("root must be an absolute path")
        else:
            real_root = os.path.realpath(os.path.abspath(root))
            if not os.path.isdir(real_root):
                errors.append("root must be an existing directory")
            elif not _within_allowed_base(real_root):
                errors.append("root is outside the allowed analysis roots")
            elif _root_contains_protected_path(real_root):
                errors.append(
                    "root must not contain the INQORIS database or key folder")

        if "files" in request:
            files = request["files"]
            if not isinstance(files, list):
                errors.append("files must be a list")
            else:
                if len(files) > MAX_FILES:
                    errors.append(
                        "files must contain at most %d entries" % MAX_FILES)
                for index, item in enumerate(files):
                    if not isinstance(item, str) or not item.strip():
                        errors.append(
                            "files[%d] must be a non-empty string" % index)
                        continue
                    if _is_absolute_file_path(item):
                        errors.append(
                            "files[%d] must be a relative path: %s" % (index, item))
                        continue
                    if ".." in item.replace("\\", "/").split("/"):
                        errors.append(
                            "files[%d] must not contain '..': %s" % (index, item))
                    if not item.endswith(".py"):
                        errors.append(
                            "files[%d] must be a .py file: %s" % (index, item))

        if "max_findings" in request:
            value = request["max_findings"]
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value < 1 or value > MAX_FINDINGS_LIMIT:
                errors.append(
                    "max_findings must be an integer between 1 and %d"
                    % MAX_FINDINGS_LIMIT)
        return errors

    def run(self, context: Dict[str, Any], request: Dict[str, Any]) -> Dict[str, Any]:
        errors = self.validate(request)
        if errors:
            raise ValueError("; ".join(errors))
        root = request.get("root")
        if root is None or (isinstance(root, str) and not root.strip()):
            root = _default_analysis_root()
        real_root = _require_readable_root(root)

        if "files" in request:
            selected = list(request["files"])
            files_truncated = False
        else:
            discovered = _discover_python_files(real_root)
            files_truncated = len(discovered) > MAX_FILES
            selected = discovered[:MAX_FILES]
        max_findings = request.get("max_findings", MAX_FINDINGS_DEFAULT)

        report = analyze_program(real_root, selected)

        skipped: List[Dict[str, str]] = []
        error_paths = set()
        for error in report.parse_errors:
            path = error.get("path")
            error_paths.add(path)
            reason = error.get("message") or error.get("status") or "analysis failed"
            skipped.append({"path": path, "reason": reason})

        provenance_files: List[Dict[str, Any]] = []
        for relative in sorted(selected):
            if relative in error_paths:
                continue
            try:
                host_path = resolve_in_root(
                    relative, real_root, must_exist=True, check_symlinks=True)
                with open(host_path, "rb") as handle:
                    raw = handle.read()
            except (PathContractError, OSError) as exc:
                skipped.append({
                    "path": relative,
                    "reason": "cannot read file for provenance: %s" % exc,
                })
                continue
            provenance_files.append({
                "path": relative,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
            })

        all_findings: List[Dict[str, Any]] = []
        for item in report.evidence:
            severity = SEVERITY_BY_CLASS.get(item.evidence_class, "low")
            all_findings.append({
                "id": item.evidence_id,
                "severity": severity,
                "kind": item.evidence_type,
                "file": item.path,
                "line": item.line_start if item.line_start is not None else None,
                "message": "%s: %s" % (item.relationship, item.detail),
            })
        all_findings.sort(key=lambda finding: (
            -SEVERITY_RANK.get(finding["severity"], 0),
            finding["file"] or "",
            finding["line"] if finding["line"] is not None else 0,
            finding["id"],
        ))
        by_severity = {"high": 0, "medium": 0, "low": 0}
        for finding in all_findings:
            by_severity[finding["severity"]] = (
                by_severity.get(finding["severity"], 0) + 1)
        findings = all_findings[:max_findings]
        findings_truncated = len(all_findings) > max_findings

        return {
            "summary": {
                "files_analyzed": len(provenance_files),
                "findings": len(all_findings),
                "by_severity": by_severity,
                "analysis": ANALYSIS_FUNCTION,
            },
            "findings": findings,
            "provenance": {
                "root": real_root,
                "files": provenance_files,
            },
            "limits": {
                "max_files": MAX_FILES,
                "max_findings": max_findings,
                "files_truncated": files_truncated,
                "findings_truncated": findings_truncated,
                "skipped": skipped,
            },
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }


register(CodeReviewStaticOperation())
