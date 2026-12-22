"""Controlled, validated model-assisted problem solving.

Every model output is advisory.  Model statements are marked as AI-generated
and are never treated as verified observations.  Numeric candidate proposals
are normalized, bounds-checked, evaluated by the domain evaluator and
constraint-checked by INQORIS before they may join the evidence ranking.
Evidence claims and final reports are compared against the computed evidence;
inconsistent outputs are rejected and never replace the deterministic result.

The model never declares a solution correct.  All model calls are bounded by
timeout, token limit and a fixed stage count.  A failed or malformed response
marks that stage as failed/rejected; the platform continues with the
non-AI result.
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional, Tuple

from chaosmind.core.evidence import verify_constraints
from chaosmind.core.execution import run_evaluation
from chaosmind.core.hypotheses import Candidate
from .base import (
    ModelAdapter,
    ModelError,
    ModelMessage,
    ModelRequest,
    validate_structured_output,
)
from .mock import MockModelAdapter

MAX_PROPOSED_CANDIDATES = 3
MAX_HYPOTHESES = 10
MAX_EXPERIMENTS = 10
DEFAULT_TIMEOUT = 20.0
DEFAULT_MAX_TOKENS = 300

SYSTEM_PROMPT = (
    "You are an optional advisory assistant for INQORIS, an evidence-centered "
    "problem-solving platform. Reply with one JSON object only. Do not claim that "
    "a result is verified or correct. INQORIS checks every statement against "
    "problem constraints, domain evaluator outputs and computed evidence."
)


def _is_number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _problem_payload(problem: Any) -> Dict[str, Any]:
    return {
        "name": problem.name,
        "description": problem.description,
        "variables": [
            {"name": v.name, "lower": v.lower, "upper": v.upper,
             "type": v.vtype, "description": v.description}
            for v in problem.variables
        ],
        "objectives": [
            {"name": o.name, "direction": o.direction,
             "description": o.description}
            for o in problem.objectives
        ],
        "constraints": [
            {"name": c.name, "description": c.description, "kind": c.kind}
            for c in problem.constraints
        ],
        "assumptions": list(problem.assumptions),
        "missing_information": list(problem.missing_information),
    }


def _short(text: Any, limit: int = 400) -> str:
    value = text if isinstance(text, str) else str(text)
    return value[:limit]


class ModelAssistant:
    """Runs bounded advisory model stages for one problem-solving run."""

    def __init__(self, adapter: ModelAdapter,
                 timeout_seconds: float = DEFAULT_TIMEOUT,
                 max_tokens: int = DEFAULT_MAX_TOKENS):
        self.adapter = adapter
        self.timeout_seconds = float(timeout_seconds)
        self.max_tokens = int(max_tokens)
        self.is_mock = isinstance(adapter, MockModelAdapter)
        self.first_text: Optional[str] = None
        self.total_usage: Dict[str, Any] = {
            "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
        }
        self.calls = 0

    def _ask(self, stage: str, prompt: str, required_keys: List[str],
             max_tokens: Optional[int] = None) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
        record: Dict[str, Any] = {
            "stage": stage,
            "ai_generated": True,
            "authority": "advisory",
            "verified_by_domain": False,
            "provider": self.adapter.name,
            "real_inference": not self.is_mock,
            "mock": self.is_mock,
            "executed": False,
            "status": "not_run",
        }
        request = ModelRequest(
            messages=[
                ModelMessage("system", SYSTEM_PROMPT),
                ModelMessage("user", prompt),
            ],
            max_tokens=max_tokens or self.max_tokens,
            temperature=0.0,
            timeout_seconds=self.timeout_seconds,
            response_format="json",
        )
        self.calls += 1
        try:
            response = self.adapter.complete(request)
        except ModelError as exc:
            record.update({
                "status": "failed",
                "error": str(exc),
                "error_category": getattr(exc, "category", "unavailable"),
            })
            return record, None
        except Exception as exc:  # defensive: a broken adapter must not stop the run
            record.update({
                "status": "failed",
                "error": str(exc),
                "error_category": "unavailable",
            })
            return record, None
        record.update({
            "executed": True,
            "model": response.model,
            "finish_reason": response.finish_reason,
            "usage": dict(response.usage),
        })
        if self.first_text is None:
            self.first_text = response.text
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = response.usage.get(key)
            if _is_number(value):
                self.total_usage[key] = self.total_usage.get(key, 0) + int(value)
        validation = validate_structured_output(response, required_keys)
        if not validation["valid"]:
            record.update({
                "status": "rejected_invalid_response",
                "validation": {"valid": False, "errors": validation["errors"]},
                "raw_text": _short(response.text, 500),
            })
            return record, None
        record["validation"] = {"valid": True, "errors": []}
        return record, validation["data"]

    # ------------------------------------------------------------------
    # Pre-solution stages
    # ------------------------------------------------------------------
    def pre_solution(self, problem: Any, evaluator: Any,
                     seed: int = 0) -> Dict[str, Any]:
        stages: Dict[str, Dict[str, Any]] = {}
        problem_json = json.dumps(_problem_payload(problem), default=str)
        accepted_candidates: List[Candidate] = []
        accepted_records: List[Any] = []
        proposal_outcomes: List[Dict[str, Any]] = []

        # 1. Problem interpretation
        rec, data = self._ask(
            "problem_interpretation",
            "Interpret this problem. Return JSON with keys: "
            '"problem_summary" (string), "key_constraints" (list of strings), '
            '"uncertainties" (list of strings). Problem: ' + problem_json,
            ["problem_summary", "key_constraints", "uncertainties"],
        )
        if data is not None:
            issues = []
            if not isinstance(data.get("problem_summary"), str) or not data["problem_summary"].strip():
                issues.append("problem_summary must be a non-empty string")
            for key in ("key_constraints", "uncertainties"):
                if not isinstance(data.get(key), list):
                    issues.append(key + " must be a list")
            if issues:
                rec.update({"status": "rejected_invalid_fields",
                            "validation": {"valid": False, "errors": issues}})
            else:
                rec.update({
                    "status": "accepted_advisory",
                    "output": {
                        "problem_summary": _short(data["problem_summary"], 800),
                        "key_constraints": [_short(x, 200) for x in data["key_constraints"][:10]],
                        "uncertainties": [_short(x, 200) for x in data["uncertainties"][:10]],
                    },
                    "authoritative": False,
                })
        stages["problem_interpretation"] = rec

        # 2. Hypothesis generation
        rec, data = self._ask(
            "hypothesis_generation",
            "Propose testable hypotheses for this problem. They are suggestions "
            "only and are not evidence. Return JSON: {\"hypotheses\": [string, ...]} "
            "(at most 5 short items). Problem: " + problem_json,
            ["hypotheses"], max_tokens=450,
        )
        if data is not None:
            raw = data.get("hypotheses")
            if not isinstance(raw, list) or not raw:
                rec.update({"status": "rejected_invalid_fields",
                            "validation": {"valid": False,
                                           "errors": ["hypotheses must be a non-empty list"]}})
            else:
                cleaned = []
                for item in raw[:MAX_HYPOTHESES]:
                    if isinstance(item, str) and item.strip():
                        cleaned.append(_short(item, 300))
                    elif isinstance(item, dict) and isinstance(item.get("statement"), str):
                        cleaned.append(_short(item["statement"], 300))
                if not cleaned:
                    rec.update({"status": "rejected_invalid_fields",
                                "validation": {"valid": False,
                                               "errors": ["no valid hypothesis statements"]}})
                else:
                    rec.update({
                        "status": "accepted_advisory",
                        "output": {"hypotheses": cleaned},
                        "note": "Hypotheses are suggestions only; no hypothesis is treated as evidence.",
                    })
        stages["hypothesis_generation"] = rec

        # 3. Experiment suggestions (advisory, never auto-executed)
        rec, data = self._ask(
            "experiment_suggestions",
            "Suggest bounded experiments or checks that could reduce uncertainty. "
            "They are advisory and will not be executed automatically. Return JSON: "
            '{"experiments": [string, ...]} (at most 5 short items). Problem: ' + problem_json,
            ["experiments"], max_tokens=450,
        )
        if data is not None:
            raw = data.get("experiments")
            if not isinstance(raw, list) or not raw:
                rec.update({"status": "rejected_invalid_fields",
                            "validation": {"valid": False,
                                           "errors": ["experiments must be a non-empty list"]}})
            else:
                cleaned = []
                for item in raw[:MAX_EXPERIMENTS]:
                    if isinstance(item, str) and item.strip():
                        cleaned.append(_short(item, 300))
                    elif isinstance(item, dict):
                        text = item.get("description") or item.get("name")
                        if isinstance(text, str) and text.strip():
                            cleaned.append(_short(text, 300))
                if not cleaned:
                    rec.update({"status": "rejected_invalid_fields",
                                "validation": {"valid": False,
                                               "errors": ["no valid experiment suggestions"]}})
                else:
                    rec.update({
                        "status": "accepted_advisory",
                        "executed_experiments": [],
                        "output": {"experiments": cleaned},
                        "note": "Suggestions only; bounded execution policy is unchanged.",
                    })
        stages["experiment_suggestions"] = rec

        # 4. Candidate proposals: validated by bounds, evaluator and constraints
        variable_block = [
            {"name": v.name, "lower": v.lower, "upper": v.upper, "type": v.vtype}
            for v in problem.variables
        ]
        rec, data = self._ask(
            "candidate_proposals",
            "Propose up to 3 candidate input values inside variable bounds. Return JSON: "
            '{"candidates": [{"values": {<variable>: number, ...}, "rationale": string}]}. '
            "Candidates will be independently evaluated and constraint-checked. "
            "Problem: " + problem_json + " Variables: " + json.dumps(variable_block),
            ["candidates"],
        )
        if data is not None:
            raw = data.get("candidates")
            if not isinstance(raw, list):
                rec.update({"status": "rejected_invalid_fields",
                            "validation": {"valid": False,
                                           "errors": ["candidates must be a list"]}})
            else:
                vars_by_name = {v.name: v for v in problem.variables}
                accepted_count = 0
                for index, item in enumerate(raw):
                    outcome: Dict[str, Any] = {
                        "proposal_index": index,
                        "ai_generated": True,
                        "accepted": False,
                    }
                    if not isinstance(item, dict) or not isinstance(item.get("values"), dict):
                        outcome["reason"] = "proposal must contain a values object"
                        proposal_outcomes.append(outcome)
                        continue
                    values = item["values"]
                    rationale = _short(item.get("rationale", ""), 300)
                    outcome["rationale"] = rationale
                    if set(values.keys()) != set(vars_by_name.keys()):
                        outcome["reason"] = "values must define exactly the problem variables"
                        proposal_outcomes.append(outcome)
                        continue
                    normalized: Dict[str, Any] = {}
                    bad_reason = None
                    for name, variable in vars_by_name.items():
                        raw_value = values.get(name)
                        if not _is_number(raw_value):
                            bad_reason = "value for %s is not a finite number" % name
                            break
                        number = float(raw_value)
                        if variable.vtype == "integer":
                            number = int(round(number))
                        if not variable.contains(number):
                            bad_reason = "value for %s is outside bounds [%s, %s]" % (
                                name, variable.lower, variable.upper)
                            break
                        normalized[name] = number
                    if bad_reason:
                        outcome["reason"] = bad_reason
                        proposal_outcomes.append(outcome)
                        continue
                    outcome["values"] = normalized
                    if accepted_count >= MAX_PROPOSED_CANDIDATES:
                        outcome["reason"] = "candidate limit reached"
                        proposal_outcomes.append(outcome)
                        continue
                    candidate_id = "model-%s-%d" % (self.adapter.name, index)
                    outcome["candidate_id"] = candidate_id
                    record = run_evaluation(evaluator, candidate_id, normalized, seed=seed)
                    if record.error is not None:
                        outcome["reason"] = "evaluator error: " + _short(record.error, 200)
                        proposal_outcomes.append(outcome)
                        continue
                    objective = record.outputs.get("objective")
                    if not _is_number(objective):
                        outcome["reason"] = "evaluator returned a non-finite objective"
                        proposal_outcomes.append(outcome)
                        continue
                    feasible = verify_constraints(record)
                    outcome["evaluation"] = {
                        "objective": objective,
                        "feasible": bool(record.feasible),
                        "constraint_violations": dict(record.constraint_violations),
                        "constraint_check_passed": bool(feasible),
                        "verified_by_domain": True,
                    }
                    if not feasible:
                        outcome["reason"] = "domain evaluator or constraint check rejected candidate"
                        proposal_outcomes.append(outcome)
                        continue
                    accepted_count += 1
                    outcome["accepted"] = True
                    outcome["reason"] = "accepted after bounds, evaluator and constraint validation"
                    proposal_outcomes.append(outcome)
                    accepted_candidates.append(Candidate(
                        candidate_id=candidate_id,
                        values=normalized,
                        rationale=rationale,
                        generation_method="model:" + self.adapter.name,
                        metadata={"ai_generated": True, "verified_by_domain": True},
                    ))
                    accepted_records.append(record)
                rec["proposal_outcomes"] = proposal_outcomes
                rec["accepted_count"] = accepted_count
                if accepted_count:
                    rec.update({
                        "status": "accepted_advisory",
                        "evaluation_verified_by_domain": True,
                        "output": {"accepted_candidates": [
                            {"candidate_id": c.candidate_id, "values": c.values,
                             "rationale": c.rationale}
                            for c in accepted_candidates
                        ]},
                    })
                else:
                    rec.update({
                        "status": "no_accepted_proposals",
                        "evaluation_verified_by_domain": True,
                        "output": {"accepted_candidates": []},
                    })
        stages["candidate_proposals"] = rec

        return {
            "stages": stages,
            "accepted_candidates": accepted_candidates,
            "accepted_records": accepted_records,
            "proposal_outcomes": proposal_outcomes,
        }

    # ------------------------------------------------------------------
    # Post-solution stages
    # ------------------------------------------------------------------
    def post_solution(self, problem: Any, ranked: List[Dict[str, Any]],
                      explanation: Dict[str, Any],
                      uncertainty: Dict[str, Any],
                      records: Optional[List[Any]] = None) -> Dict[str, Any]:
        stages: Dict[str, Dict[str, Any]] = {}
        abstain = bool(explanation.get("abstain", True))
        actual_best = None if abstain or not ranked else ranked[0].get("candidate_id")
        known_ids = [row.get("candidate_id") for row in ranked]
        top = ranked[:5]
        facts = {
            "problem": problem.name,
            "abstain": abstain,
            "best_candidate_id": actual_best,
            "reason": explanation.get("reason"),
            "n_evaluated": uncertainty.get("n_evaluated"),
            "n_feasible": uncertainty.get("n_feasible"),
            "reference_agreement": uncertainty.get("reference_agreement"),
            "contradictions": uncertainty.get("contradictions", []),
            "evidence_sufficient": uncertainty.get("evidence_sufficient"),
            "ranked_top": top,
        }
        facts_json = json.dumps(facts, default=str, sort_keys=True)

        # 5. Evidence interpretation
        rec, data = self._ask(
            "evidence_interpretation",
            "Interpret this computed evidence. Return JSON with keys: "
            '"summary" (string), "agrees_with_evidence" (boolean), '
            '"best_candidate_id" (string or null). Use only the provided facts. '
            "Facts: " + facts_json,
            ["summary", "agrees_with_evidence", "best_candidate_id"],
        )
        if data is not None:
            issues: List[str] = []
            summary = data.get("summary")
            agrees = data.get("agrees_with_evidence")
            claimed = data.get("best_candidate_id")
            if not isinstance(summary, str) or not summary.strip():
                issues.append("summary must be a non-empty string")
            if not isinstance(agrees, bool):
                issues.append("agrees_with_evidence must be boolean")
            if claimed is not None and not isinstance(claimed, str):
                issues.append("best_candidate_id must be string or null")
            if issues:
                rec.update({"status": "rejected_invalid_fields",
                            "validation": {"valid": False, "errors": issues}})
            else:
                rec["actual_best_candidate_id"] = actual_best
                rec["model_claimed_best_candidate_id"] = claimed
                if claimed is not None and claimed not in known_ids:
                    rec.update({
                        "status": "rejected_inconsistent",
                        "consistent_with_evidence": False,
                        "validation": {"valid": True, "errors": [],
                                       "inconsistency": "claimed candidate is not in ranked evidence"},
                        "output": {"summary": _short(summary, 800),
                                   "agrees_with_evidence": agrees,
                                   "best_candidate_id": claimed},
                    })
                elif not agrees:
                    rec.update({
                        "status": "recorded_dissent",
                        "consistent_with_evidence": False,
                        "note": "Model disagrees with computed evidence; deterministic result is unchanged.",
                        "output": {"summary": _short(summary, 800),
                                   "agrees_with_evidence": agrees,
                                   "best_candidate_id": claimed},
                    })
                elif claimed == actual_best:
                    rec.update({
                        "status": "accepted_advisory",
                        "consistent_with_evidence": True,
                        "output": {"summary": _short(summary, 800),
                                   "agrees_with_evidence": agrees,
                                   "best_candidate_id": claimed},
                    })
                else:
                    rec.update({
                        "status": "rejected_inconsistent",
                        "consistent_with_evidence": False,
                        "validation": {"valid": True, "errors": [],
                                       "inconsistency": "claimed best candidate does not match computed best"},
                        "output": {"summary": _short(summary, 800),
                                   "agrees_with_evidence": agrees,
                                   "best_candidate_id": claimed},
                    })
        stages["evidence_interpretation"] = rec

        # 6. Candidate explanation
        rec, data = self._ask(
            "candidate_explanation",
            "Explain one candidate from the ranked evidence. Return JSON with keys: "
            '"candidate_id" (string), "explanation" (string). Use only ranked '
            "candidate ids. Facts: " + facts_json,
            ["candidate_id", "explanation"],
        )
        if data is not None:
            candidate_id = data.get("candidate_id")
            explanation_text = data.get("explanation")
            if not isinstance(candidate_id, str) or not isinstance(explanation_text, str) \
                    or not explanation_text.strip():
                rec.update({"status": "rejected_invalid_fields",
                            "validation": {"valid": False,
                                           "errors": ["candidate_id and explanation must be strings"]}})
            elif candidate_id not in known_ids:
                rec.update({
                    "status": "rejected_inconsistent",
                    "consistent_with_evidence": False,
                    "validation": {"valid": True, "errors": [],
                                   "inconsistency": "candidate_id is not in ranked evidence"},
                    "output": {"candidate_id": candidate_id,
                               "explanation": _short(explanation_text, 800)},
                })
            else:
                matches_best = (actual_best is not None and candidate_id == actual_best)
                rec.update({
                    "status": "accepted_advisory",
                    "matches_best": matches_best,
                    "output": {"candidate_id": candidate_id,
                               "explanation": _short(explanation_text, 800)},
                })
        stages["candidate_explanation"] = rec

        # 7. Root-cause analysis (advisory, constrained by evidence sufficiency)
        rec, data = self._ask(
            "root_cause_analysis",
            "Perform a root-cause analysis using only the provided facts. Return "
            'JSON with keys: "root_causes" (list of short strings), "confidence" '
            '("low", "medium" or "high"), and optional "evidence_refs" (list of '
            "ranked candidate ids). Do not claim that a cause is verified. "
            "Facts: " + facts_json,
            ["root_causes", "confidence"], max_tokens=350,
        )
        if data is not None:
            raw_causes = data.get("root_causes")
            confidence = data.get("confidence")
            refs = data.get("evidence_refs", [])
            issues: List[str] = []
            cleaned_causes: List[str] = []
            if not isinstance(raw_causes, list) or not raw_causes:
                issues.append("root_causes must be a non-empty list")
            else:
                for item in raw_causes[:5]:
                    if isinstance(item, str) and item.strip():
                        cleaned_causes.append(_short(item, 300))
                    elif isinstance(item, dict):
                        text = item.get("cause") or item.get("statement")
                        if isinstance(text, str) and text.strip():
                            cleaned_causes.append(_short(text, 300))
                if not cleaned_causes:
                    issues.append("no valid root cause statements")
            if confidence not in ("low", "medium", "high"):
                issues.append("confidence must be low, medium or high")
            if not isinstance(refs, list) or any(not isinstance(r, str) for r in refs):
                issues.append("evidence_refs must be a list of strings")
            if issues:
                rec.update({"status": "rejected_invalid_fields",
                            "validation": {"valid": False, "errors": issues}})
            else:
                unknown_refs = [r for r in refs if r not in known_ids]
                if unknown_refs:
                    rec.update({
                        "status": "rejected_inconsistent",
                        "consistent_with_evidence": False,
                        "validation": {"valid": True, "errors": [],
                                       "inconsistency": "evidence_refs contain unknown candidate ids: "
                                       + ", ".join(unknown_refs[:3])},
                    })
                else:
                    overconfident = (confidence == "high" and
                                     (abstain or not uncertainty.get("evidence_sufficient", False)))
                    if overconfident:
                        rec.update({
                            "status": "rejected_inconsistent",
                            "consistent_with_evidence": False,
                            "validation": {"valid": True, "errors": [],
                                           "inconsistency": "high confidence claimed when evidence is insufficient or abstained"},
                            "output": {"root_causes": cleaned_causes,
                                       "confidence": confidence,
                                       "evidence_refs": refs},
                        })
                    else:
                        rec.update({
                            "status": "accepted_advisory",
                            "consistent_with_evidence": True,
                            "output": {"root_causes": cleaned_causes,
                                       "confidence": confidence,
                                       "evidence_refs": refs},
                        })
        stages["root_cause_analysis"] = rec

        # 8. Final report generation (must agree with computed outcome)
        rec, data = self._ask(
            "report_generation",
            "Write a short evidence-backed report. Return JSON with keys: "
            '"summary" (string), "best_candidate_id" (string or null), '
            '"abstain" (boolean). Do not state that the solution is verified or '
            "correct unless the evidence says so. Facts: " + facts_json,
            ["summary", "best_candidate_id", "abstain"],
        )
        final_report: Optional[Dict[str, Any]] = None
        if data is not None:
            summary = data.get("summary")
            claimed = data.get("best_candidate_id")
            report_abstain = data.get("abstain")
            issues: List[str] = []
            if not isinstance(summary, str) or not summary.strip():
                issues.append("summary must be a non-empty string")
            if not isinstance(report_abstain, bool):
                issues.append("abstain must be boolean")
            if claimed is not None and not isinstance(claimed, str):
                issues.append("best_candidate_id must be string or null")
            if issues:
                rec.update({"status": "rejected_invalid_fields",
                            "validation": {"valid": False, "errors": issues}})
            else:
                consistent = (claimed == actual_best
                              and bool(report_abstain) == abstain)
                rec["actual_best_candidate_id"] = actual_best
                rec["model_claimed_best_candidate_id"] = claimed
                rec["consistent_with_evidence"] = bool(consistent)
                if consistent:
                    rec.update({
                        "status": "accepted_advisory",
                        "usable_as_final_report": True,
                        "authoritative": False,
                        "output": {"summary": _short(summary, 1200),
                                   "best_candidate_id": claimed,
                                   "abstain": bool(report_abstain)},
                    })
                    final_report = dict(rec["output"])
                    final_report["ai_generated"] = True
                    final_report["verified_by_domain"] = False
                    final_report["provider"] = self.adapter.name
                else:
                    rec.update({
                        "status": "rejected_inconsistent",
                        "usable_as_final_report": False,
                        "validation": {"valid": True, "errors": [],
                                       "inconsistency": "report best/abstain does not match computed evidence"},
                        "output": {"summary": _short(summary, 1200),
                                   "best_candidate_id": claimed,
                                   "abstain": bool(report_abstain)},
                    })
        stages["report_generation"] = rec

        return {
            "stages": stages,
            "final_report": final_report,
            "final_report_status": stages["report_generation"].get("status"),
        }

    # ------------------------------------------------------------------
    def assemble(self, pre: Dict[str, Any],
                 post: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        stages: Dict[str, Any] = {}
        stages.update(pre.get("stages", {}))
        if post:
            stages.update(post.get("stages", {}))
        counts: Dict[str, int] = {}
        for record in stages.values():
            status = record.get("status", "unknown")
            counts[status] = counts.get(status, 0) + 1
        return {
            "provider": self.adapter.name,
            "model": next((r.get("model") for r in stages.values()
                           if r.get("model")), None),
            "real_inference": not self.is_mock,
            "mock": self.is_mock,
            "ai_generated": True,
            "authority": "advisory",
            "verified_by_domain": False,
            "calls": self.calls,
            "usage_totals": dict(self.total_usage),
            "stage_summary": counts,
            "stages": stages,
            "proposal_outcomes": list(pre.get("proposal_outcomes", [])),
            "accepted_model_candidates": [
                {"candidate_id": c.candidate_id, "values": c.values,
                 "rationale": c.rationale,
                 "generation_method": c.generation_method,
                 "verified_by_domain": True}
                for c in pre.get("accepted_candidates", [])
            ],
            "final_report": (post or {}).get("final_report"),
            "final_report_status": (post or {}).get("final_report_status"),
            "model_claims_are_authoritative": False,
        }
