"""Run the core loop on a ProblemSpec plus an evaluator."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from chaosmind.core.analysis import analyze_problem
from chaosmind.core.execution import run_evaluation
from chaosmind.core.evidence import compare_candidates, detect_contradictions
from chaosmind.core.explanation import final_explanation
from chaosmind.core.experiments import plan_experiments
from chaosmind.core.hypotheses import generate_candidates
from chaosmind.core.decomposition import decompose
from chaosmind.core.problem import ProblemSpec
from chaosmind.reproducibility.seeding import config_fingerprint
from chaosmind.unified.registry import list_domains, get_domain


class WorkflowError(ValueError):
    pass


def solve_problem(problem: ProblemSpec, evaluator: Any,
                  seed: int = 0, n_candidates: Optional[int] = None,
                  budget: Optional[float] = None, tolerance: Any = None,
                  strategy: str = "all") -> dict:
    errors = problem.validate()
    if errors:
        raise WorkflowError("; ".join(errors))
    analysis = analyze_problem(problem)
    if n_candidates is None:
        if problem.variables:
            n_candidates = int(problem.variables[0].upper) + 1
        else:
            n_candidates = 200
    if budget is None:
        budget = n_candidates * 1.0
    # Mirror run_domain: grid candidates for debugging-style (single variable)
    # problems, random otherwise.
    cand_strategy = "grid" if len(problem.variables) <= 1 else "random"
    cands = generate_candidates(problem, n=n_candidates, seed=seed,
                                 strategy=cand_strategy)
    plan = plan_experiments([c.candidate_id for c in cands],
                            cost_per_eval=1.0, budget=budget,
                            strategy=strategy)
    id2cand = {c.candidate_id: c for c in cands}
    records = []
    for cid in plan.candidate_ids:
        c = id2cand[cid]
        rec = run_evaluation(evaluator, cid, c.values, seed=seed)
        records.append(rec)
    direction = "maximize" if (problem.objectives and
                               problem.objectives[0].direction == "maximize") else "minimize"
    ranked = compare_candidates(records, direction=direction, tolerance=tolerance)
    contradictions = detect_contradictions(records, tolerance=tolerance)
    final = final_explanation(ranked, records, reference=None,
                              contradictions=contradictions,
                              tolerance=tolerance, direction=direction)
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
    return {
        "problem_name": problem.name,
        "problem_fingerprint": problem_fingerprint,
        "analysis": analysis,
        "candidates": [{"id": c.candidate_id, "values": c.values,
                        "rationale": c.rationale,
                        "method": c.generation_method} for c in cands],
        "experiment_plan": plan,
        "records": records,
        "ranked": ranked,
        "contradictions": contradictions,
        "final": final,
    }


def run_problem_workflow(problem: ProblemSpec, evaluator: Any,
                         parts: Optional[List[Dict[str, Any]]] = None,
                         seed: int = 0, n_candidates: Optional[int] = None,
                         budget: Optional[float] = None,
                         tolerance: Any = None,
                         strategy: str = "all") -> dict:
    errors = problem.validate()
    if errors:
        raise WorkflowError("; ".join(errors))
    analysis = analyze_problem(problem)
    try:
        plan = decompose(problem, parts)
        ordered = plan.order()
    except ValueError as exc:
        raise WorkflowError(str(exc))

    stages: List[Dict[str, Any]] = []
    stage_by_id: Dict[str, Dict[str, Any]] = {}
    stage_results: Dict[str, dict] = {}
    for index, sub in enumerate(ordered):
        deps_failed = any(stage_by_id.get(dep, {}).get("status") != "solved"
                          for dep in sub.depends_on)
        if deps_failed:
            stage = {
                "id": sub.id,
                "title": sub.title,
                "depends_on": list(sub.depends_on),
                "status": "failed",
                "error": "dependency failed",
                "best_candidate": None,
                "ranked_ids": [],
                "contradictions": [],
                "records_count": 0,
            }
        else:
            try:
                result = solve_problem(
                    sub.problem, evaluator,
                    seed=seed + index, n_candidates=n_candidates,
                    budget=budget, tolerance=tolerance, strategy=strategy)
            except WorkflowError as exc:
                stage = {
                    "id": sub.id,
                    "title": sub.title,
                    "depends_on": list(sub.depends_on),
                    "status": "failed",
                    "error": str(exc),
                    "best_candidate": None,
                    "ranked_ids": [],
                    "contradictions": [],
                    "records_count": 0,
                }
            except Exception as exc:
                stage = {
                    "id": sub.id,
                    "title": sub.title,
                    "depends_on": list(sub.depends_on),
                    "status": "failed",
                    "error": str(exc),
                    "best_candidate": None,
                    "ranked_ids": [],
                    "contradictions": [],
                    "records_count": 0,
                }
            else:
                record_errors = [rec.error for rec in result["records"]
                                 if rec.error is not None]
                if record_errors:
                    stage = {
                        "id": sub.id,
                        "title": sub.title,
                        "depends_on": list(sub.depends_on),
                        "status": "failed",
                        "error": record_errors[0],
                        "best_candidate": None,
                        "ranked_ids": [],
                        "contradictions": [],
                        "records_count": 0,
                    }
                else:
                    best = result["final"]["best"]
                    stage = {
                        "id": sub.id,
                        "title": sub.title,
                        "depends_on": list(sub.depends_on),
                        "status": "solved",
                        "error": None,
                        "best_candidate": best,
                        "ranked_ids": [r["candidate_id"] for r in result["ranked"]],
                        "contradictions": list(result["contradictions"]),
                        "records_count": len(result["records"]),
                    }
                    stage_results[sub.id] = result
        stages.append(stage)
        stage_by_id[sub.id] = stage

    failed = [s for s in stages if s["status"] != "solved"]
    if failed:
        validation_status = "incomplete"
        reasons = ["%s failed" % s["id"] for s in failed]
    else:
        reasons = []
        if any(s["contradictions"] for s in stages):
            validation_status = "needs_review"
            reasons.append("stage contradictions present")
        elif analysis.get("missing_information"):
            validation_status = "needs_review"
            reasons.append(
                "missing information: " + "; ".join(analysis["missing_information"]))
        else:
            validation_status = "validated"

    reusable = {"problem_name": problem.name, "method": plan.method,
                "subproblems": []}
    for s in stages:
        if s["status"] != "solved" or not s["best_candidate"]:
            continue
        best_id = s["best_candidate"]["candidate_id"]
        values = None
        if s["id"] in stage_results:
            for c in stage_results[s["id"]]["candidates"]:
                if c["id"] == best_id:
                    values = c["values"]
        reusable["subproblems"].append(
            {"id": s["id"], "best_candidate_id": best_id, "values": values})

    return {
        "workflow_id": uuid.uuid4().hex,
        "problem_name": problem.name,
        "intake": {"valid": True, "analysis": analysis},
        "decomposition": {
            "method": plan.method,
            "ordered_ids": [s.id for s in ordered],
            "depends_on": {s.id: list(s.depends_on) for s in ordered},
        },
        "stages": stages,
        "validation": {"status": validation_status, "reasons": reasons},
        "reusable_result": reusable,
    }


def compare_experiment_strategies(
        problem: ProblemSpec, evaluator: Any,
        strategies: tuple = ("all", "first_k:1", "random_k:1"),
        seed: int = 0, n_candidates: Optional[int] = None,
        budget: Optional[float] = None, tolerance: Any = None) -> dict:
    results: List[Dict[str, Any]] = []
    for strategy in strategies:
        try:
            result = solve_problem(
                problem, evaluator, seed=seed, n_candidates=n_candidates,
                budget=budget, tolerance=tolerance, strategy=strategy)
        except WorkflowError as exc:
            results.append({
                "strategy": strategy,
                "status": "failed",
                "error": str(exc),
                "records_count": 0,
                "planned_ids": [],
                "best_candidate": None,
                "ranked_ids": [],
                "contradictions_count": 0,
                "abstain": False,
                "reason": str(exc),
            })
            continue
        except Exception as exc:
            results.append({
                "strategy": strategy,
                "status": "failed",
                "error": str(exc),
                "records_count": 0,
                "planned_ids": [],
                "best_candidate": None,
                "ranked_ids": [],
                "contradictions_count": 0,
                "abstain": False,
                "reason": str(exc),
            })
            continue
        best = result["final"]["best"]
        results.append({
            "strategy": strategy,
            "status": "solved",
            "records_count": len(result["records"]),
            "planned_ids": list(result["experiment_plan"].candidate_ids),
            "best_candidate": best,
            "ranked_ids": [r["candidate_id"] for r in result["ranked"]],
            "contradictions_count": len(result["contradictions"]),
            "abstain": result["final"]["abstain"],
            "reason": result["final"]["reason"],
        })
    best_ids = [r["best_candidate"]["candidate_id"] for r in results
                 if r["status"] == "solved" and r["best_candidate"] is not None]
    agreement = len(set(best_ids)) <= 1 if best_ids else False
    best_by_strategy = {}
    for r in results:
        if r["status"] == "solved" and r["best_candidate"] is not None:
            best_by_strategy[r["strategy"]] = r["best_candidate"]["candidate_id"]
        else:
            best_by_strategy[r["strategy"]] = None
    return {
        "problem_name": problem.name,
        "seed": seed,
        "results": results,
        "agreement": agreement,
        "best_by_strategy": best_by_strategy,
    }


def run_domain_workflow(domain_name: str, parts: Optional[List[Dict[str, Any]]] = None,
                        seed: int = 0, n_candidates: Optional[int] = None,
                        budget: Optional[float] = None, tolerance: Any = None,
                        strategy: str = "all") -> dict:
    known = sorted(d["name"] for d in list_domains())
    if domain_name not in known:
        raise WorkflowError(
            "unknown domain %r; known: %s" % (domain_name, known))
    domain = get_domain(domain_name)
    problem = domain.build_problem()
    evaluator = domain.evaluator()
    return run_problem_workflow(
        problem, evaluator, parts=parts, seed=seed, n_candidates=n_candidates,
        budget=budget, tolerance=tolerance, strategy=strategy)
