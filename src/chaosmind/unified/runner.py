"""Run a domain through the universal core."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from chaosmind.core.analysis import analyze_problem
from chaosmind.core.hypotheses import generate_candidates
from chaosmind.core.experiments import plan_experiments
from chaosmind.core.execution import run_evaluation
from chaosmind.core.evidence import compare_candidates, detect_contradictions
from chaosmind.core.explanation import final_explanation
from chaosmind.reproducibility.seeding import (
    config_fingerprint,
    derive_seed,
    environment_fingerprint,
)
from chaosmind.unified.registry import get_domain


def run_domain(domain_name: str, seed: int = 0, n_candidates: int | None = None,
               budget: float | None = None, ledger_dir: str | None = None,
               write_ledger: bool = False, adaptive: bool = False,
               diagnosis: bool = False, tolerance: Any = None,
               model: Any = None) -> dict:
    domain = get_domain(domain_name)
    problem = domain.build_problem()
    # validation
    validation = problem.validate()
    if validation:
        raise ValueError("invalid problem: " + "; ".join(validation))

    analysis = analyze_problem(problem)
    evaluator = domain.evaluator()
    reference = domain.reference_solution()

    # formal domain-contract check
    contract_errors = []
    if hasattr(domain, "validate_contract"):
        contract_errors = domain.validate_contract()
    if contract_errors:
        raise ValueError("invalid domain contract: " + "; ".join(contract_errors))

    # candidate count
    debugging_domain = domain_name.startswith("software_debugging")
    if debugging_domain:
        if problem.variables:
            n_candidates = int(problem.variables[0].upper) + 1
        else:
            n_candidates = 1
    elif n_candidates is None:
        n_candidates = 200

    cands = generate_candidates(problem, n=n_candidates, seed=seed,
                               strategy="grid" if debugging_domain else "random")
    if budget is None:
        budget = n_candidates * 1.0
    plan = plan_experiments([c.candidate_id for c in cands],
                            cost_per_eval=1.0, budget=budget, strategy="all")
    id2cand = {c.candidate_id: c for c in cands}

    t0 = time.perf_counter()
    records = []
    for cid in plan.candidate_ids:
        c = id2cand[cid]
        rec = run_evaluation(evaluator, cid, c.values, seed=seed)
        records.append(rec)
    elapsed = time.perf_counter() - t0

    problem_fingerprint = config_fingerprint({
        "name": problem.name,
        "description": problem.description,
        "variables": [{"name": v.name, "lower": v.lower, "upper": v.upper,
                       "type": v.vtype, "description": v.description}
                      for v in problem.variables],
        "objectives": [{"name": o.name, "direction": o.direction,
                        "description": o.description}
                       for o in problem.objectives],
        "constraints": [{"name": c.name, "description": c.description,
                         "kind": c.kind} for c in problem.constraints],
        "knowledge": [{"statement": k.statement, "kind": k.kind,
                       "source": k.source} for k in problem.knowledge],
        "assumptions": list(problem.assumptions),
        "missing_information": list(problem.missing_information),
    })

    direction = "maximize" if (problem.objectives and
                               problem.objectives[0].direction == "maximize") else "minimize"

    # Optional AI model collaborator. Never required for core execution.
    # Pre-solution stages may propose candidate inputs; every proposal is
    # bounds-checked, evaluated by the domain evaluator and constraint-checked
    # before it can join the evidence ranking.
    model_info = None
    assistant = None
    pre_assistance = None
    if model:
        from chaosmind.models import get_adapter
        from chaosmind.models.assist import ModelAssistant
        model_info = {
            "requested": True,
            "attempted": False,
            "executed": False,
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
                for cand, rec in zip(pre_assistance["accepted_candidates"],
                                     pre_assistance["accepted_records"]):
                    cands.append(cand)
                    records.append(rec)
        except Exception as exc:
            model_info.update({
                "attempted": True,
                "executed": False,
                "status": "failed",
                "error": str(exc),
                "error_category": getattr(exc, "category", "unavailable"),
            })
            assistant = None

    ranked = compare_candidates(records, direction=direction, tolerance=tolerance)
    contradictions = detect_contradictions(records, tolerance=tolerance)
    explanation = final_explanation(ranked, records, reference=reference,
                                    contradictions=contradictions,
                                    tolerance=tolerance,
                                    direction=direction)

    ai_assistance = None
    if assistant is not None and pre_assistance is not None:
        try:
            post_assistance = assistant.post_solution(
                problem, ranked, explanation, explanation["uncertainty"], records)
            ai_assistance = assistant.assemble(pre_assistance, post_assistance)
            stages = ai_assistance["stages"]
            executed_any = any(stage.get("executed") for stage in stages.values())
            model_info.update({
                "requested": True,
                "attempted": True,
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
                "status": "failed",
                "error": str(exc),
                "error_category": getattr(exc, "category", "unavailable"),
            })

    # evidence layer v2 summary for debugging
    extra = {}
    if hasattr(domain, "evidence_summary"):
        extra["evidence_v2"] = domain.evidence_summary()
    # Adaptive mode is optional and bounded.  It executes only when requested
    # and supported by the domain; otherwise the run remains unchanged.
    if adaptive:
        if (callable(getattr(domain, "adaptive_hypotheses", None))
                and callable(getattr(domain, "adaptive_experiments", None))
                and callable(getattr(domain, "adaptive_executor", None))):
            try:
                from chaosmind.core.adaptive_loop import AdaptiveLoop
                hypotheses = domain.adaptive_hypotheses()
                experiments = domain.adaptive_experiments()
                executor = domain.adaptive_executor()
                if not hypotheses or not experiments:
                    extra["adaptive"] = {
                        "requested": True,
                        "attempted": False,
                        "executed": False,
                        "status": "unavailable",
                        "reason": "domain provides no adaptive hypotheses or experiments",
                    }
                else:
                    adaptive_budget = float(budget if budget is not None else 1.0)
                    if adaptive_budget <= 0.0:
                        adaptive_budget = 1.0
                    max_steps = min(len(experiments), 20)
                    if max_steps <= 0:
                        max_steps = None
                    loop = AdaptiveLoop(
                        hypotheses,
                        experiments,
                        budget=adaptive_budget,
                        executor=executor,
                        problem=problem,
                        seed=seed,
                        max_steps=max_steps,
                    )
                    adaptive_result = loop.run("adaptive")
                    extra["adaptive"] = {
                        "requested": True,
                        "attempted": True,
                        "executed": True,
                        "status": "completed",
                        "strategy": adaptive_result.strategy,
                        "stopped_reason": adaptive_result.stopped_reason,
                        "abstained": adaptive_result.abstained,
                        "steps": len(adaptive_result.steps),
                        "selected": list(adaptive_result.selected),
                        "failed_experiments": list(adaptive_result.failed_experiments),
                        "total_cost": adaptive_result.total_cost,
                        "posterior": list(adaptive_result.posterior),
                        "evidence_records": [
                            record.to_dict() for record in adaptive_result.evidence_records
                        ],
                    }
            except Exception as exc:  # keep solving available if optional feature fails
                extra["adaptive"] = {
                    "requested": True,
                    "attempted": True,
                    "executed": False,
                    "status": "failed",
                    "error": str(exc),
                }
        else:
            extra["adaptive"] = {
                "requested": True,
                "attempted": False,
                "executed": False,
                "status": "unavailable",
                "reason": "domain does not support the adaptive loop",
            }
    # Diagnosis is request-only in this version: no diagnosis pipeline is
    # connected to solve, so no diagnosis result is invented.
    if diagnosis:
        extra["diagnosis_requested"] = True
        extra["diagnosis"] = {
            "requested": True,
            "attempted": False,
            "executed": False,
            "status": "request-only",
        }
    # A domain-specific static diagnosis report may be available.
    if callable(getattr(domain, "diagnose_static", None)):
        try:
            extra["static_diagnosis"] = domain.diagnose_static()
        except Exception as exc:
            extra["static_diagnosis"] = {
                "requested": True,
                "attempted": True,
                "executed": False,
                "status": "failed",
                "error": str(exc),
            }
    if model_info is not None:
        extra["model"] = model_info
    if ai_assistance is not None:
        extra["ai_assistance"] = ai_assistance

    run_id = (config_fingerprint({"domain": domain_name, "seed": seed,
                                 "n": n_candidates})
              + "-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
              + "-" + uuid.uuid4().hex[:8])

    result = {
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "problem_fingerprint": problem_fingerprint,
        "environment": environment_fingerprint(),
        "domain": domain_name,
        "seed": seed,
        "problem": {
            "name": problem.name,
            "description": problem.description,
            "variables": [{"name": v.name, "lower": v.lower, "upper": v.upper,
                           "type": v.vtype, "description": v.description}
                          for v in problem.variables],
            "objectives": [{"name": o.name, "direction": o.direction,
                            "description": o.description} for o in problem.objectives],
            "constraints": [{"name": c.name, "description": c.description,
                             "kind": c.kind} for c in problem.constraints],
            "assumptions": problem.assumptions,
            "knowledge": [{"statement": k.statement, "kind": k.kind,
                           "source": k.source} for k in problem.knowledge],
        },
        "analysis": analysis,
        "candidates": [{"id": c.candidate_id, "values": c.values,
                        "rationale": c.rationale,
                        "method": c.generation_method} for c in cands],
        "experiments": {
            "n_planned": len(plan.candidate_ids),
            "strategy": plan.strategy,
            "estimated_cost": plan.estimated_cost,
            "cost_budget": plan.cost_budget,
            "notes": plan.notes,
        },
        "execution_records": [
            {"candidate_id": r.candidate_id, "inputs": r.inputs,
             "outputs": r.outputs, "feasible": r.feasible,
             "constraint_violations": r.constraint_violations,
             "cost": r.cost, "seed": r.seed,
             "elapsed_seconds": r.elapsed_seconds, "error": r.error}
            for r in records
        ],
        "evidence": {
            "ranking": ranked,
            "contradictions": contradictions,
            "uncertainty": explanation["uncertainty"],
        },
        "final": {
            "best": explanation["best"],
            "alternatives": explanation["alternatives"],
            "tradeoffs": explanation["tradeoffs"],
            "abstain": explanation["abstain"],
            "reason": explanation["reason"],
            "reference": reference,
        },
        "limitations": [
            "Synthetic problem only; no real-world validation claimed.",
        ],
        "elapsed_seconds": elapsed,
        "extensions": extra,
    }
    if ledger_dir or write_ledger:
        try:
            from chaosmind.reproducibility.ledger import publish_ledger, record_sha256
            digest = record_sha256(result)
            result["record_sha256"] = digest
            ledger_path = publish_ledger(result, ledger_dir or "out")
            result["ledger"] = {"path": ledger_path, "record_sha256": digest}
        except Exception as exc:
            result["ledger_error"] = str(exc)

    return result
