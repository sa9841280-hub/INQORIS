"""Domain registry.

Domains register themselves here. The unified CLI discovers domains through
this module, not by importing internal modules directly.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Dict

from chaosmind.domains.engineering.optimization import EngineeringOptimizationDomain
from chaosmind.domains.scientific.parameter_estimation import ScientificParameterEstimationDomain
from chaosmind.domains.software_debugging.adapter import SoftwareDebuggingDomain
from chaosmind.domains.software_debugging.generic import GenericDebuggingDomain


def _default_generic_target() -> str:
    env = os.environ.get("CHAOSMIND_GENERIC_TARGET")
    if env:
        return env
    root = Path(__file__).resolve().parents[3]
    return str(root / "demos" / "debugging_demo" / "target")


REGISTRY: Dict[str, Callable[[], Any]] = {
    "engineering": lambda: EngineeringOptimizationDomain(),
    "scientific": lambda: ScientificParameterEstimationDomain(),
    "software_debugging": lambda: SoftwareDebuggingDomain(),
    "software_debugging_generic": lambda: GenericDebuggingDomain(
        _default_generic_target()),
}

DESCRIPTIONS = {
    "engineering": "Constrained engineering design optimization.",
    "scientific": "Scientific parameter estimation (linear model).",
    "software_debugging": "Software debugging via Evidence Layer V2 (static-only).",
    "software_debugging_generic": (
        "Generic static software debugging over an arbitrary project directory."),
}


def list_domains() -> list[dict]:
    return [{"name": n, "description": DESCRIPTIONS.get(n, "")}
            for n in sorted(REGISTRY)]


def get_domain(name: str):
    if name not in REGISTRY:
        raise ValueError(f"unknown domain {name!r}; known: {sorted(REGISTRY)}")
    return REGISTRY[name]()


def domain_capabilities(name: str) -> dict:
    """Return a factual capability description for one registered domain."""
    domain = get_domain(name)
    problem = None
    try:
        problem = domain.build_problem()
    except Exception:
        problem = None
    result = {
        "name": name,
        "description": DESCRIPTIONS.get(name, ""),
        "analysis_mode": getattr(domain, "analysis_mode", "unspecified"),
        "dynamic_execution": getattr(domain, "dynamic_execution", "unspecified"),
        "supports_adaptive": bool(
            callable(getattr(domain, "adaptive_hypotheses", None))
            and callable(getattr(domain, "adaptive_experiments", None))
            and callable(getattr(domain, "adaptive_executor", None))),
        "has_diagnosis": callable(getattr(domain, "diagnose_static", None))
        or callable(getattr(domain, "diagnose", None)),
        "problem_name": getattr(problem, "name", None),
    }
    return result
