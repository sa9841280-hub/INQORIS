"""Tests for the engineering optimization domain."""

import unittest

from chaosmind.domains.engineering.optimization import EngineeringOptimizationDomain
from chaosmind.core.analysis import validate_problem, analyze_problem


class TestEngineeringDomain(unittest.TestCase):
    def test_domain_build_problem_valid(self):
        d = EngineeringOptimizationDomain()
        p = d.build_problem()
        self.assertTrue(validate_problem(p)["valid"])

    def test_domain_reference_solution(self):
        d = EngineeringOptimizationDomain()
        ref = d.reference_solution()
        self.assertEqual(ref["values"], {"x1": 1.0, "x2": 2.0})
        self.assertEqual(ref["objective"], 0.0)

    def test_evaluator_optimum(self):
        d = EngineeringOptimizationDomain()
        ev = d.evaluator()
        r = ev({"x1": 1.0, "x2": 2.0})
        self.assertEqual(r["objective"], 0.0)
        self.assertTrue(r["feasible"])
        self.assertEqual(r["constraint_violations"]["g1"], 0.0)
        self.assertEqual(r["constraint_violations"]["g2"], 0.0)

    def test_evaluator_infeasible(self):
        d = EngineeringOptimizationDomain()
        ev = d.evaluator()
        r = ev({"x1": 2.0, "x2": 2.0})
        self.assertFalse(r["feasible"])

    def test_baselines(self):
        d = EngineeringOptimizationDomain()
        self.assertIn("random", d.baselines())
        self.assertIn("grid", d.baselines())

    def test_analyze_problem_low_uncertainty(self):
        d = EngineeringOptimizationDomain()
        a = analyze_problem(d.build_problem())
        self.assertEqual(a["uncertainty"], "low")