import unittest

from chaosmind.core.diagnosis import Experiment, Hypothesis
from chaosmind.core.adaptive_loop import (
    AdaptiveLoop, run_non_adaptive_loop, ExperimentEvidenceRecord,
)
from chaosmind.core.domain_adaptive import adapt_domain, domain_supports_adaptive
from chaosmind.domains.engineering.optimization import EngineeringOptimizationDomain
from chaosmind.domains.scientific.parameter_estimation import ScientificParameterEstimationDomain
from chaosmind.domains.software_debugging.adapter import SoftwareDebuggingDomain


class TestPhase721Remediation(unittest.TestCase):
    def _experiments(self):
        return [
            Experiment("e1", "first", "?", possible_outcomes=["yes", "no"],
                       outcome_likelihoods=[[0.9, 0.1], [0.1, 0.9]], cost=1.0),
            Experiment("e2", "second", "?", possible_outcomes=["yes", "no"],
                       outcome_likelihoods=[[0.8, 0.2], [0.2, 0.8]], cost=1.0),
            Experiment("e3", "third", "?", possible_outcomes=["yes", "no"],
                       outcome_likelihoods=[[0.2, 0.8], [0.8, 0.2]], cost=1.0),
        ]

    def test_evidence_record_created(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        loop = AdaptiveLoop(hyps, self._experiments(), budget=2.0, executor=lambda e: "yes")
        result = loop.run()
        self.assertEqual(len(result.evidence_records), len(result.steps))
        self.assertIsInstance(result.evidence_records[0], ExperimentEvidenceRecord)
        self.assertEqual(result.evidence_records[0].experiment_id, result.selected[0])

    def test_evidence_traceability(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        loop = AdaptiveLoop(hyps, self._experiments(), budget=2.0, executor=lambda e: "yes")
        result = loop.run()
        record = result.evidence_records[0]
        self.assertIn(record.evidence_id, result.evidence_trace)
        self.assertTrue(any(record.evidence_id in h.supporting_evidence or record.evidence_id in h.contradicting_evidence for h in hyps))

    def test_random_baseline_reproducible(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        exps = self._experiments()
        r1 = run_non_adaptive_loop("random", hyps, exps, 2.0, lambda e: "yes", seed=7)
        r2 = run_non_adaptive_loop("random", hyps, exps, 2.0, lambda e: "yes", seed=7)
        self.assertEqual(r1.selected, r2.selected)
        self.assertEqual(r1.seed, 7)

    def test_equal_budgets(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        exps = self._experiments()
        for strategy in ["random", "fixed_order", "greedy_information_gain", "cost_aware_information_gain"]:
            r = run_non_adaptive_loop(strategy, hyps, exps, 2.0, lambda e: "yes")
            self.assertLessEqual(r.total_cost, 2.0)

    def test_invalid_observation_abstains(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        loop = AdaptiveLoop(hyps, self._experiments(), budget=2.0, executor=lambda e: "maybe")
        result = loop.run()
        self.assertTrue(result.abstained or result.stopped_reason == "invalid_observation")

    def test_unknown_gain_abstains(self):
        exps = [Experiment("unknown", "unknown", "?", cost=1.0, outcome_likelihoods=[])]
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        loop = AdaptiveLoop(hyps, exps, budget=1.0, executor=lambda e: "yes")
        result = loop.run()
        self.assertTrue(result.abstained)

    def test_domain_adapters(self):
        for domain in (EngineeringOptimizationDomain(), ScientificParameterEstimationDomain(), SoftwareDebuggingDomain()):
            self.assertTrue(domain_supports_adaptive(domain))
            hypotheses, experiments, executor = adapt_domain(domain)
            self.assertTrue(hypotheses)
            self.assertTrue(experiments)
            loop = AdaptiveLoop(hypotheses, experiments, budget=2.0, executor=executor)
            result = loop.run()
            self.assertTrue(result.steps)
            self.assertTrue(result.evidence_records)

    def test_ground_truth_isolation(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        loop = AdaptiveLoop(hyps, self._experiments(), budget=2.0, executor=lambda e: "yes")
        result = loop.run()
        for record in result.evidence_records:
            self.assertNotIn("truth", record.to_dict())


if __name__ == "__main__":
    unittest.main()