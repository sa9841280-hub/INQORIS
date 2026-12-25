"""Render a stored static code review as a Markdown report.

Operation name: ``code.review.report``.

This operation does not run analysis. It renders only the review result dict
that it receives and writes one Markdown file inside the allowed analysis base.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from typing import Any, Dict, List

from .operations import Operation, register
from .operations_code_review import _within_allowed_base

OPERATION_NAME = "code.review.report"
ALLOWED_KEYS = frozenset({"review", "out_dir", "title"})
DEFAULT_TITLE = "Static code review"


def _render_report(review: Dict[str, Any], title: str, generated_at: str) -> str:
    summary = review.get("summary") if isinstance(review.get("summary"), dict) else {}
    findings = review.get("findings") if isinstance(review.get("findings"), list) else []
    lines: List[str] = [
        "# " + title,
        "",
        "Generated at: " + generated_at,
        "",
        "## Summary",
        "",
    ]
    for key in ("files_analyzed", "findings", "analysis"):
        if key in summary:
            lines.append("- %s: %s" % (key.replace("_", " "), summary[key]))
    by_severity = summary.get("by_severity")
    if isinstance(by_severity, dict):
        parts = ["%s %s" % (name, by_severity[name])
                 for name in ("high", "medium", "low") if name in by_severity]
        if parts:
            lines.append("- by severity: " + ", ".join(parts))
    provenance = review.get("provenance")
    if isinstance(provenance, dict):
        if provenance.get("root"):
            lines.append("- root: " + str(provenance["root"]))
        files = provenance.get("files")
        if isinstance(files, list):
            lines.append("- provenance files: %d" % len(files))

    lines.extend(["", "## Findings", ""])
    if not findings:
        lines.append("No findings.")
    for index, finding in enumerate(findings, 1):
        item = finding if isinstance(finding, dict) else {}
        severity = str(item.get("severity") or "unknown").upper()
        kind = str(item.get("kind") or "unknown")
        lines.append("### %d. [%s] %s" % (index, severity, kind))
        lines.append("")
        location = str(item.get("file") or "unknown")
        if item.get("line") is not None:
            location += ":" + str(item.get("line"))
        lines.append("- File: " + location)
        lines.append("- Message: " + str(item.get("message") or ""))
        if item.get("id"):
            lines.append("- Evidence id: " + str(item["id"]))
        lines.append("")

    skipped = (review.get("limits") or {}).get("skipped") if isinstance(
        review.get("limits"), dict) else None
    if isinstance(skipped, list) and skipped:
        lines.extend(["## Skipped files", ""])
        for item in skipped:
            entry = item if isinstance(item, dict) else {}
            lines.append("- %s: %s" % (entry.get("path"), entry.get("reason")))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


class CodeReviewReportOperation(Operation):
    """Render a stored review result into a Markdown report file."""

    name = OPERATION_NAME

    def validate(self, request: Any) -> List[str]:
        if not isinstance(request, dict):
            return ["request must be an object"]
        errors: List[str] = []
        for key in sorted(request.keys()):
            if key not in ALLOWED_KEYS:
                errors.append("unknown request key: %s" % key)
        review = request.get("review")
        if "review" not in request or review is None:
            errors.append("review is required")
        elif not isinstance(review, dict):
            errors.append("review must be an object")
        else:
            if not isinstance(review.get("summary"), dict):
                errors.append("review.summary must be an object")
            if not isinstance(review.get("findings"), list):
                errors.append("review.findings must be a list")
        out_dir = request.get("out_dir")
        if "out_dir" not in request or out_dir is None or (
                isinstance(out_dir, str) and not out_dir.strip()):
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

    def run(self, context: Dict[str, Any], request: Dict[str, Any]) -> Dict[str, Any]:
        errors = self.validate(request)
        if errors:
            raise ValueError("; ".join(errors))
        out_dir = os.path.realpath(os.path.abspath(request["out_dir"]))
        if not _within_allowed_base(out_dir):
            raise ValueError(
                "out_dir is outside the allowed analysis roots: %s"
                % request["out_dir"])
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as exc:
            raise OSError(
                "cannot create report directory %s: %s" % (out_dir, exc)) from exc
        if not os.path.isdir(out_dir):
            raise OSError("report output path is not a directory: %s" % out_dir)

        title = (request.get("title") or DEFAULT_TITLE).replace("\r", " ").replace(
            "\n", " ").strip() or DEFAULT_TITLE
        generated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        text = _render_report(request["review"], title, generated_at)
        raw = text.encode("utf-8")
        filename = "code-review-%s-%s.md" % (
            time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()),
            uuid.uuid4().hex[:8])
        report_path = os.path.join(out_dir, filename)
        try:
            with open(report_path, "wb") as handle:
                handle.write(raw)
        except OSError as exc:
            raise OSError(
                "cannot write report %s: %s" % (report_path, exc)) from exc
        return {
            "report_path": report_path,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "summary": dict(request["review"]["summary"]),
            "findings": len(request["review"]["findings"]),
            "generated_at": generated_at,
        }


register(CodeReviewReportOperation())
