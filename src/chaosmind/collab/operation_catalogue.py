"""Plain-language catalogue metadata for the registered operations.

Every entry mirrors the request keys the operation's own ``validate`` method
accepts. No field is added here that the validator does not accept, and the
form in the interface is built from this metadata returned by
``GET /api/operations``.
"""

from __future__ import annotations

from typing import Any, Dict, List


def _field(key: str, label: str, kind: str, required: bool = False, help_text: str = "") -> Dict[str, Any]:
    return {"key": key, "label": label, "kind": kind, "required": required, "help": help_text}


_ROOT = _field("root", "Folder to analyse", "path", True, "Absolute path inside the allowed analysis folders.")
_OUT_DIR = _field("out_dir", "Folder for the report", "path", True, "Absolute path where the report file is written.")
_FILES = _field("files", "Files to include", "paths", False, "Optional comma-separated file paths inside the folder.")
_MAX_FINDINGS = _field("max_findings", "Maximum findings", "integer", False, "Optional upper limit for the number of findings.")
_TITLE = _field("title", "Report title", "text", False, "Optional title shown at the top of the report.")

CATALOGUE: List[Dict[str, Any]] = [
    {
        "name": "workflow.execution",
        "label": "Workflow run",
        "group": "Workflows",
        "description": "Run the standard analysis workflow for a project and record the result.",
        "fields": [
            _field("strategy", "Strategy", "text", False, "Optional name of the strategy to use."),
            _field("seed", "Seed", "integer", False, "Optional seed for repeatable runs."),
            _field("n_candidates", "Candidates", "integer", False, "Optional number of candidates to evaluate."),
            _field("budget", "Budget", "number", False, "Optional evaluation budget."),
            _field("tolerance", "Tolerance", "integer", False, "Optional tolerance value."),
        ],
    },
    {
        "name": "workflow.code.review",
        "label": "Code review workflow",
        "group": "Workflows",
        "description": "Review a Python folder and write a Markdown code review report.",
        "fields": [_ROOT, _OUT_DIR, _FILES, _MAX_FINDINGS, _TITLE],
    },
    {
        "name": "workflow.project.diagnostics",
        "label": "Diagnostics workflow",
        "group": "Workflows",
        "description": "Find project problems and write a Markdown diagnostics report.",
        "fields": [_ROOT, _OUT_DIR, _FILES, _MAX_FINDINGS,
                   _field("log_file", "Build log file", "path", False, "Optional absolute path to a build log."), _TITLE],
    },
    {
        "name": "code.review.static",
        "label": "Static code review",
        "group": "Code review",
        "description": "Review a Python source folder for code problems and list the findings.",
        "fields": [_ROOT, _FILES, _MAX_FINDINGS],
    },
    {
        "name": "code.review.report",
        "label": "Code review report",
        "group": "Code review",
        "description": "Turn a finished review result into a Markdown report file.",
        "fields": [
            _field("review", "Review result", "json", True, "The review result object from a finished review."),
            _OUT_DIR, _TITLE,
        ],
    },
    {
        "name": "project.structure.summary",
        "label": "Project structure summary",
        "group": "Project analysis",
        "description": "Summarise the files and folders of a project folder.",
        "fields": [_ROOT, _FILES, _MAX_FINDINGS],
    },
    {
        "name": "project.diagnostics",
        "label": "Project diagnostics",
        "group": "Project analysis",
        "description": "Find problems in a project folder, such as syntax errors, missing files and broken references.",
        "fields": [_ROOT, _FILES, _MAX_FINDINGS,
                   _field("log_file", "Build log file", "path", False, "Optional absolute path to a build log.")],
    },
    {
        "name": "project.diagnostics.report",
        "label": "Diagnostics report",
        "group": "Project analysis",
        "description": "Turn a finished diagnostics result into a Markdown report file.",
        "fields": [
            _field("diagnostics", "Diagnostics result", "json", True, "The diagnostics result object from a finished diagnostics run."),
            _OUT_DIR, _TITLE,
        ],
    },
]


def for_names(names: List[str]) -> List[Dict[str, Any]]:
    """Return catalogue entries for the registered names, in catalogue order."""
    wanted = set(names)
    seen = set()
    out: List[Dict[str, Any]] = []
    for entry in CATALOGUE:
        if entry["name"] in wanted:
            entry_copy = dict(entry)
            entry_copy["fields"] = [dict(f) for f in entry["fields"]]
            out.append(entry_copy)
            seen.add(entry["name"])
    for name in sorted(wanted - seen):
        out.append({
            "name": name,
            "label": name.replace(".", " ").replace("_", " ").capitalize(),
            "group": "Other",
            "description": "Registered operation.",
            "fields": [],
        })
    return out
