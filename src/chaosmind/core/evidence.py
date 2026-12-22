"""Evidence evaluation.

Compares candidates, verifies constraints, detects contradictions and reports
uncertainty. Does not claim more than the evidence supports.

Tolerance policy:
- ``tolerance`` applies only to constraint violations and to reference objective
  agreement. It never makes a recorded feasibility flag tolerant: that flag is
  compared exactly.
- The same tolerance value is used by ``verify_constraints``,
  ``compare_candidates``, ``detect_contradictions``, ``uncertainty_report``,
  ``_reference_agreement`` and ``final_explanation``.
- ``tolerance=None`` means zero tolerance, preserving prior exact behavior.
- Negative, non-finite, boolean and non-numeric tolerances are rejected.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from .execution import EvaluationRecord


def _finite(value: Any) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)


def _tolerance_value(tolerance: Any) -> float:
    if tolerance is None:
        return 0.0
    if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)):
        raise TypeError("tolerance must be numeric")
    value = float(tolerance)
    if not math.isfinite(value) or value < 0.0:
        raise ValueError("tolerance must be finite and non-negative")
    return value


def verify_constraints(record: EvaluationRecord,
                      tolerance: Any = None) -> bool:
    tol_value = _tolerance_value(tolerance)

    if record.error is not None:
        return False
    if not record.feasible:
        return False
    if not isinstance(record.constraint_violations, dict):
        return False
    for value in record.constraint_violations.values():
        if not _finite(value):
            return False
        if float(value) > tol_value:
            return False
    return True


def compare_candidates(records: List[EvaluationRecord],
                      direction: str = "minimize",
                      tolerance: Any = None) -> List[Dict[str, Any]]:
    """Rank feasible candidates by objective. Infeasible ones go last."""
    feasible = [r for r in records if verify_constraints(r, tolerance=tolerance)]
    infeasible = [r for r in records if not verify_constraints(r, tolerance=tolerance)]
    if direction == "minimize":
        feasible.sort(key=lambda r: r.outputs.get("objective", float("inf")))
    else:
        feasible.sort(key=lambda r: r.outputs.get("objective", float("-inf")),
                      reverse=True)
    ranked: List[Dict[str, Any]] = []
    for r in feasible + infeasible:
        ranked.append({
            "candidate_id": r.candidate_id,
            "objective": r.outputs.get("objective"),
            "feasible": verify_constraints(r, tolerance=tolerance),
            "cost": r.cost,
        })
    return ranked


def detect_contradictions(records: List[EvaluationRecord],
                          tolerance: Any = None) -> List[str]:
    """Flag cases where a candidate is feasible by one check but not another.

    The same tolerance policy is used for every constraint check here so that
    contradiction detection agrees with candidate ranking and the uncertainty
    report. A recorded feasibility flag is compared against the constraint
    check under the supplied tolerance.
    """
    _tolerance_value(tolerance)
    out: List[str] = []
    for r in records:
        if r.feasible != verify_constraints(r, tolerance=tolerance):
            out.append(f"{r.candidate_id}: feasibility flag contradicts constraint check")
    # duplicate candidate ids
    ids = [r.candidate_id for r in records]
    if len(ids) != len(set(ids)):
        out.append("duplicate candidate ids in evidence")
    # non-finite objectives on feasible records
    for r in records:
        if verify_constraints(r, tolerance=tolerance):
            objective = r.outputs.get("objective")
            if objective is not None and not _finite(objective):
                out.append(f"{r.candidate_id}: non-finite objective")
    return out


def _reference_agreement(records: List[EvaluationRecord],
                         reference: Optional[Dict[str, Any]],
                         tolerance: Any = None,
                         direction: str = "minimize") -> str:
    tol_value = _tolerance_value(tolerance)
    if not isinstance(reference, dict):
        return "unknown"
    reference_objective = reference.get("objective")
    if reference_objective is None or not _finite(reference_objective):
        return "unknown"
    ranked_feasible = [r for r in records if verify_constraints(r, tolerance=tolerance)]
    if not ranked_feasible:
        return "unknown"
    if direction == "maximize":
        best = max(ranked_feasible, key=lambda r: r.outputs.get("objective", float("-inf")))
    else:
        best = min(ranked_feasible, key=lambda r: r.outputs.get("objective", float("inf")))
    best_objective = best.outputs.get("objective")
    if best_objective is None or not _finite(best_objective):
        return "unknown"
    if abs(float(best_objective) - float(reference_objective)) <= tol_value:
        return "match"
    return "mismatch"


def uncertainty_report(records: List[EvaluationRecord],
                       reference: Optional[Dict[str, Any]] = None,
                       tolerance: Any = None,
                       contradictions: Optional[List[str]] = None,
                       direction: str = "minimize") -> Dict[str, Any]:
    n = len(records)
    nfeas = sum(1 for r in records if verify_constraints(r, tolerance=tolerance))
    objs = [r.outputs.get("objective") for r in records
            if verify_constraints(r, tolerance=tolerance)
            and r.outputs.get("objective") is not None
            and _finite(r.outputs.get("objective"))]
    spread = (max(objs) - min(objs)) if len(objs) >= 2 else 0.0
    agreement = _reference_agreement(records, reference, tolerance=tolerance,
                                    direction=direction)
    contradiction_list = list(contradictions or [])
    evidence_sufficient = (nfeas >= 1 and not contradiction_list)
    return {
        "n_evaluated": n,
        "n_feasible": nfeas,
        "n_constraint_satisfied": nfeas,
        "objective_spread": spread,
        "reference_agreement": agreement,
        "evidence_sufficient": evidence_sufficient,
        "insufficient_evidence": not evidence_sufficient or nfeas == 0,
        "contradictions": contradiction_list,
    }