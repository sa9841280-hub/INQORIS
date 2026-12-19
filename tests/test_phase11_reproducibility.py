"""Reproducibility tests for the Phase 11 workflow."""

import unittest

from chaosmind.core.problem import (ProblemSpec, Variable, Objective,
                                   Constraint, KnowledgeItem)
from chaosmind.core.workflow import (solve_problem,
                                     run_problem_workflow,
                                     compare_experiment_strategies)
from chaosmind.reproducibility.seeding import derive_seed


def make_problem():
    return ProblemSpec(
        name="p",
        description="d",
        variables=[Variable("x", 0.0, 1.0, "x desc"),
                   Variable("y", 0.0, 1.0, "y desc")],
        objectives=[Objective("o1", "minimize"),
                    Objective("o2", "maximize")],
        constraints=[Constraint("c1")],
        knowledge=[KnowledgeItem("k1", "fact")],
        assumptions=["a1"],
    )


def simple_evaluator(values):
    return {"objective": 1.0, "feasible": True,
            "constraint_violations": {}, "cost": 1.0}


def strip_workflow_id(result):
    result = dict(result)
    result.pop("workflow_id", None)
    return result


class SameSeedReproTest(unittest.TestCase):
    def test_same_seed_same_result(self):
        p1 = run_problem_workflow(make_problem(), simple_evaluator,
                                  seed=7)
        p2 = run_problem_workflow(make_problem(), simple_evaluator,
                                  seed=7)
        self.assertNotEqual(p1["workflow_id"], p2["workflow_id"])
        self.assertEqual(strip_workflow_id(p1), strip_workflow_id(p2))

    def test_different_seeds_both_valid(self):
        r1 = run_problem_workflow(make_problem(), simple_evaluator, seed=7)
        r2 = run_problem_workflow(make_problem(), simple_evaluator, seed=8)
        for r in (r1, r2):
            self.assertTrue(r["validation"]["status"])
            for stage in r["stages"]:
                self.assertIn(stage["status"], ("solved", "failed"))


class SolveProblemReproTest(unittest.TestCase):
    def test_solve_problem_same_seed_identical(self):
        problem = make_problem()
        r1 = solve_problem(problem, simple_evaluator, seed=7)
        r2 = solve_problem(problem, simple_evaluator, seed=7)
        self.assertEqual([c["id"] for c in r1["candidates"]],
                         [c["id"] for c in r2["candidates"]])
        self.assertEqual([x["candidate_id"] for x in r1["ranked"]],
                         [x["candidate_id"] for x in r2["ranked"]])
        self.assertEqual((r1["final"]["best"] or {}).get("candidate_id"),
                         (r2["final"]["best"] or {}).get("candidate_id"))

    def test_seed_derivation_deterministic(self):
        self.assertEqual(derive_seed("a", 7), derive_seed("a", 7))
        self.assertNotEqual(derive_seed("a", 7), derive_seed("a", 8))


class CompareStrategiesReproTest(unittest.TestCase):
    def test_same_seed_random_k1_identical(self):
        r1 = compare_experiment_strategies(
            make_problem(), simple_evaluator,
            strategies=("random_k:1",), seed=7)
        r2 = compare_experiment_strategies(
            make_problem(), simple_evaluator,
            strategies=("random_k:1",), seed=7)
        self.assertEqual(r1["results"], r2["results"])


if __name__ == "__main__":
    unittest.main()
