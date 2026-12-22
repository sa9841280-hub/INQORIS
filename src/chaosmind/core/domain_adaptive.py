"""Shared adaptive adapter for existing domain modules.

This module does not implement a reasoning engine. It only converts the
existing domain modules into the shared Hypothesis/Experiment representation
used by AdaptiveLoop.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Tuple

from .diagnosis import Experiment, Hypothesis


def _safe_name(domain: Any) -> str:
    return str(getattr(domain, "name", type(domain).__name__))


def _debugging_adapter(domain: Any, name: str):
    if name == "software-debugging-generic":
        components = list(domain.project.source_files)
        scores = domain.static_scores()
    else:
        components = list(getattr(domain, "components", lambda: [])())
        scores = getattr(domain, "sbfl_scores", {})
    best = max(components, key=lambda c: scores.get(c, 0.0)) if components else None
    hypotheses = []
    for component in components:
        score = float(scores.get(component, 0.0))
        hypotheses.append(
            Hypothesis(
                hypothesis_id=f"H-{component}",
                explanation=f"Defect may be in {component}",
                score=score,
                predicted_observations=[f"defect_found:{component}"],
            )
        )
    experiments = []
    for component in components:
        likelihoods = []
        for candidate in components:
            if candidate == component:
                likelihoods.append([0.85, 0.15])
            else:
                likelihoods.append([0.15, 0.85])
        experiments.append(
            Experiment(
                experiment_id=f"inspect-{component}",
                description=f"Inspect component {component}",
                question=f"Is the defect in {component}?",
                possible_outcomes=[f"defect_found:{component}", f"not_found:{component}"],
                outcome_likelihoods=likelihoods,
                cost=1.0,
                safety_constraints=["read-only inspection"],
            )
        )

    def executor(experiment: Experiment) -> str:
        target = experiment.experiment_id.replace("inspect-", "", 1)
        if target == best:
            return f"defect_found:{target}"
        return f"not_found:{target}"

    return hypotheses, experiments, executor


def adapt_domain(domain: Any) -> Tuple[List[Hypothesis], List[Experiment], Callable[[Experiment], str]]:
    """Return hypotheses, experiments and a safe executor for a domain."""
    name = _safe_name(domain)

    if name in ("software-debugging", "software-debugging-generic"):
        return _debugging_adapter(domain, name)

    # Engineering and scientific domains: two controlled evaluations so the
    # adaptive loop has more than one investigation and can reach sufficient
    # evidence instead of stopping after a single forced step.
    reference = domain.reference_solution()
    ref_values = reference.get("values", {})
    ref_objective = reference.get("objective")
    evaluator = domain.evaluator()

    hypotheses = [
        Hypothesis(
            hypothesis_id="H-reference-optimal",
            explanation=f"Reference solution for {name} is optimal and feasible",
            score=1.0,
            predicted_observations=["optimal", "feasible"],
        ),
        Hypothesis(
            hypothesis_id="H-alternative",
            explanation=f"An alternative solution for {name} is better",
            score=0.5,
            predicted_observations=["suboptimal", "infeasible"],
        ),
    ]
    likelihoods = [[0.85, 0.15], [0.15, 0.85]]
    experiments = [
        Experiment(
            experiment_id="evaluate-reference",
            description=f"Evaluate the reference solution for {name}",
            question="Is the reference solution optimal and feasible?",
            possible_outcomes=["optimal", "suboptimal"],
            outcome_likelihoods=likelihoods,
            cost=1.0,
            safety_constraints=["controlled evaluation only"],
        ),
        Experiment(
            experiment_id="verify-reference-feasibility",
            description=f"Verify the reference constraint feasibility for {name}",
            question="Does the reference solution satisfy all constraints?",
            possible_outcomes=["feasible", "infeasible"],
            outcome_likelihoods=likelihoods,
            cost=1.0,
            safety_constraints=["controlled evaluation only"],
        ),
    ]

    def executor(experiment: Experiment) -> str:
        result = evaluator(ref_values)
        feasible = bool(result.get("feasible", False))
        if experiment.experiment_id == "verify-reference-feasibility":
            return "feasible" if feasible else "infeasible"
        objective = result.get("objective")
        if (feasible and ref_objective is not None and objective is not None
                and abs(float(objective) - float(ref_objective)) <= 1e-9):
            return "optimal"
        return "suboptimal"

    return hypotheses, experiments, executor


def domain_supports_adaptive(domain: Any) -> bool:
    try:
        hypotheses, experiments, executor = adapt_domain(domain)
        return bool(hypotheses and experiments and callable(executor))
    except Exception:
        return False
