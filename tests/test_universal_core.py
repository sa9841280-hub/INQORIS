"""Tests for the universal problem-solving core."""

import unittest

from chaosmind.core.problem import (Variable, Objective, Constraint,
                                    KnowledgeItem, ProblemSpec)
from chaosmind.core.analysis import (missing_information,
                                    assumptions_vs_facts, analyze_problem)
from chaosmind.core.hypotheses import generate_candidates, Candidate
from chaosmind.core.experiments import plan_experiments
from chaosmind.core.execution import run_evaluation
from chaosmind.core.evidence import (compare_candidates, verify_constraints,
                                    detect_contradictions, uncertainty_report)
from chaosmind.core.explanation import final_explanation
from chaosmind.core.interfaces import DomainModule
from chaosmind.core.analysis import validate_problem


def _make_problem():
    return ProblemSpec(
        name="p",
        description="desc",
        variables=[Variable("x", 0.0, 1.0, "x var")],
        objectives=[Objective("f", "minimize")],
        constraints=[Constraint("c", "x<=1")],
        knowledge=[KnowledgeItem("fact1", "fact"),
                   KnowledgeItem("ass1", "assumption")],
        assumptions=["a1"],
    )


class TestUniversalCore(unittest.TestCase):
    def test_problem_validate_ok(self):
        self.assertEqual(_make_problem().validate(), [])

    def test_problem_validate_missing_name(self):
        p = _make_problem(); p.name = ""
        self.assertIn("problem name is required", p.validate())

    def test_problem_validate_no_variables(self):
        p = _make_problem(); p.variables = []
        self.assertIn("at least one variable is required", p.validate())

    def test_problem_validate_no_objectives(self):
        p = _make_problem(); p.objectives = []
        self.assertIn("at least one objective is required", p.validate())

    def test_problem_validate_duplicate_variables(self):
        p = _make_problem(); p.variables.append(Variable("x", 0, 1))
        self.assertIn("variable names must be unique", p.validate())

    def test_problem_validate_bad_bounds(self):
        p = _make_problem(); p.variables[0].lower = 5
        self.assertIn("variable x: lower > upper", p.validate())

    def test_problem_validate_bad_direction(self):
        p = _make_problem(); p.objectives[0].direction = "sideways"
        self.assertTrue(any("invalid direction" in i for i in p.validate()))

    def test_variable_contains(self):
        v = Variable("x", 0.0, 2.0)
        self.assertTrue(v.contains(1.0))
        self.assertFalse(v.contains(3.0))

    def test_missing_information(self):
        p = _make_problem()
        p.missing_information = []
        p.constraints = []
        p.knowledge = []
        p.assumptions = []
        p.variables[0].description = ""
        mi = missing_information(p)
        self.assertIn("no constraints declared", mi)
        self.assertIn("no knowledge or evidence declared", mi)

    def test_assumptions_vs_facts(self):
        p = _make_problem()
        r = assumptions_vs_facts(p)
        self.assertIn("fact1", r["facts"])
        self.assertIn("ass1", r["assumptions"])
        self.assertIn("a1", r["assumptions"])

    def test_analyze_problem(self):
        p = _make_problem()
        a = analyze_problem(p)
        self.assertIn("validation", a)
        self.assertIn("uncertainty", a)

    def test_generate_candidates_random(self):
        p = _make_problem()
        cands = generate_candidates(p, n=5, seed=1)
        self.assertEqual(len(cands), 5)
        self.assertTrue(all(isinstance(c, Candidate) for c in cands))

    def test_generate_candidates_grid(self):
        p = ProblemSpec(name="p2", description="d",
                        variables=[Variable("x", 0.0, 1.0), Variable("y", 0.0, 1.0)],
                        objectives=[Objective("f", "minimize")])
        cands = generate_candidates(p, n=9, seed=1, strategy="grid")
        self.assertLessEqual(len(cands), 9)
        self.assertTrue(all(c.generation_method == "grid" for c in cands))

    def test_generate_candidates_reproducible(self):
        p = _make_problem()
        a = generate_candidates(p, n=5, seed=7)
        b = generate_candidates(p, n=5, seed=7)
        self.assertEqual([c.values for c in a], [c.values for c in b])

    def test_plan_experiments_all(self):
        plan = plan_experiments(["a", "b", "c"], cost_per_eval=1.0, budget=10.0)
        self.assertEqual(plan.candidate_ids, ["a", "b", "c"])
        self.assertEqual(plan.estimated_cost, 3.0)

    def test_plan_experiments_budget_cap(self):
        plan = plan_experiments(["a", "b", "c"], cost_per_eval=2.0, budget=3.0)
        self.assertEqual(len(plan.candidate_ids), 1)

    def test_run_evaluation(self):
        def ev(c):
            return {"objective": c["x"], "feasible": True,
                    "constraint_violations": {}, "cost": 1.0}
        rec = run_evaluation(ev, "c1", {"x": 0.5}, seed=1)
        self.assertEqual(rec.candidate_id, "c1")
        self.assertEqual(rec.outputs["objective"], 0.5)
        self.assertTrue(rec.feasible)
        self.assertIsNone(rec.error)

    def test_run_evaluation_error(self):
        def ev(c):
            raise ValueError("boom")
        rec = run_evaluation(ev, "c1", {"x": 0.5}, seed=1)
        self.assertIsNotNone(rec.error)
        self.assertFalse(rec.feasible)

    def test_run_evaluation_reproducible_seed(self):
        def ev(c):
            return {"objective": c["x"], "feasible": True,
                    "constraint_violations": {}, "cost": 1.0}
        r1 = run_evaluation(ev, "c1", {"x": 0.5}, seed=1)
        r2 = run_evaluation(ev, "c1", {"x": 0.5}, seed=1)
        self.assertEqual(r1.seed, r2.seed)

    def test_verify_constraints(self):
        from chaosmind.core.execution import EvaluationRecord
        rec = EvaluationRecord("c", {"x": 0}, {"objective": 1.0}, True, {"g": 0.0}, 1.0, 1)
        self.assertTrue(verify_constraints(rec))
        rec2 = EvaluationRecord("c2", {"x": 0}, {"objective": 1.0}, True, {"g": 0.5}, 1.0, 1)
        self.assertFalse(verify_constraints(rec2))

    def test_compare_candidates(self):
        from chaosmind.core.execution import EvaluationRecord
        r1 = EvaluationRecord("a", {}, {"objective": 2.0}, True, {}, 1.0, 1)
        r2 = EvaluationRecord("b", {}, {"objective": 1.0}, True, {}, 1.0, 1)
        ranked = compare_candidates([r1, r2], direction="minimize")
        self.assertEqual(ranked[0]["candidate_id"], "b")

    def test_detect_contradictions(self):
        from chaosmind.core.execution import EvaluationRecord
        r = EvaluationRecord("a", {}, {"objective": 1.0}, True, {"g": 0.5}, 1.0, 1)
        self.assertTrue(detect_contradictions([r]))

    def test_uncertainty_report(self):
        from chaosmind.core.execution import EvaluationRecord
        r1 = EvaluationRecord("a", {}, {"objective": 1.0}, True, {}, 1.0, 1)
        r2 = EvaluationRecord("b", {}, {"objective": 2.0}, True, {}, 1.0, 1)
        u = uncertainty_report([r1, r2])
        self.assertEqual(u["n_feasible"], 2)
        self.assertFalse(u["insufficient_evidence"])

    def test_final_explanation_abstain(self):
        res = final_explanation([], [], reference={"objective": 0.0})
        self.assertTrue(res["abstain"])

    def test_final_explanation_best(self):
        from chaosmind.core.execution import EvaluationRecord
        r1 = EvaluationRecord("a", {}, {"objective": 1.0}, True, {}, 1.0, 1)
        r2 = EvaluationRecord("b", {}, {"objective": 2.0}, True, {}, 1.0, 1)
        ranked = [{"candidate_id": "a", "objective": 1.0, "feasible": True, "cost": 1.0},
                  {"candidate_id": "b", "objective": 2.0, "feasible": True, "cost": 1.0}]
        res = final_explanation(ranked, [r1, r2], reference={"objective": 0.0})
        self.assertFalse(res["abstain"])
        self.assertEqual(res["best"]["candidate_id"], "a")

    def test_domain_interface_is_protocol(self):
        self.assertTrue(hasattr(DomainModule, "build_problem"))

    def test_validate_problem_helper(self):
        from chaosmind.core.analysis import validate_problem
        self.assertTrue(validate_problem(_make_problem())["valid"])