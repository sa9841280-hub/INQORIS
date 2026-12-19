import unittest

from chaosmind.core.problem import (ProblemSpec, Variable, Objective,
                                   Constraint, KnowledgeItem)
from chaosmind.core.workflow import (solve_problem, run_problem_workflow,
                                   compare_experiment_strategies, WorkflowError)
from chaosmind.unified.registry import get_domain
from chaosmind.unified.runner import run_domain


class SolveProblemMatchesDomainRunnerTest(unittest.TestCase):
    def test_solve_problem_matches_domain_runner(self):
        domain = get_domain("software_debugging")
        problem = domain.build_problem()
        evaluator = domain.evaluator()
        wf = solve_problem(problem, evaluator, seed=0)
        rd = run_domain("software_debugging", seed=0)
        wf_best = (wf["final"]["best"] or {}).get("candidate_id")
        rd_best = (rd["final"]["best"] or {}).get("candidate_id")
        self.assertEqual(wf_best, rd_best)
        wf_ranked = [r["candidate_id"] for r in wf["ranked"]]
        rd_ranked = [r["candidate_id"] for r in rd["evidence"]["ranking"]]
        self.assertEqual(wf_ranked, rd_ranked)
        self.assertEqual(len(wf["contradictions"]),
                         len(rd["evidence"]["contradictions"]))


class InvalidProblemTest(unittest.TestCase):
    def test_solve_problem_rejects_invalid_problem(self):
        problem = ProblemSpec(name="", description="",
                              variables=[], objectives=[])
        with self.assertRaises(WorkflowError):
            solve_problem(problem, lambda values: None)


class RecordsTest(unittest.TestCase):
    def test_solve_problem_records_planned_experiments(self):
        domain = get_domain("software_debugging")
        problem = domain.build_problem()
        evaluator = domain.evaluator()
        wf = solve_problem(problem, evaluator, seed=0)
        plan = wf["experiment_plan"]
        self.assertEqual(len(wf["records"]), len(plan.candidate_ids))
        for rec in wf["records"]:
            for attr in ("candidate_id", "inputs", "outputs", "feasible",
                         "constraint_violations", "cost", "seed"):
                self.assertTrue(hasattr(rec, attr), attr)


if __name__ == "__main__":
    unittest.main()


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


def make_single_problem():
    return ProblemSpec(
        name="p",
        description="d",
        variables=[Variable("x", 0.0, 1.0, "x desc")],
        objectives=[Objective("o1", "minimize")],
        constraints=[Constraint("c1")],
        knowledge=[KnowledgeItem("k1", "fact")],
        assumptions=["a1"],
    )


def simple_evaluator(values):
    return {"objective": 1.0, "feasible": True,
            "constraint_violations": {}, "cost": 1.0}


def failing_evaluator_for_x(values):
    if "x" in values:
        raise RuntimeError("boom x")
    return {"objective": 1.0, "feasible": True,
            "constraint_violations": {}, "cost": 1.0}


class WorkflowSingleObjectiveTest(unittest.TestCase):
    def test_single_objective_one_stage_validated(self):
        problem = make_single_problem()
        wf = run_problem_workflow(problem, simple_evaluator)
        self.assertEqual(len(wf["stages"]), 1)
        self.assertEqual(wf["stages"][0]["status"], "solved")
        self.assertEqual(wf["validation"]["status"], "validated")
        direct = solve_problem(problem, simple_evaluator, seed=0)
        self.assertEqual(wf["stages"][0]["best_candidate"]["candidate_id"],
                         direct["final"]["best"]["candidate_id"])


class WorkflowExplicitPartsTest(unittest.TestCase):
    def test_explicit_two_parts_recorded(self):
        problem = make_problem()
        parts = [
            {"id": "s1", "objective_indexes": [0], "variable_names": ["x"]},
            {"id": "s2", "objective_indexes": [1]},
        ]
        wf = run_problem_workflow(problem, simple_evaluator, parts=parts)
        self.assertEqual([s["id"] for s in wf["stages"]], ["s1", "s2"])
        for stage in wf["stages"]:
            self.assertEqual(stage["depends_on"], [])


class WorkflowReversedPartsTest(unittest.TestCase):
    def test_reversed_parts_order_s1_then_s2(self):
        problem = make_problem()
        parts = [
            {"id": "s2", "depends_on": ["s1"]},
            {"id": "s1"},
        ]
        wf = run_problem_workflow(problem, simple_evaluator, parts=parts)
        self.assertEqual(wf["decomposition"]["ordered_ids"], ["s1", "s2"])
        self.assertEqual([s["id"] for s in wf["stages"]], ["s1", "s2"])


class WorkflowEvaluatorFailureTest(unittest.TestCase):
    def test_evaluator_failure_fails_only_that_stage(self):
        problem = make_problem()
        parts = [
            {"id": "s1", "objective_indexes": [0], "variable_names": ["x"]},
            {"id": "s2", "objective_indexes": [1], "variable_names": ["y"]},
        ]
        wf = run_problem_workflow(problem, failing_evaluator_for_x, parts=parts)
        self.assertEqual([s["id"] for s in wf["stages"]], ["s1", "s2"])
        self.assertEqual(wf["stages"][0]["status"], "failed")
        self.assertIn("boom x", wf["stages"][0]["error"])
        self.assertEqual(wf["stages"][1]["status"], "solved")
        self.assertEqual(wf["validation"]["status"], "incomplete")


if __name__ == "__main__":
    unittest.main()


class CompareExperimentStrategiesTest(unittest.TestCase):
    def test_default_strategies_record_counts(self):
        problem = make_single_problem()
        res = compare_experiment_strategies(problem, simple_evaluator, seed=0)
        by = {r["strategy"]: r for r in res["results"]}
        direct_all = solve_problem(problem, simple_evaluator, seed=0,
                                   strategy="all")
        self.assertEqual(by["all"]["records_count"],
                         len(direct_all["records"]))
        self.assertEqual(by["first_k:1"]["records_count"], 1)
        self.assertEqual(by["random_k:1"]["records_count"], 1)
        self.assertIsInstance(res["agreement"], bool)
        self.assertEqual(set(res["best_by_strategy"]),
                         {"all", "first_k:1", "random_k:1"})

    def test_first_k_covers_all_when_k_too_large(self):
        problem = make_single_problem()
        res = compare_experiment_strategies(
            problem, simple_evaluator, strategies=("all", "first_k:5"), seed=0)
        by = {r["strategy"]: r for r in res["results"]}
        self.assertEqual(by["first_k:5"]["records_count"],
                         by["all"]["records_count"])
        self.assertEqual(by["first_k:5"]["best_candidate"],
                         by["all"]["best_candidate"])
        self.assertTrue(res["agreement"])

    def test_unknown_strategy_selects_all(self):
        problem = make_single_problem()
        res = compare_experiment_strategies(
            problem, simple_evaluator,
            strategies=("all", "bogus"), seed=0)
        by = {r["strategy"]: r for r in res["results"]}
        self.assertEqual(by["bogus"]["records_count"],
                         by["all"]["records_count"])


if __name__ == "__main__":
    unittest.main()
