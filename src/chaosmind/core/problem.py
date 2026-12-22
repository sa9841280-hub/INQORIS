"""Problem specification.

A ``ProblemSpec`` describes a problem in a domain-independent way: variables,
objectives, constraints, knowledge and assumptions. No domain logic lives here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple


@dataclass
class Variable:
    name: str
    lower: float
    upper: float
    description: str = ""
    vtype: str = "continuous"  # continuous | integer | categorical

    def contains(self, value: Any) -> bool:
        if self.vtype == "continuous":
            return self.lower <= value <= self.upper
        if self.vtype == "integer":
            return (self.lower <= value <= self.upper
                    and float(value).is_integer())
        return True


@dataclass
class Objective:
    name: str
    direction: str = "minimize"  # minimize | maximize
    description: str = ""

    def __post_init__(self) -> None:
        if self.direction not in ("minimize", "maximize"):
            raise ValueError("direction must be minimize or maximize")


@dataclass
class Constraint:
    name: str
    description: str = ""
    kind: str = "inequality"  # inequality (<=0) | equality (==0)


@dataclass
class KnowledgeItem:
    statement: str
    kind: str = "fact"  # fact | assumption | evidence
    source: str = ""


@dataclass
class ProblemSpec:
    name: str
    description: str
    variables: List[Variable]
    objectives: List[Objective]
    constraints: List[Constraint] = field(default_factory=list)
    knowledge: List[KnowledgeItem] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    missing_information: List[str] = field(default_factory=list)

    def validate(self) -> List[str]:
        issues: List[str] = []
        if not self.name:
            issues.append("problem name is required")
        if not self.description:
            issues.append("problem description is required")
        if not self.variables:
            issues.append("at least one variable is required")
        if not self.objectives:
            issues.append("at least one objective is required")
        names = [v.name for v in self.variables]
        if len(names) != len(set(names)):
            issues.append("variable names must be unique")
        for v in self.variables:
            if v.lower > v.upper:
                issues.append(f"variable {v.name}: lower > upper")
        for o in self.objectives:
            if o.direction not in ("minimize", "maximize"):
                issues.append(f"objective {o.name}: invalid direction")
        cnames = [c.name for c in self.constraints]
        if len(cnames) != len(set(cnames)):
            issues.append("constraint names must be unique")
        return issues

    def variable_names(self) -> List[str]:
        return [v.name for v in self.variables]

    def find_variable(self, name: str) -> Optional[Variable]:
        for v in self.variables:
            if v.name == name:
                return v
        return None