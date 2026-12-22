"""Static-only software-debugging domain adapter.

This adapter inspects target source text with ``ast``.  It never imports target
modules, never changes module search paths, and never executes target
functions.  Target execution is explicitly unavailable in this version.
"""

from __future__ import annotations

import ast
import os
from typing import Dict, List

from chaosmind.core.problem import (Constraint, KnowledgeItem, Objective,
                                    ProblemSpec, Variable)
from chaosmind.core.interfaces import DomainModule
from chaosmind.domains.base import DomainBase
from chaosmind.evidence_v2 import (StaticCollector, fuse,
                                   detect_contradictions, AuditTrail)
from chaosmind.analysis.safety import parse_source


COMPONENTS = []
for mod, funcs in [("calc", ["add", "subtract", "multiply", "divide", "compute"]),
                   ("stats", ["mean", "median", "total"]),
                   ("pipeline", ["run"])]:
    for f in funcs:
        COMPONENTS.append(f"{mod}::{f}")

FUNC_NAMES = {f for c in ("calc", "stats", "pipeline") for f in
              ["add", "subtract", "multiply", "divide", "compute",
               "mean", "median", "total", "run"]}

TARGET_MODULES = ("calc", "stats", "pipeline", "tests")


def _static_edges(target_dir: str):
    """Build test-to-component edges from test source AST only.

    Returns ``(edges, status, message)``.  The source read is bounded and
    symlink-contained, and a parse failure is reported rather than hidden.
    """
    parsed = parse_source(target_dir, "tests.py")
    tree = parsed.tree
    static_edges: Dict[str, set] = {}
    if tree is None:
        return static_edges, parsed.status, parsed.message
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            comps = set()
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    fn = None
                    if isinstance(sub.func, ast.Name):
                        fn = sub.func.id
                    elif isinstance(sub.func, ast.Attribute):
                        fn = sub.func.attr
                    if fn in FUNC_NAMES:
                        for mod, funcs in [
                                ("calc", ["add", "subtract", "multiply",
                                          "divide", "compute"]),
                                ("stats", ["mean", "median", "total"]),
                                ("pipeline", ["run"])]:
                            if fn in funcs:
                                comps.add(f"{mod}::{fn}")
            static_edges[node.name] = comps
    return static_edges, parsed.status, parsed.message


class SoftwareDebuggingDomain(DomainBase):
    name = "software-debugging"
    analysis_mode = "static-only"
    dynamic_execution = "disabled"

    def __init__(self, target_dir=None):
        if target_dir is None:
            here = os.path.dirname(os.path.abspath(__file__))
            # default to the debugging demo target
            target_dir = os.path.abspath(os.path.join(
                here, "..", "..", "..", "..", "demos", "debugging_demo", "target"))
        self.target_dir = target_dir
        self._compute_static()

    def _compute_static(self):
        static_edges, source_status, source_message = _static_edges(
            self.target_dir)
        self.source_status = source_status
        self.source_diagnostics = [{
            "path": "tests.py", "status": source_status,
            "message": source_message,
        }] if source_status not in ("ok", "empty") else []
        test_names = sorted(static_edges)

        # Static priority only: count of test functions whose AST calls a
        # component.  This is NOT dynamic SBFL.  The legacy key name is kept
        # for cross-domain compatibility.
        static_scores = {}
        for comp in COMPONENTS:
            static_scores[comp] = float(sum(
                1 for tn in test_names if comp in static_edges.get(tn, set())))

        static_records = StaticCollector().collect(static_edges)
        self.all_records = static_records
        self.states = fuse(self.all_records)
        self.contradictions = detect_contradictions(self.all_records)
        self.audit = AuditTrail()
        self.audit.add_records(self.all_records)
        self.audit.set_states(self.states)

        self.static_edges = static_edges
        self.sbfl_scores = static_scores
        self.static_suspicion_scores = dict(static_scores)
        self.test_outcomes = {name: "not_run_static_only" for name in test_names}
        self.coverage = {}

        best_comp = max(COMPONENTS, key=lambda c: self.sbfl_scores.get(c, 0.0))
        self.best_idx = COMPONENTS.index(best_comp)
        self.best_score = self.sbfl_scores[best_comp]

    def build_problem(self) -> ProblemSpec:
        return ProblemSpec(
            name="software-debugging",
            description=(
                "Identify candidate suspicious components in a target by "
                "static source inspection over %d components. Dynamic target "
                "execution is disabled." % len(COMPONENTS)
            ),
            variables=[Variable("component_index", 0, len(COMPONENTS) - 1,
                                "index into component list", "integer")],
            objectives=[Objective("static_priority", "maximize",
                                  "static test-edge priority score")],
            constraints=[Constraint("budget", "evaluation budget", "inequality")],
            knowledge=[
                KnowledgeItem("Static dependency edges from test AST.", "fact"),
                KnowledgeItem("Dynamic execution is disabled; no runtime coverage or failures exist.", "fact"),
                KnowledgeItem("Static priority is not dynamic SBFL.", "assumption"),
            ],
            assumptions=["Hidden ground truth is not accessed."],
            missing_information=[
                "Dynamic test outcomes unavailable: arbitrary target execution is disabled."],
        )

    def evaluator(self):
        components = COMPONENTS
        scores = self.sbfl_scores

        def _evaluate_candidate(candidate):
            idx = int(candidate["component_index"])
            idx = max(0, min(len(components) - 1, idx))
            comp = components[idx]
            return {
                "objective": scores.get(comp, 0.0),
                "feasible": True,
                "constraint_violations": {},
                "cost": 1.0,
            }
        return _evaluate_candidate

    def reference_solution(self):
        return {"values": {"component_index": self.best_idx},
                "objective": self.best_score}

    def baselines(self):
        return ["random", "static_priority"]

    def components(self):
        return list(COMPONENTS)

    def evidence_summary(self):
        return {
            "contradictions": [list(x) for x in self.contradictions],
            "audit_summary": self.audit.summary(),
            "sbfl_scores": dict(self.sbfl_scores),
            "analysis_mode": self.analysis_mode,
            "dynamic_execution": self.dynamic_execution,
            "static_only": True,
            "source_status": self.source_status,
            "source_diagnostics": list(self.source_diagnostics),
        }
