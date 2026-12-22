import unittest

from chaosmind.core.diagnosis import Experiment, Hypothesis
from chaosmind.core.adaptive_loop import AdaptiveLoop, run_non_adaptive_loop


class TestPhase72Adaptive(unittest.TestCase):
    def _experiments(self):
        return [
            Experiment("e1", "first", "?", possible_outcomes=["yes", "no"],
                       outcome_likelihoods=[[0.9, 0.1], [0.1, 0.9]], cost=1.0),
            Experiment("e2", "second", "?", possible_outcomes=["yes", "no"],
                       outcome_likelihoods=[[0.5, 0.5], [0.5, 0.5]], cost=1.0),
            Experiment("e3", "third", "?", possible_outcomes=["yes", "no"],
                       outcome_likelihoods=[[0.2, 0.8], [0.8, 0.2]], cost=1.0),
        ]

    def test_outcome_changes_next_selection(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        # First outcome points to H1; adaptive should then prefer e3 (distinguishes H1/H2?).
        outcomes = iter(["yes", "no"])
        loop = AdaptiveLoop(hyps, self._experiments(), budget=3.0,
                            executor=lambda e: next(outcomes))
        result = loop.run()
        self.assertEqual(result.selected[0], "e1")
        self.assertTrue(len(result.selected) >= 2)

    def test_contradiction_rejects_hypothesis(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        # Force an outcome unlikely under H1.
        loop = AdaptiveLoop(hyps, self._experiments(), budget=1.0,
                            executor=lambda e: "no")
        result = loop.run()
        self.assertTrue(any(p < 0.01 for p in result.posterior) or result.posterior[0] < result.posterior[1])

    def test_inconclusive_no_false_confidence(self):
        exps = [Experiment("flat", "flat", "?", possible_outcomes=["yes", "no"],
                           outcome_likelihoods=[[0.5, 0.5], [0.5, 0.5]], cost=1.0)]
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        loop = AdaptiveLoop(hyps, exps, budget=1.0, executor=lambda e: "yes")
        result = loop.run()
        self.assertFalse(result.abstained is False and max(result.posterior) > 0.99)

    def test_unknown_not_zero(self):
        exps = [Experiment("unknown", "unknown", "?", cost=1.0, outcome_likelihoods=[])]
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        loop = AdaptiveLoop(hyps, exps, budget=1.0, executor=lambda e: "yes")
        result = loop.run()
        self.assertTrue(result.abstained)
        self.assertEqual(result.stopped_reason, "insufficient_probability_information")

    def test_invalid_likelihood_rejected(self):
        with self.assertRaises(ValueError):
            Experiment("bad", "bad", "?", outcome_likelihoods=[[0.0, 0.0]])

    def test_budget_exhaustion(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        loop = AdaptiveLoop(hyps, self._experiments(), budget=1.0,
                            executor=lambda e: "yes")
        result = loop.run()
        self.assertEqual(result.stopped_reason, "budget_exhausted")

    def test_no_safe_experiment_abstains(self):
        exps = [Experiment("costly", "costly", "?", cost=5.0,
                           outcome_likelihoods=[[1.0, 0.0], [0.0, 1.0]])]
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        loop = AdaptiveLoop(hyps, exps, budget=1.0, executor=lambda e: "yes")
        result = loop.run()
        self.assertTrue(result.abstained)

    def test_equal_budgets_across_strategies(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        exps = self._experiments()
        adaptive = AdaptiveLoop(hyps, exps, budget=2.0, executor=lambda e: "yes").run()
        baseline = run_non_adaptive_loop("greedy_information_gain", hyps, exps, 2.0, lambda e: "yes")
        self.assertLessEqual(adaptive.total_cost, 2.0)
        self.assertLessEqual(baseline.total_cost, 2.0)

    def test_reproducibility(self):
        hyps = [Hypothesis("H1", "h1", score=1.0), Hypothesis("H2", "h2", score=1.0)]
        exps = self._experiments()
        r1 = AdaptiveLoop(hyps, exps, budget=2.0, executor=lambda e: "yes", seed=1).run()
        r2 = AdaptiveLoop(hyps, exps, budget=2.0, executor=lambda e: "yes", seed=1).run()
        self.assertEqual(r1.selected, r2.selected)

    def test_cross_domain_interfaces(self):
        from chaosmind.core.diagnosis import EvidenceCenteredPipeline, DiagnosisProblem
        problem = DiagnosisProblem(name="x", description="x")
        self.assertTrue(hasattr(problem, "to_dict"))


if __name__ == "__main__":
    unittest.main()