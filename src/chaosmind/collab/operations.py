"""Common operation contract and registry.

An operation has a unique name, a ``validate(request)`` method that returns a
list of human readable error strings (an empty list means valid), and a
``run(context, request)`` method that returns a result dict.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


ALLOWED_REQUEST_KEYS = (
    "parts",
    "seed",
    "n_candidates",
    "budget",
    "tolerance",
    "strategy",
)
INTEGER_FIELDS = ("seed", "n_candidates", "budget", "tolerance")


class Operation:
    """Base contract for an operation."""

    name: str = ""

    def validate(self, request: Any) -> List[str]:
        raise NotImplementedError

    def run(self, context: Dict[str, Any], request: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError


class WorkflowExecutionOperation(Operation):
    """Wrap the existing workflow execution runner as an operation."""

    name = "workflow.execution"

    def validate(self, request: Any) -> List[str]:
        errors: List[str] = []
        if not isinstance(request, dict):
            return ["request must be an object"]
        for key in sorted(request.keys()):
            if key not in ALLOWED_REQUEST_KEYS:
                errors.append("unknown request key: %s" % key)
        if "parts" in request and request["parts"] is not None:
            parts = request["parts"]
            if not isinstance(parts, list):
                errors.append("parts must be a list")
            else:
                for index, part in enumerate(parts):
                    if not isinstance(part, dict):
                        errors.append("parts[%d] must be an object" % index)
                    elif not isinstance(part.get("id"), str) or not part.get("id"):
                        errors.append("parts[%d].id must be a non-empty string" % index)
        for field in INTEGER_FIELDS:
            if field in request and request[field] is not None:
                value = request[field]
                if isinstance(value, bool) or not isinstance(value, int):
                    errors.append("%s must be an integer" % field)
        if "strategy" in request and request["strategy"] is not None:
            if not isinstance(request["strategy"], str):
                errors.append("strategy must be a string")
        return errors

    def run(self, context: Dict[str, Any], request: Dict[str, Any]) -> Dict[str, Any]:
        domain = context.get("domain")
        runner = context.get("runner")
        if runner is not None:
            return runner({"domain": domain, "request": request})
        from chaosmind.core.workflow import run_domain_workflow
        return run_domain_workflow(domain, **request)


_REGISTRY: Dict[str, Operation] = {}


def register(operation: Operation) -> Operation:
    if not (hasattr(operation, "name") and hasattr(operation, "validate")
            and hasattr(operation, "run")):
        raise TypeError("operation must have name, validate and run")
    if not isinstance(operation.name, str) or not operation.name:
        raise ValueError("operation name must be a non-empty string")
    _REGISTRY[operation.name] = operation
    return operation


def get(name: str) -> Operation:
    if name not in _REGISTRY:
        known = ", ".join(names()) or "(none)"
        raise LookupError("unknown operation %r; known operations: %s" % (name, known))
    return _REGISTRY[name]


def names() -> List[str]:
    return sorted(_REGISTRY.keys())


register(WorkflowExecutionOperation())

# Import the static code review operation so its registration runs next to the
# workflow.execution registration.
from . import operations_code_review  # noqa: E402,F401
from . import operations_code_report  # noqa: E402,F401
from . import operations_project_diagnostics  # noqa: E402,F401
from . import operation_workflows  # noqa: E402,F401
