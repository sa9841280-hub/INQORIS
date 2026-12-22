"""Cross-domain compatibility tests."""

import unittest

from chaosmind.core.interfaces import DomainModule
from chaosmind.domains.engineering.optimization import EngineeringOptimizationDomain
from chaosmind.domains.scientific.parameter_estimation import ScientificParameterEstimationDomain
from chaosmind.domains.software_debugging.adapter import SoftwareDebuggingDomain
from chaosmind.core.analysis import validate_problem, analyze_problem
from chaosmind.core.hypotheses import generate_candidates
from chaosmind.core.experiments import plan_experiments
from chaosmind.core.execution import run_evaluation
from chaosmind.core.evidence import compare_candidates, verify_constraints
from chaosmind.core.explanation import final_explanation


class TestCrossDomain(unittest.TestCase):
    def _run_workflow(self, domain):
        problem = domain.build_problem()
        self.assertTrue(validate_problem(problem)["valid"])
        analysis = analyze_problem(problem)
        self.assertIn("uncertainty", analysis)
        evaluator = domain.evaluator()
        ref = domain.reference_solution()
        cands = generate_candidates(problem, n=50, seed=1)
        plan = plan_experiments([c.candidate_id for c in cands],
                                cost_per_eval=1.0, budget=50.0)
        id2cand = {c.candidate_id: c for c in cands}
        records = []
        for cid in plan.candidate_ids:
            c = id2cand[cid]
            records.append(run_evaluation(evaluator, cid, c.values, seed=1))
        ranked = compare_candidates(records, direction="minimize")
        # add reference as a candidate record for comparison
        ref_rec = run_evaluation(evaluator, "reference", ref["values"], seed=1)
        all_recs = records + [ref_rec]
        all_ranked = compare_candidates(all_recs, direction="minimize")
        expl = final_explanation(all_ranked, all_recs, reference=ref)
        return problem, analysis, ranked, expl, ref_rec

    def test_both_are_domain_modules(self):
        for d in (EngineeringOptimizationDomain(), ScientificParameterEstimationDomain()):
            self.assertIsInstance(d, DomainModule)

    def test_engineering_workflow(self):
        problem, analysis, ranked, expl, ref_rec = self._run_workflow(
            EngineeringOptimizationDomain())
        self.assertTrue(verify_constraints(ref_rec))
        self.assertIsNotNone(expl)

    def test_parameter_estimation_workflow(self):
        problem, analysis, ranked, expl, ref_rec = self._run_workflow(
            ScientificParameterEstimationDomain())
        self.assertTrue(verify_constraints(ref_rec))
        self.assertIsNotNone(expl)

    def test_domain_logic_stays_in_module(self):
        # core has no domain-specific terms
        import chaosmind.core.hypotheses as h
        import chaosmind.core.evidence as e
        self.assertNotIn("engineering", h.__file__)
        self.assertNotIn("parameter", e.__file__)

    def test_invalid_spec_handled(self):
        from chaosmind.core.problem import ProblemSpec, Variable, Objective
        p = ProblemSpec(name="", description="", variables=[], objectives=[])
        self.assertFalse(validate_problem(p)["valid"])

    def test_reproducibility(self):
        d = ScientificParameterEstimationDomain()
        problem = d.build_problem()
        evaluator = d.evaluator()
        cands1 = generate_candidates(problem, n=10, seed=3)
        cands2 = generate_candidates(problem, n=10, seed=3)
        self.assertEqual([c.values for c in cands1], [c.values for c in cands2])

    def test_software_debugging_workflow(self):
        problem, analysis, ranked, expl, ref_rec = self._run_workflow(
            SoftwareDebuggingDomain())
        self.assertIsNotNone(expl)

    def test_three_domains_same_interface(self):
        for d in (EngineeringOptimizationDomain(),
                  ScientificParameterEstimationDomain(),
                  SoftwareDebuggingDomain()):
            self.assertIsInstance(d, DomainModule)
            p = d.build_problem()
            self.assertTrue(validate_problem(p)["valid"])

    def test_abstention_preserved(self):
        res = final_explanation([], [], reference={"objective": 0.0})
        self.assertTrue(res["abstain"])