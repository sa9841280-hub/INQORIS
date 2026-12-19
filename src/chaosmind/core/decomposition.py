"""Decomposition of a ProblemSpec into Subproblem slices."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .problem import ProblemSpec


@dataclass
class Subproblem:
    id: str
    title: str
    description: str
    problem: ProblemSpec
    depends_on: List[str] = field(default_factory=list)


@dataclass
class DecompositionPlan:
    parent_name: str
    subproblems: List[Subproblem]
    method: str

    def validate(self) -> List[str]:
        errors: List[str] = []
        ids = [s.id for s in self.subproblems]
        if not ids:
            return ["plan has no subproblems"]
        if any(not sid for sid in ids):
            errors.append("subproblem ids must not be empty")
        if len(set(ids)) != len(ids):
            errors.append("subproblem ids must be unique")
        id_set = set(ids)
        for s in self.subproblems:
            for dep in s.depends_on:
                if dep not in id_set:
                    errors.append(
                        "subproblem %s depends on unknown id %s" % (s.id, dep))
        # Cycle detection via DFS with a recursion stack.
        graph = {s.id: list(s.depends_on) for s in self.subproblems}
        state: Dict[str, int] = {}
        stack: List[str] = []

        def visit(node: str) -> None:
            state[node] = 1
            stack.append(node)
            for nxt in graph.get(node, []):
                if state.get(nxt) == 1:
                    idx = stack.index(nxt)
                    errors.append(
                        "dependency cycle detected: " + " -> ".join(stack[idx:] + [nxt]))
                elif state.get(nxt) is None:
                    visit(nxt)
            stack.pop()
            state[node] = 2

        for node in graph:
            if state.get(node) is None:
                visit(node)
        return errors

    def order(self) -> List[Subproblem]:
        errors = self.validate()
        if errors:
            raise ValueError("; ".join(errors))
        ordered: List[Subproblem] = []
        placed: set = set()
        pending = list(self.subproblems)
        while pending:
            for index, sub in enumerate(pending):
                if all(dep in placed for dep in sub.depends_on):
                    ordered.append(sub)
                    placed.add(sub.id)
                    del pending[index]
                    break
            else:
                raise ValueError("dependency cycle detected")
        return ordered


def _slice_problem(problem: ProblemSpec,
                   variable_names: Optional[List[str]] = None,
                   objective_indexes: Optional[List[int]] = None) -> ProblemSpec:
    variables = list(problem.variables)
    if variable_names is not None:
        wanted = set(variable_names)
        variables = [v for v in variables if v.name in wanted]
    objectives = list(problem.objectives)
    if objective_indexes is not None:
        objectives = [problem.objectives[i] for i in objective_indexes]
    return ProblemSpec(
        name=problem.name,
        description=problem.description,
        variables=variables,
        objectives=objectives,
        constraints=list(problem.constraints),
        knowledge=list(problem.knowledge),
        assumptions=list(problem.assumptions),
        missing_information=list(problem.missing_information),
    )


def decompose(problem: ProblemSpec,
              parts: Optional[List[Dict[str, Any]]] = None) -> DecompositionPlan:
    if parts is not None:
        subproblems: List[Subproblem] = []
        for item in parts:
            sub_id = item["id"]
            title = item.get("title") or sub_id
            description = item.get("description") or ""
            depends_on = list(item.get("depends_on") or [])
            sub_problem = _slice_problem(
                problem,
                variable_names=item.get("variable_names"),
                objective_indexes=item.get("objective_indexes"),
            )
            subproblems.append(Subproblem(
                id=sub_id,
                title=title,
                description=description,
                problem=sub_problem,
                depends_on=depends_on,
            ))
        method = "explicit"
    else:
        if len(problem.objectives) >= 2:
            subproblems = []
            for index, objective in enumerate(problem.objectives, start=1):
                sub_problem = _slice_problem(problem, objective_indexes=[index - 1])
                subproblems.append(Subproblem(
                    id="s%d" % index,
                    title=objective.description or objective.name,
                    description=problem.description,
                    problem=sub_problem,
                    depends_on=[],
                ))
            method = "objective_split"
        else:
            subproblems = [Subproblem(
                id="s1",
                title=problem.name,
                description=problem.description,
                problem=_slice_problem(problem),
                depends_on=[],
            )]
            method = "single"

    plan = DecompositionPlan(
        parent_name=problem.name,
        subproblems=subproblems,
        method=method,
    )
    errors = plan.validate()
    if errors:
        raise ValueError("; ".join(errors))
    return plan
