"""Alias for the static-only BugsInPy adapter."""
from chaosmind.benchmarks.bugs_in_py_adapter import *  # noqa: F401,F403
from chaosmind.benchmarks.bugs_in_py_adapter import (
    prepare_cases, run_diagnosis, score_cases, report,
    ALLOWED_KEYS, validate_engine_input,
)
__all__ = ["prepare_cases", "run_diagnosis", "score_cases", "report",
           "ALLOWED_KEYS", "validate_engine_input"]