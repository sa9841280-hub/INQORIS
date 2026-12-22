"""External benchmark adapters for INQORIS."""

from .adapter import (
    BenchmarkCase,
    GroundTruth,
    evidence_line_matches,
    evidence_matches_ground_truth,
    load_bugsinpy_metadata,
    load_manifest,
    parse_key_value,
    validate_case,
    write_case_outputs,
)
from .bugs_in_py_adapter import (
    prepare_cases,
    run_diagnosis,
    score_cases,
    report,
)

__all__ = [
    "BenchmarkCase",
    "GroundTruth",
    "evidence_line_matches",
    "evidence_matches_ground_truth",
    "load_bugsinpy_metadata",
    "load_manifest",
    "parse_key_value",
    "validate_case",
    "write_case_outputs",
    "prepare_cases",
    "run_diagnosis",
    "score_cases",
    "report",
]
