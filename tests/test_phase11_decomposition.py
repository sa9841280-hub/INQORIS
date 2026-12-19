import unittest

from chaosmind.core.problem import ProblemSpec, Variable, Objective, Constraint
from chaosmind.core.decomposition import decompose, DecompositionPlan, Subproblem


def make_problem():
    return ProblemSpec(
        name="demo",
        description="demo problem",
        variables=[Variable("x", 0.0, 1.0), Variable("y", 0.0, 1.0)],
        objectives=[Objective("o1", "minimize"), Objective("o2", "maximize")],
        constraints=[Constraint("c1")],
    )


class SingleObjectiveTest(unittest.TestCase):
    def test_single_objective_keeps_parent(self):
        problem = ProblemSpec(
            name="p",
            description="d",
            variables=[Variable("x", 0.0, 1.0)],
            objectives=[Objective("o1", "minimize")],
        )
        plan = decompose(problem)
        self.assertEqual(plan.method, "single")
        self.assertEqual(len(plan.subproblems), 1)
        sub = plan.subproblems[0]
        self.assertEqual(sub.id, "s1")
        self.assertEqual(sub.problem.objectives, problem.objectives)
        self.assertEqual(sub.problem.variables, problem.variables)


class TwoObjectivesTest(unittest.TestCase):
    def test_two_objectives_split(self):
        problem = make_problem()
        plan = decompose(problem)
        self.assertEqual(plan.method, "objective_split")
        self.assertEqual(len(plan.subproblems), 2)
        for index, sub in enumerate(plan.subproblems, start=1):
            self.assertEqual(sub.id, "s%d" % index)
            self.assertEqual(len(sub.problem.objectives), 1)
            self.assertIn(sub.problem.objectives[0], problem.objectives)


class ExplicitPartsTest(unittest.TestCase):
    def test_explicit_parts_select_objectives_and_variables(self):
        problem = make_problem()
        plan = decompose(problem, parts=[
            {"id": "s1", "title": "A", "objective_indexes": [0],
             "variable_names": ["x"]},
        ])
        self.assertEqual(plan.method, "explicit")
        sub = plan.subproblems[0]
        self.assertEqual(sub.problem.objectives, [problem.objectives[0]])
        self.assertEqual([v.name for v in sub.problem.variables], ["x"])
        # Constraint has no variable reference field, so all parent constraints stay.
        self.assertEqual(sub.problem.constraints, problem.constraints)


class OrderTest(unittest.TestCase):
    def test_order_respects_depends_on(self):
        problem = make_problem()
        plan = decompose(problem, parts=[
            {"id": "a", "depends_on": ["b"]},
            {"id": "b"},
        ])
        self.assertEqual([s.id for s in plan.order()], ["b", "a"])


class UnknownDependencyTest(unittest.TestCase):
    def test_unknown_dependency_reported(self):
        problem = make_problem()
        plan = DecompositionPlan(
            parent_name="p",
            subproblems=[Subproblem(id="a", title="A", description="",
                                     problem=problem, depends_on=["zz"])],
            method="explicit")
        errors = plan.validate()
        self.assertTrue(any("unknown id zz" in e for e in errors))
        with self.assertRaises(ValueError):
            plan.order()


class CycleTest(unittest.TestCase):
    def test_cycle_reported(self):
        problem = make_problem()
        plan = DecompositionPlan(
            parent_name="p",
            subproblems=[
                Subproblem(id="a", title="A", description="",
                            problem=problem, depends_on=["b"]),
                Subproblem(id="b", title="B", description="",
                            problem=problem, depends_on=["a"]),
            ],
            method="explicit")
        errors = plan.validate()
        self.assertTrue(any("cycle" in e for e in errors))


class DuplicateIdsTest(unittest.TestCase):
    def test_duplicate_ids_reported(self):
        problem = make_problem()
        plan = DecompositionPlan(
            parent_name="p",
            subproblems=[
                Subproblem(id="a", title="A", description="",
                            problem=problem),
                Subproblem(id="a", title="B", description="",
                            problem=problem),
            ],
            method="explicit")
        errors = plan.validate()
        self.assertTrue(any("unique" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
