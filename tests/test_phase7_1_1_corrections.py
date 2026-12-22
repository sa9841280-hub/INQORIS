import math
import unittest

from chaosmind.core.diagnosis import (
    DiagnosisProblem,
    Evidence,
    Experiment,
    Hypothesis,
    Observation,
    OutcomeType,
    EvidenceCenteredPipeline,
    ProbabilityValidationError,
    validate_outcome_likelihoods,
    ScoringWeights,
)
from chaosmind.core.experiment_selection import (
    compare_selection_strategies,
    experiment_information_gain,
)


class TestProbabilityValidation(unittest.TestCase):
    def test_valid_distribution_accepted(self):
        validate_outcome_likelihoods([[1.0, 0.0], [0.5, 0.5]])

    def test_negative_rejected(self):
        with self.assertRaises(ProbabilityValidationError):
            validate_outcome_likelihoods([[1.2, -0.2]])

    def test_greater_than_one_rejected(self):
        with self.assertRaises(ProbabilityValidationError):
            validate_outcome_likelihoods([[1.2, -0.2]])

    def test_wrong_sum_rejected(self):
        with self.assertRaises(ProbabilityValidationError):
            validate_outcome_likelihoods([[0.2, 0.2]])

    def test_zero_row_rejected(self):
        with self.assertRaises(ProbabilityValidationError):
            validate_outcome_likelihoods([[0.0, 0.0], [1.0, 0.0]])

    def test_nonfinite_rejected(self):
        with self.assertRaises(ProbabilityValidationError):
            validate_outcome_likelihoods([[float("nan"), 0.0]])

    def test_unknown_empty_accepted(self):
        self.assertIsNone(validate_outcome_likelihoods([]))
        self.assertIsNone(validate_outcome_likelihoods(None))

    def test_experiment_constructor_rejects_invalid(self):
        with self.assertRaises(ProbabilityValidationError):
            Experiment("bad", "bad", "?", outcome_likelihoods=[[0.0, 0.0]])


class TestUnknownGain(unittest.TestCase):
    def test_unknown_not_zero(self):
        exp = Experiment("u", "u", "?", cost=1.0, outcome_likelihoods=[])
        gain, reason = experiment_information_gain(exp, [0.5, 0.5])
        self.assertIsNone(gain)
        self.assertIn("ABSTAIN", reason)

    def test_zero_gain_known(self):
        exp = Experiment("z", "z", "?", cost=1.0, outcome_likelihoods=[[0.5, 0.5], [0.5, 0.5]])
        gain, reason = experiment_information_gain(exp, [0.5, 0.5])
        self.assertEqual(gain, 0.0)
        self.assertNotIn("ABSTAIN", reason)

    def test_selection_reports_unknown(self):
        unknown = Experiment("u", "u", "?", cost=1.0, outcome_likelihoods=[])
        known = Experiment("k", "k", "?", cost=1.0, outcome_likelihoods=[[1.0, 0.0], [0.0, 1.0]])
        result = compare_selection_strategies([unknown, known], 2.0, ["H1", "H2"])
        self.assertEqual(result["greedy_information_gain"]["unknown_gain_count"], 1)


