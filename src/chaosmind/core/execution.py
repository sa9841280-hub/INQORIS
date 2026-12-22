"""Execution.

Runs controlled evaluations, records inputs, outputs and costs, and ensures
reproducibility via explicit seeds.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict

from chaosmind.reproducibility.seeding import derive_seed


@dataclass
class EvaluationRecord:
    candidate_id: str
    inputs: Dict[str, Any]
    outputs: Dict[str, Any]
    feasible: bool
    constraint_violations: Dict[str, float]
    cost: float
    seed: int
    elapsed_seconds: float = 0.0
    error: str | None = None


def run_evaluation(evaluator: Callable[[Dict[str, Any]], Dict[str, Any]],
                   candidate_id: str,
                   values: Dict[str, Any],
                   seed: int = 0) -> EvaluationRecord:
    """Run one evaluation. Deterministic given the same seed and values."""
    full_seed = derive_seed("eval", candidate_id, seed)
    t0 = time.perf_counter()
    try:
        result = evaluator(values)
        elapsed = time.perf_counter() - t0
        return EvaluationRecord(
            candidate_id=candidate_id,
            inputs=dict(values),
            outputs={"objective": result.get("objective")},
            feasible=bool(result.get("feasible", True)),
            constraint_violations=dict(result.get("constraint_violations", {})),
            cost=float(result.get("cost", 1.0)),
            seed=full_seed,
            elapsed_seconds=elapsed,
        )
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - t0
        return EvaluationRecord(
            candidate_id=candidate_id,
            inputs=dict(values),
            outputs={},
            feasible=False,
            constraint_violations={},
            cost=0.0,
            seed=full_seed,
            elapsed_seconds=elapsed,
            error=str(exc),
        )