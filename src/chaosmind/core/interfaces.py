"""Interfaces for domain modules."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Protocol, runtime_checkable

from .problem import ProblemSpec

REQUIRED_EVALUATION_KEYS = (
    "objective",
    "feasible",
    "constraint_violations",
    "cost",
)


@runtime_checkable
class DomainModule(Protocol):
    name: str

    def build_problem(self) -> ProblemSpec:
        ...

    def evaluator(self) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
        ...

    def reference_solution(self) -> Dict[str, Any]:
        ...

    def baselines(self) -> List[str]:
        ...


def _has_callable(obj: Any, name: str) -> bool:
    return callable(getattr(obj, name, None))


def is_domain_module(obj: Any) -> bool:
    return (
        isinstance(getattr(obj, "name", None), str)
        and _has_callable(obj, "build_problem")
        and _has_callable(obj, "evaluator")
        and _has_callable(obj, "reference_solution")
        and _has_callable(obj, "baselines")
    )


def validate_domain(domain: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(getattr(domain, "name", None), str) or not str(getattr(domain, "name", "")).strip():
        errors.append("domain name must be a non-empty string")
    if not _has_callable(domain, "build_problem"):
        errors.append("missing build_problem()")
    if not _has_callable(domain, "evaluator"):
        errors.append("missing evaluator()")
    if not _has_callable(domain, "reference_solution"):
        errors.append("missing reference_solution()")
    if not _has_callable(domain, "baselines"):
        errors.append("missing baselines()")

    if not errors:
        try:
            problem = domain.build_problem()
        except Exception as exc:
            errors.append("build_problem() raised: " + str(exc))
            problem = None
        if problem is not None:
            try:
                issues = problem.validate()
            except Exception as exc:
                errors.append("problem.validate() raised: " + str(exc))
                issues = []
            errors.extend("problem: " + issue for issue in issues)

        try:
            evaluator = domain.evaluator()
        except Exception as exc:
            errors.append("evaluator() raised: " + str(exc))
            evaluator = None
        if callable(evaluator):
            try:
                sample = evaluator({})
            except Exception:
                sample = None
            if isinstance(sample, dict):
                errors.extend(
                    "evaluation result missing " + key
                    for key in REQUIRED_EVALUATION_KEYS
                    if key not in sample
                )

        try:
            reference = domain.reference_solution()
        except Exception as exc:
            errors.append("reference_solution() raised: " + str(exc))
            reference = None
        if isinstance(reference, dict):
            if "values" not in reference:
                errors.append("reference_solution() must contain 'values'")
            if "objective" not in reference:
                errors.append("reference_solution() must contain 'objective'")

        try:
            baselines = domain.baselines()
        except Exception as exc:
            errors.append("baselines() raised: " + str(exc))
            baselines = None
        if baselines is not None and not isinstance(baselines, list):
            errors.append("baselines() must return a list")

    return errors


def validate_evaluation_result(result: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(result, dict):
        return ["evaluation result must be a dict"]
    for key in REQUIRED_EVALUATION_KEYS:
        if key not in result:
            errors.append("missing " + key)
    if "feasible" in result and not isinstance(result["feasible"], bool):
        errors.append("feasible must be a bool")
    if "constraint_violations" in result and not isinstance(result["constraint_violations"], dict):
        errors.append("constraint_violations must be a dict")
    for name in ("objective", "cost"):
        if name in result and result[name] is not None:
            try:
                float(result[name])
            except (TypeError, ValueError):
                errors.append(name + " must be numeric")
    return errors