class TestPredictionHandling(unittest.TestCase):
    def test_predictions_influence_status(self):
        problem = DiagnosisProblem(name="demo", description="demo",
                                  observations=[Observation("o1", "symptom", "failure")])
        ev = [Evidence("e1", "static", "static", "src", target="A",
                       strength="direct", supports=["A"], independence_key="src:A")]
        hyp = [Hypothesis("H-A", "issue at A", location="A",
                          supporting_evidence=["e1"],
                          predicted_observations=["o1"],
                          observed_symptoms=["o1"])]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        self.assertEqual(result.ranked_hypotheses[0].supporting_predictions, ["o1"])
        self.assertEqual(result.outcome, OutcomeType.SUPPORTED)

    def test_untested_prediction_prevents_supported(self):
        problem = DiagnosisProblem(name="demo", description="demo",
                                  observations=[Observation("o1", "symptom", "failure")])
        ev = [Evidence("e1", "static", "static", "src", target="A",
                       strength="direct", supports=["A"], independence_key="src:A")]
        hyp = [Hypothesis("H-A", "issue at A", location="A",
                          supporting_evidence=["e1"],
                          predicted_observations=["o2"],
                          observed_symptoms=["o1"])]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        self.assertEqual(result.ranked_hypotheses[0].untested_predictions, ["o2"])
        self.assertNotEqual(result.outcome, OutcomeType.SUPPORTED)

    def test_failed_prediction_recorded(self):
        problem = DiagnosisProblem(name="demo", description="demo",
                                  observations=[Observation("o1", "symptom", "failure")])
        ev = [Evidence("e1", "static", "static", "src", target="A",
                       strength="direct", supports=["A"], independence_key="src:A")]
        hyp = [Hypothesis("H-A", "issue at A", location="A",
                          supporting_evidence=["e1"],
                          predicted_observations=["o2"],
                          tested_predictions=["o2"],
                          observed_symptoms=["o1"])]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        self.assertEqual(result.ranked_hypotheses[0].failed_predictions, ["o2"])

    def test_compatible_prediction_inconclusive(self):
        problem = DiagnosisProblem(name="demo", description="demo",
                                  observations=[Observation("o1", "symptom", "failure")])
        ev = [
            Evidence("e1", "static", "static", "src", target="A",
                     strength="inferred", supports=["A"], independence_key="src:A"),
            Evidence("e2", "static", "static", "src", target="B",
                     strength="inferred", supports=["B"], independence_key="src:B"),
        ]
        hyp = [
            Hypothesis("H-A", "issue at A", location="A",
                       supporting_evidence=["e1"], predicted_observations=["o1"],
                       observed_symptoms=["o1"]),
            Hypothesis("H-B", "issue at B", location="B",
                       supporting_evidence=["e2"], predicted_observations=["o1"],
                       observed_symptoms=["o1"]),
        ]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        for h in result.ranked_hypotheses:
            self.assertEqual(h.inconclusive_predictions, ["o1"])


class TestStoppingRules(unittest.TestCase):
    def test_equal_budgets_and_max_counts(self):
        exps = [
            Experiment("a", "a", "?", cost=1.0, outcome_likelihoods=[[1.0, 0.0], [0.0, 1.0]]),
            Experiment("b", "b", "?", cost=1.0, outcome_likelihoods=[[0.8, 0.2], [0.2, 0.8]]),
        ]
        result = compare_selection_strategies(exps, 1.5, ["H1", "H2"], max_experiments=1)
        for name, value in result.items():
            self.assertLessEqual(len(value["selected"]), 1)
            self.assertIn("stopped_reason", value)


class TestLeakage(unittest.TestCase):
    def test_test_name_does_not_change_diagnosis(self):
        import os
        import tempfile

        from chaosmind.analysis.source import analyze_project
        from chaosmind.parsing.test_results import parse_test_output
        from chaosmind.domains.software_debugging.diagnosis import build_diagnosis

        def run(test_name):
            td = tempfile.mkdtemp()
            with open(os.path.join(td, "a.py"), "w") as f:
                f.write("def alpha(x):\n    return x + 1\n")
            with open(os.path.join(td, "test_a.py"), "w") as f:
                f.write(f"import a\n\ndef {test_name}():\n    assert a.alpha(1) == 3\n")
            sa = analyze_project(td, ["a.py"], ["test_a.py"])
            parsed = parse_test_output(
                f"test_a.py::{test_name} FAILED\ntest_a.py:4: AssertionError\n1 failed\n"
            )
            return build_diagnosis(td, sa, parsed)

        first = run("test_alpha")
        second = run("test_beta")
        self.assertEqual(
            [c["component"] for c in first["ranked"]],
            [c["component"] for c in second["ranked"]],
        )


class TestScoringConfig(unittest.TestCase):
    def test_weights_configurable(self):
        problem = DiagnosisProblem(name="demo", description="demo")
        ev = [Evidence("e1", "static", "static", "src", target="A",
                       strength="direct", supports=["A"], independence_key="src:A")]
        hyp = [Hypothesis("H-A", "issue at A", location="A",
                          supporting_evidence=["e1"])]
        weights = ScoringWeights(direct_evidence=10.0)
        result = EvidenceCenteredPipeline(problem, ev, hyp, scoring=weights).run()
        self.assertGreater(result.ranked_hypotheses[0].score, 9.0)


if __name__ == "__main__":
    unittest.main()