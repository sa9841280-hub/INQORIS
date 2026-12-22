"""Problem analysis.

Domain-independent checks over a ``ProblemSpec``. These never solve the
problem; they only report what is known, missing or uncertain.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .problem import ProblemSpec, KnowledgeItem


def validate_problem(problem: ProblemSpec) -> Dict[str, Any]:
    issues = problem.validate()
    return {
        "valid": len(issues) == 0,
        "issues": issues,
    }


def missing_information(problem: ProblemSpec) -> List[str]:
    missing = list(problem.missing_information)
    # Structural gaps
    if not problem.constraints:
        missing.append("no constraints declared")
    if not problem.knowledge:
        missing.append("no knowledge or evidence declared")
    if not problem.assumptions:
        missing.append("no assumptions declared (state them explicitly)")
    for v in problem.variables:
        if not v.description:
            missing.append(f"variable {v.name} has no description")
    return missing


def assumptions_vs_facts(problem: ProblemSpec) -> Dict[str, List[str]]:
    facts = [k.statement for k in problem.knowledge if k.kind == "fact"]
    assumptions = [k.statement for k in problem.knowledge if k.kind == "assumption"]
    assumptions = assumptions + list(problem.assumptions)
    evidence = [k.statement for k in problem.knowledge if k.kind == "evidence"]
    return {
        "facts": facts,
        "assumptions": assumptions,
        "evidence": evidence,
    }


def uncertainty_level(problem: ProblemSpec) -> str:
    issues = problem.validate()
    missing = missing_information(problem)
    if issues:
        return "high"
    if len(missing) >= 3:
        return "medium"
    return "low"


def analyze_problem(problem: ProblemSpec) -> Dict[str, Any]:
    return {
        "validation": validate_problem(problem),
        "missing_information": missing_information(problem),
        "knowledge": assumptions_vs_facts(problem),
        "uncertainty": uncertainty_level(problem),
    }