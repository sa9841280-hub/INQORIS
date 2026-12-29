"""Project diagnostics operations.

Operation names:
- ``project.structure.summary``
- ``project.diagnostics``
- ``project.diagnostics.report``
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from typing import Any, Dict, List

from chaosmind.analysis.project_diagnostics import analyze_project
from chaosmind.paths import PathContractError, resolve_in_root

from .operations import Operation, register
from .operations_code_review import _within_allowed_base

STRUCTURE_NAME = "project.structure.summary"
DIAGNOSTICS_NAME = "project.diagnostics"
REPORT_NAME = "project.diagnostics.report"

ALLOWED_DIAG_KEYS = frozenset({"root", "files", "max_findings", "log_file"})
ALLOWED_REPORT_KEYS = frozenset({"diagnostics", "out_dir", "title"})
DEFAULT_TITLE = "Project diagnostics"


def _validate_root(request, key="root", required=True):
    errors = []
    root = request.get(key)
    if root is None or (isinstance(root, str) and not root.strip()):
        if required:
            errors.append("root is required")
        return errors, root
    if not isinstance(root, str):
        errors.append("root must be a string")
        return errors, root
    if not os.path.isabs(root):
        errors.append("root must be an absolute path")
        return errors, root
    real_root = os.path.realpath(os.path.abspath(root))
    if not os.path.isdir(real_root):
        errors.append("root must be an existing directory")
    elif not _within_allowed_base(real_root):
        errors.append("root is outside the allowed analysis roots")
    return errors, root


class ProjectStructureSummaryOperation(Operation):
    name = STRUCTURE_NAME

    def validate(self, request):
        if not isinstance(request, dict):
            return ["request must be an object"]
        errors = []
        for key in sorted(request.keys()):
            if key not in ALLOWED_DIAG_KEYS:
                errors.append("unknown request key: %s" % key)
        rerrs, _ = _validate_root(request)
        errors.extend(rerrs)
        if "files" in request and not isinstance(request["files"], list):
            errors.append("files must be a list")
        if "log_file" in request and request["log_file"] is not None and \
                not isinstance(request["log_file"], str):
            errors.append("log_file must be a string")
        return errors

    def run(self, context, request):
        errors = self.validate(request)
        if errors:
            raise ValueError("; ".join(errors))
        root = request.get("root")
        if root is None or (isinstance(root, str) and not root.strip()):
            from .operations_code_review import _default_analysis_root
            root = _default_analysis_root()
        real_root = os.path.realpath(os.path.abspath(root))
        files = request.get("files")
        log_file = request.get("log_file")
        result = analyze_project(real_root, files=files, log_path=log_file)
        # Return summary-focused result.
        result["findings"] = []
        result["summary"]["findings"] = 0
        result["summary"]["by_category"] = {k: 0 for k in result["summary"]["by_category"]}
        return result


class ProjectDiagnosticsOperation(Operation):
    name = DIAGNOSTICS_NAME

    def validate(self, request):
        if not isinstance(request, dict):
            return ["request must be an object"]
        errors = []
        for key in sorted(request.keys()):
            if key not in ALLOWED_DIAG_KEYS:
                errors.append("unknown request key: %s" % key)
        rerrs, _ = _validate_root(request)
        errors.extend(rerrs)
        if "files" in request and not isinstance(request["files"], list):
            errors.append("files must be a list")
        if "max_findings" in request:
            value = request["max_findings"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                errors.append("max_findings must be a positive integer")
        if "log_file" in request and request["log_file"] is not None and \
                not isinstance(request["log_file"], str):
            errors.append("log_file must be a string")
        return errors

    def run(self, context, request):
        errors = self.validate(request)
        if errors:
            raise ValueError("; ".join(errors))
        root = request.get("root")
        if root is None or (isinstance(root, str) and not root.strip()):
            from .operations_code_review import _default_analysis_root
            root = _default_analysis_root()
        real_root = os.path.realpath(os.path.abspath(root))
        files = request.get("files")
        max_findings = request.get("max_findings")
        log_file = request.get("log_file")
        result = analyze_project(real_root, files=files, log_path=log_file)
        if max_findings is not None:
            findings = result["findings"][:max_findings]
            result["findings"] = findings
            result["summary"]["findings"] = len(result["findings"])
        # attach generated_at
        result["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        return result


def _render_diagnostics_report(diag, title, generated_at):
    summary = diag.get("summary") if isinstance(diag.get("summary"), dict) else {}
    findings = diag.get("findings") if isinstance(diag.get("findings"), list) else []
    lines = ["# " + title, "", "Generated at: " + generated_at, "", "## Summary", ""]
    lines.append("- files analyzed: %s" % summary.get("files_analyzed"))
    lines.append("- findings: %s" % summary.get("findings"))
    by_cat = summary.get("by_category") or {}
    if by_cat:
        lines.append("- by category: " + ", ".join(
            "%s %s" % (k, by_cat[k]) for k in sorted(by_cat) if by_cat[k]))
    prov = diag.get("provenance") or {}
    if prov.get("root"):
        lines.append("- root: " + str(prov["root"]))
    lines.extend(["", "## Findings", ""])
    if not findings:
        lines.append("No findings.")
    for index, finding in enumerate(findings, 1):
        item = finding if isinstance(finding, dict) else {}
        lines.append("### %d. [%s] %s" % (
            index, str(item.get("confidence") or "unknown").upper(),
            item.get("category") or "unknown"))
        lines.append("")
        location = str(item.get("file") or "unknown")
        if item.get("line") is not None:
            location += ":" + str(item["line"])
        lines.append("- File: " + location)
        lines.append("- Message: " + str(item.get("message") or ""))
        lines.append("- Evidence: " + str(item.get("evidence") or ""))
        lines.append("- Remediation: " + str(item.get("remediation") or ""))
        lines.append("- Limitation: " + str(item.get("limitation") or ""))
        if item.get("id"):
            lines.append("- Evidence id: " + str(item["id"]))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


class ProjectDiagnosticsReportOperation(Operation):
    name = REPORT_NAME

    def validate(self, request):
        if not isinstance(request, dict):
            return ["request must be an object"]
        errors = []
        for key in sorted(request.keys()):
            if key not in ALLOWED_REPORT_KEYS:
                errors.append("unknown request key: %s" % key)
        diag = request.get("diagnostics")
        if "diagnostics" not in request or diag is None:
            errors.append("diagnostics is required")
        elif not isinstance(diag, dict):
            errors.append("diagnostics must be an object")
        else:
            if not isinstance(diag.get("summary"), dict):
                errors.append("diagnostics.summary must be an object")
            if not isinstance(diag.get("findings"), list):
                errors.append("diagnostics.findings must be a list")
        out_dir = request.get("out_dir")
        if "out_dir" not in request or out_dir is None or \
                (isinstance(out_dir, str) and not out_dir.strip()):
            errors.append("out_dir is required")
        elif not isinstance(out_dir, str):
            errors.append("out_dir must be a string")
        elif not os.path.isabs(out_dir):
            errors.append("out_dir must be an absolute path")
        elif not _within_allowed_base(out_dir):
            errors.append("out_dir is outside the allowed analysis roots")
        if "title" in request and not isinstance(request["title"], str):
            errors.append("title must be a string")
        return errors

    def run(self, context, request):
        errors = self.validate(request)
        if errors:
            raise ValueError("; ".join(errors))
        out_dir = os.path.realpath(os.path.abspath(request["out_dir"]))
        if not _within_allowed_base(out_dir):
            raise ValueError("out_dir is outside the allowed analysis roots: %s" % request["out_dir"])
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as exc:
            raise OSError("cannot create report directory %s: %s" % (out_dir, exc)) from exc
        if not os.path.isdir(out_dir):
            raise OSError("report output path is not a directory: %s" % out_dir)
        title = (request.get("title") or DEFAULT_TITLE).replace("\r", " ").replace("\n", " ").strip() or DEFAULT_TITLE
        generated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        text = _render_diagnostics_report(request["diagnostics"], title, generated_at)
        raw = text.encode("utf-8")
        filename = "project-diagnostics-%s-%s.md" % (
            time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()),
            uuid.uuid4().hex[:8])
        report_path = os.path.join(out_dir, filename)
        try:
            with open(report_path, "wb") as handle:
                handle.write(raw)
        except OSError as exc:
            raise OSError("cannot write report %s: %s" % (report_path, exc)) from exc
        diag = request["diagnostics"]
        summary = diag.get("summary") if isinstance(diag.get("summary"), dict) else {}
        return {
            "report_path": report_path,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "summary": dict(summary),
            "findings": len(diag.get("findings") or []),
            "generated_at": generated_at,
        }


register(ProjectStructureSummaryOperation())
register(ProjectDiagnosticsOperation())
register(ProjectDiagnosticsReportOperation())