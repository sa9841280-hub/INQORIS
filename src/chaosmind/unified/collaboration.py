"""Explicit cross-domain collaboration.

The scientific domain calibrates a linear response model.  The engineering
design step then uses the calibrated parameters as input to choose a setpoint.
Both steps share the same problem, evidence and provenance structures.
"""

from __future__ import annotations

from typing import Any, Dict

from chaosmind.core.analysis import analyze_problem
from chaosmind.core.evidence import (
    compare_candidates,
    detect_contradictions,
)
from chaosmind.core.explanation import final_explanation
from chaosmind.core.execution import run_evaluation
from chaosmind.core.hypotheses import generate_candidates
from chaosmind.core.problem import Constraint, Objective, ProblemSpec, Variable
from chaosmind.reproducibility.seeding import config_fingerprint
from chaosmind.unified.runner import run_domain


def _calibrated_problem(a: float, b: float, target_response: float) -> ProblemSpec:
    return ProblemSpec(
        name="calibrated-setpoint-design",
        description=(
            "Choose setpoint x in [0, 9] to minimize |a*x + b - target|, "
            "using calibrated parameters a=%s, b=%s from the scientific domain."
            % (a, b)
        ),
        variables=[Variable("x", 0.0, 9.0, "setpoint", "continuous")],
        objectives=[Objective("response_error", "minimize",
                              "absolute response error")],
        constraints=[Constraint("bounds_x", "0 <= x <= 9", "inequality")],
        assumptions=["Linear response model y = a*x + b is valid in [0, 9]."],
        missing_information=[],
    )


