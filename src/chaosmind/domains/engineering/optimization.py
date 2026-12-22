"""Constrained engineering design optimization.

Problem
-------
Minimize
    f(x1, x2) = (x1 - 1)^2 + (x2 - 2)^2

subject to
    g1: x1^2 + x2^2 - 5 <= 0
    g2: x1 + x2 - 3 <= 0
    bounds: -2 <= x1 <= 2, -2 <= x2 <= 2

Reference optimum: x* = (1, 2), f* = 0. Both constraints are active at the
optimum (g1 = 0, g2 = 0). This is a small, fully deterministic problem with
a known analytic solution, used to validate the universal core.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List

from chaosmind.core.problem import (Constraint, KnowledgeItem, Objective,
                                    ProblemSpec, Variable)
from chaosmind.core.interfaces import DomainModule
from chaosmind.domains.base import DomainBase


class EngineeringOptimizationDomain(DomainBase):
    name = "engineering-optimization"

    def build_problem(self) -> ProblemSpec:
        return ProblemSpec(
            name="constrained-quadratic-design",
            description=(
                "Minimize (x1-1)^2+(x2-2)^2 subject to x1^2+x2^2<=5, "
                "x1+x2<=3, bounds [-2,2]."
            ),
            variables=[
                Variable("x1", -2.0, 2.0, "design variable 1", "continuous"),
                Variable("x2", -2.0, 2.0, "design variable 2", "continuous"),
            ],
            objectives=[Objective("f", "minimize", "squared distance to target")],
            constraints=[
                Constraint("g1", "x1^2 + x2^2 - 5 <= 0", "inequality"),
                Constraint("g2", "x1 + x2 - 3 <= 0", "inequality"),
            ],
            knowledge=[
                KnowledgeItem("Objective is convex quadratic.", "fact"),
                KnowledgeItem("Both constraints are active at optimum.", "fact"),
                KnowledgeItem("Reference optimum verified analytically.", "evidence"),
            ],
            assumptions=["Variables are continuous and independent."],
            missing_information=[],
        )

    def evaluator(self) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
        def _eval(candidate: Dict[str, Any]) -> Dict[str, Any]:
            x1 = float(candidate["x1"])
            x2 = float(candidate["x2"])
            f = (x1 - 1.0) ** 2 + (x2 - 2.0) ** 2
            g1 = x1 * x1 + x2 * x2 - 5.0
            g2 = x1 + x2 - 3.0
            feasible = (g1 <= 1e-9 and g2 <= 1e-9
                        and -2.0 <= x1 <= 2.0 and -2.0 <= x2 <= 2.0)
            return {
                "objective": f,
                "feasible": feasible,
                "constraint_violations": {"g1": max(0.0, g1), "g2": max(0.0, g2)},
                "cost": 1.0,
            }
        return _eval

    def reference_solution(self) -> Dict[str, Any]:
        return {"values": {"x1": 1.0, "x2": 2.0}, "objective": 0.0}

    def baselines(self) -> List[str]:
        return ["random", "grid"]