"""Final explanation.

Presents the best supported result, why it was selected, alternatives and
trade-offs, and abstains when evidence is insufficient.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .evidence import uncertainty_report


def final_explanation(ranked: List[Dict[str, Any]],
                      records: List[Any],
                      reference: Dict[str, Any] | None = None,
                      contradictions: Optional[List[str]] = None,
                      tolerance: Any = None,
                      direction: str = "minimize") -> Dict[str, Any]:
    contradiction_list = list(contradictions or [])
    unc = uncertainty_report(records, reference=reference, tolerance=tolerance,
                             contradictions=contradiction_list,
                             direction=direction) if records else {
        "n_evaluated": 0,
        "n_feasible": 0,
        "n_constraint_satisfied": 0,
        "objective_spread": 0.0,
        "reference_agreement": "unknown",
        "evidence_sufficient": False,
        "insufficient_evidence": True,
        "contradictions": contradiction_list,
    }
    nfeas = int(unc.get("n_feasible", 0) or 0)
    abstain = bool(unc.get("insufficient_evidence", False)) or nfeas == 0 or bool(contradiction_list) or len(ranked) == 0
    best = None
    if not abstain and ranked:
        best = ranked[0]
    alternatives = ranked[1:4] if ranked else []
    tradeoffs = []
    if best is not None:
        tradeoffs.append(
            f"Best candidate {best['candidate_id']} has objective "
            f"{best['objective']} at cost {best['cost']}.")
    if reference is not None:
        tradeoffs.append(
            f"Reference optimum objective: {reference.get('objective')}.")
    agreement = unc.get("reference_agreement", "unknown")
    if agreement != "unknown":
        tradeoffs.append(f"Reference agreement: {agreement}.")
    else:
        tradeoffs.append("Reference agreement: unknown.")
    if abstain:
        if nfeas == 0:
            reason = "Insufficient feasible evidence to support a result."
        elif contradiction_list:
            reason = "Contradictions prevent a supported result."
        else:
            reason = "Insufficient evidence to support a result."
    else:
        reason = "Selected the feasible candidate with the best objective."
    return {
        "best": best,
        "alternatives": alternatives,
        "tradeoffs": tradeoffs,
        "abstain": abstain,
        "reason": reason,
        "uncertainty": unc,
    }