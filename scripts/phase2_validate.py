"""Reproducible Phase 2 validation: non-AI vs model-assisted scenarios.

Runs four scenarios against a real local model adapter (default ``local``):
A. Engineering constrained optimization.
B. Scientific parameter estimation.
C. Software debugging (deliberately defective Python project, static only).
D. Cross-domain calibration -> setpoint design.

Writes research/PHASE2_MODEL_VALIDATION_RESULTS.json.  The script never
fabricates results: if the adapter is unavailable or fails, the recorded
status reflects that.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chaosmind.models import discover_models  # noqa: E402
from chaosmind.unified.runner import run_domain  # noqa: E402
from chaosmind.unified.collaboration import run_calibrated_setpoint_workflow  # noqa: E402


def _timed(fn):
    t0 = time.perf_counter()
    result = fn()
    return result, round(time.perf_counter() - t0, 3)


def _result_summary(result):
    final = result.get("final", {})
    uncertainty = result.get("evidence", {}).get("uncertainty", {})
    summary = {
        "run_id": result.get("run_id"),
        "best": final.get("best"),
        "abstain": final.get("abstain"),
        "reason": final.get("reason"),
        "reference_agreement": uncertainty.get("reference_agreement"),
        "n_evaluated": uncertainty.get("n_evaluated"),
        "n_feasible": uncertainty.get("n_feasible"),
        "contradictions": result.get("evidence", {}).get("contradictions", []),
        "evidence_sufficient": uncertainty.get("evidence_sufficient"),
    }
    extensions = result.get("extensions", {})
    static = extensions.get("static_diagnosis")
    if static:
        summary["static_diagnosis"] = {
            "best_source": static.get("final_diagnosis", {}).get("best_source"),
            "best_score": static.get("final_diagnosis", {}).get("best_score"),
            "confidence": static.get("uncertainty", {}).get("confidence"),
            "abstain": static.get("final_diagnosis", {}).get("abstain"),
            "supported_languages": static.get("supported_languages"),
            "executed_target_code": static.get("executed_target_code"),
        }
    adaptive = extensions.get("adaptive")
    if adaptive:
        summary["adaptive"] = {
            "status": adaptive.get("status"),
            "steps": adaptive.get("steps"),
            "stopped_reason": adaptive.get("stopped_reason"),
        }
    return summary


def _assistance_summary(result):
    extensions = result.get("extensions") or {}
    info = extensions.get("model") or {}
    assistance = extensions.get("ai_assistance") or {}
    stages = assistance.get("stages", {})
    return {
        "model_info": {
            "status": info.get("status"),
            "provider": info.get("provider"),
            "model": info.get("model"),
            "attempted": info.get("attempted"),
            "executed": info.get("executed"),
            "real_inference": info.get("real_inference"),
            "mock": info.get("mock"),
            "stage_summary": info.get("stage_summary"),
            "usage": info.get("usage"),
        },
        "calls": assistance.get("calls"),
        "usage_totals": assistance.get("usage_totals"),
        "stage_summary": assistance.get("stage_summary"),
        "stages": {
            name: {
                "status": stage.get("status"),
                "executed": stage.get("executed"),
                "model": stage.get("model"),
                "finish_reason": stage.get("finish_reason"),
                "validation": stage.get("validation"),
                "consistent_with_evidence": stage.get("consistent_with_evidence"),
                "error_category": stage.get("error_category"),
                "output": stage.get("output"),
            }
            for name, stage in stages.items()
        },
        "proposal_outcomes": assistance.get("proposal_outcomes"),
        "accepted_model_candidates": assistance.get("accepted_model_candidates"),
        "final_report_status": assistance.get("final_report_status"),
        "final_report": assistance.get("final_report"),
    }


def _compare(baseline, assisted):
    b_best = (baseline.get("final") or {}).get("best") or {}
    a_best = (assisted.get("final") or {}).get("best") or {}
    return {
        "baseline_best": b_best,
        "assisted_best": a_best,
        "baseline_objective": b_best.get("objective"),
        "assisted_objective": a_best.get("objective"),
        "best_changed": b_best.get("candidate_id") != a_best.get("candidate_id"),
        "baseline_abstain": (baseline.get("final") or {}).get("abstain"),
        "assisted_abstain": (assisted.get("final") or {}).get("abstain"),
        "baseline_reference_agreement": baseline.get("evidence", {}).get(
            "uncertainty", {}).get("reference_agreement"),
        "assisted_reference_agreement": assisted.get("evidence", {}).get(
            "uncertainty", {}).get("reference_agreement"),
        "accepted_model_candidates": len(
            (assisted.get("extensions") or {}).get("ai_assistance", {}).get(
                "accepted_model_candidates", [])),
        "model_claims_are_authoritative": (
            assisted.get("extensions") or {}).get("ai_assistance", {}).get(
                "model_claims_are_authoritative"),
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="local")
    parser.add_argument("--out", default=str(ROOT / "research" /
                                             "PHASE2_MODEL_VALIDATION_RESULTS.json"))
    args = parser.parse_args(argv)

    os.environ.setdefault(
        "CHAOSMIND_GENERIC_TARGET", str(ROOT / "demos" / "phase2_debug_demo"))

    discovery = discover_models(timeout=2.0)
    report = {
        "phase": "Phase 2 real model integration and intelligence validation",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "model_adapter": args.model,
        "local_model_url_configured": bool(os.environ.get("CHAOSMIND_LOCAL_MODEL_URL")),
        "local_model_name_configured": bool(os.environ.get("CHAOSMIND_LOCAL_MODEL_NAME")),
        "model_discovery": discovery,
        "scenarios": {},
    }

    # A. Engineering
    b_eng, t_b = _timed(lambda: run_domain("engineering", seed=1, n_candidates=40))
    a_eng, t_a = _timed(lambda: run_domain("engineering", seed=1, n_candidates=40,
                                           model=args.model))
    report["scenarios"]["A_engineering_optimization"] = {
        "baseline": _result_summary(b_eng),
        "baseline_elapsed_seconds": t_b,
        "model_assisted": _result_summary(a_eng),
        "model_assisted_elapsed_seconds": t_a,
        "model_assistance": _assistance_summary(a_eng),
        "comparison": _compare(b_eng, a_eng),
    }

    # B. Scientific parameter estimation
    b_sci, t_b = _timed(lambda: run_domain("scientific", seed=1, n_candidates=40))
    a_sci, t_a = _timed(lambda: run_domain("scientific", seed=1, n_candidates=40,
                                           model=args.model))
    report["scenarios"]["B_scientific_parameter_estimation"] = {
        "baseline": _result_summary(b_sci),
        "baseline_elapsed_seconds": t_b,
        "model_assisted": _result_summary(a_sci),
        "model_assisted_elapsed_seconds": t_a,
        "model_assistance": _assistance_summary(a_sci),
        "comparison": _compare(b_sci, a_sci),
    }

    # C. Software debugging (deliberate Python defect, static only)
    b_dbg, t_b = _timed(lambda: run_domain("software_debugging_generic", seed=1))
    a_dbg, t_a = _timed(lambda: run_domain("software_debugging_generic", seed=1,
                                           model=args.model))
    report["scenarios"]["C_software_debugging_static"] = {
        "target": str(Path(os.environ["CHAOSMIND_GENERIC_TARGET"])),
        "baseline": _result_summary(b_dbg),
        "baseline_elapsed_seconds": t_b,
        "model_assisted": _result_summary(a_dbg),
        "model_assisted_elapsed_seconds": t_a,
        "model_assistance": _assistance_summary(a_dbg),
        "comparison": _compare(b_dbg, a_dbg),
    }

    # D. Cross-domain calibration -> setpoint design
    def _cross_summary(result):
        return {
            "status": result.get("status"),
            "calibration": result.get("calibration"),
            "engineering_final": (result.get("engineering") or {}).get("final"),
            "contradictions": (result.get("engineering") or {}).get("evidence", {}).get(
                "contradictions"),
            "uncertainty": (result.get("engineering") or {}).get("evidence", {}).get(
                "uncertainty"),
            "scientific_run_id": result.get("scientific_run_id"),
            "limitations": result.get("limitations") if result.get("status") != "completed" else None,
        }

    b_cd, t_b = _timed(lambda: run_calibrated_setpoint_workflow(
        seed=1, target_response=10.0))
    a_cd, t_a = _timed(lambda: run_calibrated_setpoint_workflow(
        seed=1, target_response=10.0, model=args.model))
    b_best = (b_cd.get("engineering") or {}).get("final", {}).get("best") or {}
    a_best = (a_cd.get("engineering") or {}).get("final", {}).get("best") or {}
    report["scenarios"]["D_cross_domain_calibrated_setpoint"] = {
        "baseline": _cross_summary(b_cd),
        "baseline_elapsed_seconds": t_b,
        "model_assisted": _cross_summary(a_cd),
        "model_assisted_elapsed_seconds": t_a,
        "model_assistance": _assistance_summary(a_cd),
        "comparison": {
            "baseline_best": b_best,
            "assisted_best": a_best,
            "baseline_objective": b_best.get("objective"),
            "assisted_objective": a_best.get("objective"),
            "best_changed": b_best.get("candidate_id") != a_best.get("candidate_id"),
            "accepted_model_candidates": len(
                (a_cd.get("extensions") or {}).get("ai_assistance", {}).get(
                    "accepted_model_candidates", [])),
            "model_claims_are_authoritative": (
                a_cd.get("extensions") or {}).get("ai_assistance", {}).get(
                    "model_claims_are_authoritative"),
        },
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print("Wrote", out_path)
    for name, data in report["scenarios"].items():
        info = data["model_assistance"]["model_info"]
        print("%s: model=%s real=%s accepted=%s baseline_best=%s assisted_best=%s" % (
            name,
            info.get("status"),
            info.get("real_inference"),
            data["comparison"]["accepted_model_candidates"],
            data["comparison"].get("baseline_objective"),
            data["comparison"].get("assisted_objective"),
        ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
