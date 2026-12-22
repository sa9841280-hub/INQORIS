"""Generic benchmark adapter.

The adapter keeps evaluator-only ground truth separate from the input that the
diagnosis engine may see. It does not execute project code.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from chaosmind.paths import (PathContractError, canonical_repo_path,
                             component_matches, paths_equal, resolve_in_root)
from chaosmind.sandbox.command import validate_command

_HEX_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


@dataclass
class GroundTruth:
    """Evaluator-only information. Never pass this to the diagnosis engine."""

    defect_file: str
    defect_function: str
    defect_lines: List[int] = field(default_factory=list)
    description: str = ""
    verification: str = ""
    # Original spelling from the manifest, kept for provenance only.
    defect_file_original: str = ""


@dataclass
class BenchmarkCase:
    case_id: str
    project: str
    repository_url: str
    license: str
    benchmark_revision: str
    buggy_revision: str
    fixed_revision: str
    buggy_root: str
    fixed_root: str
    test_file: str
    test_command: List[str]
    ground_truth: GroundTruth
    provenance: Dict[str, Any] = field(default_factory=dict)
    # Original spelling from the manifest, kept for provenance only.
    test_file_original: str = ""

    def engine_input(self) -> Dict[str, Any]:
        """Return only the input that the diagnosis engine may see."""
        return {
            "case_id": self.case_id,
            "project": self.project,
            "repository_url": self.repository_url,
            "license": self.license,
            "benchmark_revision": self.benchmark_revision,
            "buggy_revision": self.buggy_revision,
            "fixed_revision": self.fixed_revision,
            "buggy_root": self.buggy_root,
            "fixed_root": self.fixed_root,
            "test_file": self.test_file,
            "test_command": list(self.test_command),
            "provenance": dict(self.provenance),
        }

    def ground_truth_payload(self) -> Dict[str, Any]:
        """Return evaluator-only ground truth as a separate payload."""
        return {
            "case_id": self.case_id,
            "defect_file": self.ground_truth.defect_file,
            "defect_file_original": self.ground_truth.defect_file_original,
            "defect_function": self.ground_truth.defect_function,
            "defect_lines": list(self.ground_truth.defect_lines),
            "description": self.ground_truth.description,
            "verification": self.ground_truth.verification,
        }


def _read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _under(base: str, candidate: str) -> bool:
    try:
        base_real = os.path.realpath(base)
        cand_real = os.path.realpath(candidate)
        return os.path.commonpath([base_real, cand_real]) == base_real
    except ValueError:
        return False


def validate_case(raw: Dict[str, Any], base_dir: Optional[str] = None) -> List[str]:
    """Return validation errors for one case. Empty list means valid."""
    errors: List[str] = []
    required = [
        "case_id", "project", "repository_url", "license",
        "buggy_revision", "fixed_revision", "buggy_root", "fixed_root",
        "test_file", "test_command", "ground_truth",
    ]
    for key in required:
        if key not in raw:
            errors.append(f"missing field: {key}")
    if errors:
        return errors

    if not isinstance(raw["case_id"], str) or not raw["case_id"].strip():
        errors.append("case_id must be a non-empty string")
    if not isinstance(raw["project"], str) or not raw["project"].strip():
        errors.append("project must be a non-empty string")
    if not isinstance(raw["repository_url"], str) or not raw["repository_url"].startswith(("http://", "https://")):
        errors.append("repository_url must be an http(s) URL")
    if not isinstance(raw["license"], str) or not raw["license"].strip():
        errors.append("license must be non-empty")

    for key in ("buggy_revision", "fixed_revision"):
        value = raw.get(key)
        if not isinstance(value, str) or not _HEX_RE.match(value):
            errors.append(f"{key} must be a 7-40 character hex revision")
    if raw.get("buggy_revision") == raw.get("fixed_revision"):
        errors.append("buggy_revision and fixed_revision must differ")

    for key in ("buggy_root", "fixed_root"):
        value = raw.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{key} must be a non-empty path")

    test_file = raw.get("test_file")
    if not isinstance(test_file, str) or not test_file.strip():
        errors.append("test_file must be a non-empty path")

    command = raw.get("test_command")
    if not isinstance(command, list) or not command:
        errors.append("test_command must be a non-empty list")
    else:
        for err in validate_command(command):
            errors.append(f"test_command: {err}")

    gt = raw.get("ground_truth")
    if not isinstance(gt, dict):
        errors.append("ground_truth must be an object")
    else:
        for key in ("defect_file", "defect_function", "verification"):
            if not isinstance(gt.get(key), str) or not gt.get(key, "").strip():
                errors.append(f"ground_truth.{key} must be a non-empty string")
        lines = gt.get("defect_lines", [])
        if not isinstance(lines, list) or not lines:
            errors.append("ground_truth.defect_lines must be a non-empty list")
        else:
            for line in lines:
                if not isinstance(line, int) or line <= 0:
                    errors.append("ground_truth.defect_lines must contain positive integers")
                    break

    if base_dir:
        buggy_root = raw.get("buggy_root")
        fixed_root = raw.get("fixed_root")
        for key, root in (("buggy_root", buggy_root), ("fixed_root", fixed_root)):
            if not isinstance(root, str) or not root.strip():
                continue
            full = os.path.join(base_dir, root)
            if not _under(base_dir, full):
                errors.append(f"{key} escapes base_dir")
            elif not os.path.isdir(full):
                errors.append(f"{key} is not a directory: {root}")
        if isinstance(raw.get("buggy_root"), str) and isinstance(raw.get("fixed_root"), str):
            buggy_full = os.path.join(base_dir, raw["buggy_root"])
            fixed_full = os.path.join(base_dir, raw["fixed_root"])
            if isinstance(test_file, str) and test_file.strip():
                try:
                    canonical_test = canonical_repo_path(test_file, buggy_full)
                except PathContractError as exc:
                    errors.append(f"test_file: {exc}")
                else:
                    if not canonical_test:
                        errors.append("test_file must name a file inside the case root")
                    else:
                        exists = (
                            os.path.isfile(resolve_in_root(canonical_test, buggy_full))
                            or os.path.isfile(resolve_in_root(canonical_test, fixed_full))
                        )
                        if not exists:
                            errors.append(f"test_file not found in buggy or fixed root: {test_file}")
        gt = raw.get("ground_truth")
        if isinstance(gt, dict) and isinstance(gt.get("defect_file"), str):
            defect_file = gt["defect_file"]
            if buggy_root:
                try:
                    canonical_defect = canonical_repo_path(defect_file, buggy_full)
                except PathContractError as exc:
                    errors.append(f"ground_truth.defect_file: {exc}")
                else:
                    if not canonical_defect:
                        errors.append("ground_truth.defect_file must name a file")
                    elif not os.path.isfile(resolve_in_root(canonical_defect, buggy_full)):
                        errors.append(
                            f"ground_truth.defect_file not found in buggy root: {defect_file}")

    return errors


def load_manifest(path: str, base_dir: Optional[str] = None) -> List[BenchmarkCase]:
    """Load and validate a benchmark manifest.

    The manifest is a JSON object with ``benchmark``, ``benchmark_revision``
    and ``cases``. Raises ``ValueError`` with all validation errors.
    """
    data = _read_json(path)
    if not isinstance(data, dict):
        raise ValueError("manifest must be a JSON object")
    errors: List[str] = []
    if not isinstance(data.get("benchmark"), str) or not data["benchmark"].strip():
        errors.append("benchmark must be a non-empty string")
    if not isinstance(data.get("benchmark_revision"), str) or not data["benchmark_revision"].strip():
        errors.append("benchmark_revision must be a non-empty string")
    cases_raw = data.get("cases")
    if not isinstance(cases_raw, list) or not cases_raw:
        errors.append("cases must be a non-empty list")
        cases_raw = []
    if base_dir is None:
        base_dir = os.path.dirname(os.path.abspath(path))

    seen = set()
    cases: List[BenchmarkCase] = []
    for index, raw in enumerate(cases_raw):
        if not isinstance(raw, dict):
            errors.append(f"case {index} must be an object")
            continue
        case_errors = validate_case(raw, base_dir)
        errors.extend(f"case {index} ({raw.get('case_id', '?')}): {e}" for e in case_errors)
        case_id = raw.get("case_id")
        if isinstance(case_id, str):
            if case_id in seen:
                errors.append(f"duplicate case_id: {case_id}")
            seen.add(case_id)
        if not case_errors:
            gt_raw = raw["ground_truth"]
            buggy_root = os.path.join(base_dir, raw["buggy_root"])
            fixed_root = os.path.join(base_dir, raw["fixed_root"])
            cases.append(BenchmarkCase(
                case_id=raw["case_id"],
                project=raw["project"],
                repository_url=raw["repository_url"],
                license=raw["license"],
                benchmark_revision=data["benchmark_revision"],
                buggy_revision=raw["buggy_revision"],
                fixed_revision=raw["fixed_revision"],
                buggy_root=buggy_root,
                fixed_root=fixed_root,
                test_file=canonical_repo_path(raw["test_file"], buggy_root),
                test_command=list(raw["test_command"]),
                ground_truth=GroundTruth(
                    defect_file=canonical_repo_path(gt_raw["defect_file"], buggy_root),
                    defect_file_original=gt_raw["defect_file"],
                    defect_function=gt_raw["defect_function"],
                    defect_lines=list(gt_raw["defect_lines"]),
                    description=gt_raw.get("description", ""),
                    verification=gt_raw["verification"],
                ),
                provenance=dict(raw.get("provenance", {})),
                test_file_original=raw["test_file"],
            ))
    if errors:
        raise ValueError("; ".join(errors))
    return cases


def write_case_outputs(cases: List[BenchmarkCase], out_dir: str) -> Dict[str, str]:
    """Write engine input and evaluator ground truth to separate files."""
    os.makedirs(out_dir, exist_ok=True)
    input_path = os.path.join(out_dir, "engine_input.json")
    truth_path = os.path.join(out_dir, "ground_truth.json")
    with open(input_path, "w", encoding="utf-8") as handle:
        json.dump([c.engine_input() for c in cases], handle, indent=2)
    with open(truth_path, "w", encoding="utf-8") as handle:
        json.dump([c.ground_truth_payload() for c in cases], handle, indent=2)
    return {"engine_input": input_path, "ground_truth": truth_path}


def parse_key_value(path: str) -> Dict[str, str]:
    """Parse a simple ``key="value"`` metadata file."""
    out: Dict[str, str] = {}
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = re.match(r'^\s*([A-Za-z0-9_]+)\s*=\s*"(.*)"\s*$', line)
            if match:
                out[match.group(1)] = match.group(2)
    return out


def evidence_matches_ground_truth(component: str, ground_truth: GroundTruth,
                                  buggy_root: str) -> bool:
    """Evaluator-only match of an engine component id against ground truth.

    The diagnosis engine never calls this function.  Both paths are reduced to
    repository-relative canonical form before comparison.
    """
    try:
        truth_path = canonical_repo_path(ground_truth.defect_file, buggy_root)
    except PathContractError:
        return False
    function = ground_truth.defect_function or None
    if not component_matches(component, truth_path, function):
        if not function:
            try:
                path, _ = component.rsplit("::", 1)
            except ValueError:
                return False
            return paths_equal(path, truth_path)
        return False
    return True


def evidence_line_matches(evidence_lines: List[int],
                          truth_lines: List[int]) -> bool:
    """Evaluator-only line overlap check.  A line hit is not causality."""
    return bool(set(evidence_lines) & set(truth_lines))


def load_bugsinpy_metadata(project_dir: str, bug_id: int) -> Dict[str, Any]:
    """Read BugsInPy metadata without executing anything.

    Returns benchmark facts only. It does not contain defect ground truth.
    """
    project_info = parse_key_value(os.path.join(project_dir, "project.info"))
    bug_dir = os.path.join(project_dir, "bugs", str(bug_id))
    bug_info = parse_key_value(os.path.join(bug_dir, "bug.info"))
    run_test_path = os.path.join(bug_dir, "run_test.sh")
    run_test = ""
    if os.path.isfile(run_test_path):
        with open(run_test_path, "r", encoding="utf-8", errors="replace") as handle:
            run_test = handle.read().strip()
    return {
        "project": os.path.basename(project_dir),
        "github_url": project_info.get("github_url", ""),
        "status": project_info.get("status", ""),
        "bug_id": bug_id,
        "python_version": bug_info.get("python_version", ""),
        "pythonpath": bug_info.get("pythonpath", ""),
        "buggy_commit_id": bug_info.get("buggy_commit_id", ""),
        "fixed_commit_id": bug_info.get("fixed_commit_id", ""),
        "test_file": bug_info.get("test_file", ""),
        "run_test": run_test,
    }