def run_calibrated_setpoint_workflow(seed: int = 0,
                                     target_response: float = 10.0,
                                     tolerance: Any = 0.0,
                                     model: Any = None) -> Dict[str, Any]:
    """Run a real two-domain workflow and return a provenance-preserving record."""
    scientific = run_domain("scientific", seed=seed, n_candidates=60,
                            tolerance=tolerance)
    best = scientific.get("final", {}).get("best")
    reference = scientific.get("final", {}).get("reference") or {}
    reference_values = reference.get("values") or {}
    calibration = None
    if reference_values.get("a") is not None and reference_values.get("b") is not None:
        # The scientific domain computes the OLS reference estimate. Use that
        # calibration output, not a random candidate, as the workflow input.
        calibration = {
            "a": float(reference_values["a"]),
            "b": float(reference_values["b"]),
            "source": "scientific domain reference estimate (OLS)",
        }
    elif not scientific.get("final", {}).get("abstain") and best:
        candidate_id = best.get("candidate_id")
        for record in scientific.get("execution_records", []):
            if record.get("candidate_id") == candidate_id:
                calibration = {
                    "a": record["inputs"].get("a"),
                    "b": record["inputs"].get("b"),
                    "source": "scientific domain best feasible candidate",
                }
                break
    if not calibration or calibration.get("a") is None or calibration.get("b") is None:
        return {
            "workflow": "calibrated-setpoint",
            "status": "abstained",
            "reason": "Scientific calibration did not produce usable parameters.",
            "scientific_run_id": scientific.get("run_id"),
            "final": {"abstain": True, "reason": "Calibration unavailable."},
        }
    a = float(calibration["a"])
    b = float(calibration["b"])
    problem = _calibrated_problem(a, b, target_response)
    validation = problem.validate()
    if validation:
        raise ValueError("invalid calibrated problem: " + "; ".join(validation))

    candidates = generate_candidates(problem, n=60, seed=seed, strategy="random")
    # Add the analytic optimum when it lies inside the bounds.
    if abs(a) > 1e-12:
        x_star = (target_response - b) / a
        if 0.0 <= x_star <= 9.0:
            from chaosmind.core.hypotheses import Candidate
            candidates.append(Candidate(
                candidate_id="analytic-optimum",
                values={"x": x_star},
                rationale="Analytic solution using calibrated parameters.",
                generation_method="analytic",
            ))

    def evaluator(candidate):
        x = float(candidate["x"])
        error = abs(a * x + b - target_response)
        feasible = 0.0 <= x <= 9.0
        return {
            "objective": error,
            "feasible": feasible,
            "constraint_violations": {"bounds_x": max(0.0, -x, x - 9.0)},
            "cost": 1.0,
        }

    # Optional AI model collaborator for the engineering design step.
    model_info = None
    assistant = None
    pre_assistance = None
    if model:
        from chaosmind.models import get_adapter
        from chaosmind.models.assist import ModelAssistant
        model_info = {
            "requested": True, "attempted": False, "executed": False,
            "status": "unavailable",
            "provider": getattr(model, "name", str(model)),
        }
        try:
            adapter = get_adapter(model) if isinstance(model, str) else model
            model_info["provider"] = getattr(adapter, "name", str(model))
            cap = adapter.capabilities()
            model_info["capabilities"] = list(cap.capabilities)
            model_info["available"] = bool(cap.available)
            if not cap.available:
                model_info["reason"] = cap.reason
            elif "chat" not in cap.capabilities:
                model_info.update({
                    "status": "unsupported_capability",
                    "reason": "adapter does not declare chat capability",
                })
            else:
                model_info["attempted"] = True
                assistant = ModelAssistant(adapter)
                pre_assistance = assistant.pre_solution(problem, evaluator, seed=seed)
                for cand in pre_assistance["accepted_candidates"]:
                    candidates.append(cand)
                    model_info.setdefault("accepted_candidates", []).append(
                        cand.candidate_id)
        except Exception as exc:
            model_info.update({
                "attempted": True, "executed": False, "status": "failed",
                "error": str(exc),
                "error_category": getattr(exc, "category", "unavailable"),
            })
            assistant = None

    records = [run_evaluation(evaluator, cand.candidate_id, cand.values, seed=seed)
               for cand in candidates]
    ranked = compare_candidates(records, direction="minimize", tolerance=tolerance)
    contradictions = detect_contradictions(records, tolerance=tolerance)
    reference = {"values": {"x": (target_response - b) / a if abs(a) > 1e-12 else 0.0},
                 "objective": 0.0}
    explanation = final_explanation(
        ranked, records, reference=reference, contradictions=contradictions,
        tolerance=tolerance, direction="minimize")

    ai_assistance = None
    if assistant is not None and pre_assistance is not None:
        try:
            post_assistance = assistant.post_solution(
                problem, ranked, explanation, explanation["uncertainty"], records)
            ai_assistance = assistant.assemble(pre_assistance, post_assistance)
            stages = ai_assistance["stages"]
            executed_any = any(stage.get("executed") for stage in stages.values())
            model_info.update({
                "requested": True, "attempted": True,
                "executed": bool(executed_any),
                "status": "completed" if executed_any else "failed",
                "provider": assistant.adapter.name,
                "model": ai_assistance.get("model") or model_info.get("model"),
                "stage_summary": ai_assistance.get("stage_summary"),
                "usage": ai_assistance.get("usage_totals"),
                "finish_reason": next((r.get("finish_reason") for r in stages.values()
                                       if r.get("finish_reason")), None),
                "text": assistant.first_text,
                "mock": ai_assistance.get("mock"),
                "real_inference": ai_assistance.get("real_inference"),
            })
        except Exception as exc:
            model_info.update({
                "status": "failed", "error": str(exc),
                "error_category": getattr(exc, "category", "unavailable"),
            })

    result = {
        "workflow": "calibrated-setpoint",
        "status": "completed",
        "scientific_run_id": scientific["run_id"],
        "calibration": {"a": a, "b": b,
                        "source": calibration.get("source", "scientific domain estimate")},
        "engineering": {
            "problem_fingerprint": config_fingerprint({"name": problem.name,
                                                       "a": a, "b": b}),
            "analysis": analyze_problem(problem),
            "evidence": {
                "ranking": ranked,
                "contradictions": contradictions,
                "uncertainty": explanation["uncertainty"],
            },
            "final": {
                "best": explanation["best"],
                "alternatives": explanation["alternatives"],
                "abstain": explanation["abstain"],
                "reason": explanation["reason"],
            },
        },
        "provenance": {
            "scientific_run_id": scientific["run_id"],
            "shared_evidence_schema": True,
            "model": "linear-response-calibration",
        },
        "limitations": [
            "Linear model is a controlled demonstration, not a real-world validation.",
            "The setpoint design uses the point estimate a,b without confidence bounds.",
        ],
    }
    if model_info is not None:
        result["extensions"] = {"model": model_info}
    if ai_assistance is not None:
        result.setdefault("extensions", {})["ai_assistance"] = ai_assistance
    return result
