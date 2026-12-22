"""Blind static engine for real-project evaluation.

This module receives only a source snapshot and repository-relative source
paths. It has no loader for benchmark manifests or ground truth. It does not
execute or import project code.

Input keys are exact. Any extra key is rejected, so a caller cannot smuggle
ground truth into the engine input.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List

from chaosmind.analysis.source import analyze_project
from chaosmind.domains.software_debugging.diagnosis import build_diagnosis
from chaosmind.parsing.test_results import TestResult
from chaosmind.paths import PathContractError, canonical_repo_path, resolve_in_root

ALLOWED_KEYS = frozenset({"case_id", "project", "snapshot_root", "source_files"})
_TEST_DIRS = {"test", "tests", "testing"}
_TEST_FILES = {"test.py", "tests.py", "conftest.py"}


def _looks_like_test_path(relative: str) -> bool:
    parts = relative.split("/")
    base = parts[-1]
    if base in _TEST_DIRS:
        return True
    if any(part in _TEST_DIRS for part in parts[:-1]):
        return True
    return (base.startswith("test_") or base.endswith("_test.py")
            or base in _TEST_FILES)


def validate_engine_input(payload: Dict[str, Any]) -> None:
    """Reject anything except the exact blind static input."""
    if not isinstance(payload, dict):
        raise ValueError("engine input must be an object")
    extra = sorted(set(payload) - ALLOWED_KEYS)
    if extra:
        raise ValueError("engine input contains forbidden keys: " + ", ".join(extra))
    missing = sorted(ALLOWED_KEYS - set(payload))
    if missing:
        raise ValueError("engine input is missing keys: " + ", ".join(missing))
    for key in ("case_id", "project", "snapshot_root"):
        if not isinstance(payload[key], str) or not payload[key].strip():
            raise ValueError(f"{key} must be a non-empty string")
    files = payload["source_files"]
    if not isinstance(files, list) or not files:
        raise ValueError("source_files must be a non-empty list")
    root = payload["snapshot_root"]
    if not os.path.isdir(root):
        raise ValueError("snapshot_root is not a directory")
    for relative in files:
        if not isinstance(relative, str) or not relative.strip():
            raise ValueError("source_files must contain non-empty strings")
        canonical = canonical_repo_path(relative, root)
        if canonical != relative:
            raise ValueError(f"source path is not canonical: {relative}")
        if _looks_like_test_path(relative):
            raise ValueError(f"test path is not allowed in engine input: {relative}")
        resolve_in_root(relative, root, must_exist=True)


def diagnose_static(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Run the existing static diagnosis on a blind source snapshot."""
    validate_engine_input(payload)
    root = payload["snapshot_root"]
    files = list(payload["source_files"])

    analysis = analyze_project(root, files, [])
    # No tests are run and no test evidence is supplied. The engine must
    # abstain when it cannot localize from the available evidence.
    empty_results = TestResult(framework="none", parse_ok=False)
    diagnosis = build_diagnosis(root, analysis, empty_results,
                                use_test_name_hints=False, blind_mode=True)

    file_ranking: List[Dict[str, Any]] = []
    seen = set()
    for candidate in diagnosis["ranked"]:
        component = candidate["component"]
        path = component.rsplit("::", 1)[0]
        if path in seen:
            continue
        seen.add(path)
        file_ranking.append({"file": path, "score": candidate["score"],
                             "component": component})

    return {
        "case_id": payload["case_id"],
        "status": "abstained" if diagnosis["abstain"] else "ranked",
        "reason": diagnosis["reason"],
        "file_ranking": file_ranking,
        "component_ranking": diagnosis["ranked"],
        "records_count": diagnosis["records_count"],
        "contradictions": diagnosis["contradictions"],
        "modes": diagnosis["modes"],
        "abstain": diagnosis["abstain"],
        "external_code_executed": False,
    }


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: python -m chaosmind.benchmarks.static_engine INPUT OUTPUT",
              file=sys.stderr)
        return 2
    with open(argv[0], "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    try:
        result = diagnose_static(payload)
    except (ValueError, PathContractError) as exc:
        print(f"engine input rejected: {exc}", file=sys.stderr)
        return 2
    with open(argv[1], "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
