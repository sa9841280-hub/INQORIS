"""Tests for the software debugging domain adapter."""

import unittest

from chaosmind.domains.software_debugging.adapter import SoftwareDebuggingDomain
from chaosmind.core.analysis import validate_problem, analyze_problem
from chaosmind.core.interfaces import DomainModule


class TestSoftwareDebuggingDomain(unittest.TestCase):
    def test_is_domain_module(self):
        d = SoftwareDebuggingDomain()
        self.assertIsInstance(d, DomainModule)

    def test_problem_valid(self):
        d = SoftwareDebuggingDomain()
        p = d.build_problem()
        self.assertTrue(validate_problem(p)["valid"])

    def test_components_count(self):
        d = SoftwareDebuggingDomain()
        self.assertEqual(len(d.components()), 9)

    def test_evaluator_returns_score(self):
        d = SoftwareDebuggingDomain()
        ev = d.evaluator()
        r = ev({"component_index": 0})
        self.assertIn("objective", r)
        self.assertTrue(r["feasible"])

    def test_hidden_ground_truth_not_accessed(self):
        # adapter must not read defects.json; check no ground_truth in target_dir usage
        d = SoftwareDebuggingDomain()
        self.assertNotIn("ground_truth", d.target_dir)

    def test_evidence_summary(self):
        d = SoftwareDebuggingDomain()
        s = d.evidence_summary()
        self.assertIn("contradictions", s)
        self.assertIn("sbfl_scores", s)

    def test_reproducibility(self):
        d1 = SoftwareDebuggingDomain()
        d2 = SoftwareDebuggingDomain()
        self.assertEqual(d1.sbfl_scores, d2.sbfl_scores)

    def test_analyze_uncertainty(self):
        d = SoftwareDebuggingDomain()
        a = analyze_problem(d.build_problem())
        self.assertIn("uncertainty", a)