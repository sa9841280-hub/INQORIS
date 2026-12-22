import unittest

from chaosmind.core.diagnosis import (
    DiagnosisProblem,
    Evidence,
    Hypothesis,
    Observation,
    OutcomeType,
    EvidenceCenteredPipeline,
)


def _problem():
    return DiagnosisProblem(
        name="demo",
        description="demo problem",
        observations=[Observation("o1", "symptom", "failure")],
    )


class TestPhase7Pipeline(unittest.TestCase):
    def test_supported_diagnosis(self):
        problem = _problem()
        ev = [Evidence("e1", "static", "static", "src", target="A",
                       strength="direct", supports=["A"],
                       independence_key="src:A")]
        hyp = [Hypothesis("H-A", "issue at A", location="A",
                          supporting_evidence=["e1"],
                          observed_symptoms=["o1"])]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        self.assertEqual(result.outcome, OutcomeType.SUPPORTED)
        self.assertEqual(result.ranked_hypotheses[0].hypothesis_id, "H-A")

    def test_competing_explanations(self):
        problem = _problem()
        ev = [
            Evidence("e1", "static", "static", "src", target="A",
                     strength="inferred", supports=["A"], independence_key="src:A"),
            Evidence("e2", "static", "static", "src", target="B",
                     strength="inferred", supports=["B"], independence_key="src:B"),
        ]
        hyp = [
            Hypothesis("H-A", "issue at A", location="A",
                       supporting_evidence=["e1"], observed_symptoms=["o1"]),
            Hypothesis("H-B", "issue at B", location="B",
                       supporting_evidence=["e2"], observed_symptoms=["o1"]),
        ]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        self.assertEqual(result.outcome, OutcomeType.MULTIPLE)

    def test_contradictory_evidence(self):
        problem = _problem()
        ev = [Evidence("e1", "static", "static", "src", target="A",
                       strength="direct", supports=["A"], contradicts=["A"],
                       independence_key="src:A")]
        hyp = [Hypothesis("H-A", "issue at A", location="A",
                          supporting_evidence=["e1"],
                          contradicting_evidence=["e1"],
                          observed_symptoms=["o1"])]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        self.assertIn(result.outcome, (OutcomeType.PLAUSIBLE, OutcomeType.MULTIPLE))

    def test_duplicate_evidence_does_not_inflate(self):
        problem = _problem()
        ev = [
            Evidence("e1", "static", "static", "src", target="A",
                     strength="direct", supports=["A"], independence_key="same"),
            Evidence("e2", "static", "static", "src", target="A",
                     strength="direct", supports=["A"], independence_key="same"),
        ]
        hyp = [Hypothesis("H-A", "issue at A", location="A",
                          supporting_evidence=["e1", "e2"],
                          observed_symptoms=["o1"])]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        # One independent group, so score should be 3, not 6.
        self.assertAlmostEqual(result.ranked_hypotheses[0].score, 3.0 + 0.5)

    def test_missing_evidence(self):
        problem = _problem()
        ev = []
        hyp = [Hypothesis("H-A", "issue at A", location="A",
                          missing_evidence=["call site"],
                          observed_symptoms=["o1"])]
        result = EvidenceCenteredPipeline(problem, ev, hyp, ).run() if False else EvidenceCenteredPipeline(problem, ev, hyp).run()
        self.assertEqual(result.outcome, OutcomeType.INSUFFICIENT)

    def test_unresolved_cross_file(self):
        problem = _problem()
        ev = [Evidence("e1", "cross", "cross_file", "src", target="A",
                       strength="inferred", supports=["A"], unresolved=True,
                       independence_key="cross:A")]
        hyp = [Hypothesis("H-A", "issue at A", location="A",
                          supporting_evidence=["e1"], unresolved=True,
                          observed_symptoms=["o1"])]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        self.assertIn(result.outcome, (OutcomeType.PLAUSIBLE, OutcomeType.MULTIPLE, OutcomeType.INSUFFICIENT))

    def test_clean_project(self):
        problem = DiagnosisProblem(name="clean", description="clean")
        result = EvidenceCenteredPipeline(problem, [], []).run()
        self.assertEqual(result.outcome, OutcomeType.INSUFFICIENT)
        self.assertFalse(result.experiments)

    def test_ambiguous_project_recommends_experiment(self):
        problem = _problem()
        ev = [
            Evidence("e1", "static", "static", "src", target="A",
                     strength="inferred", supports=["A"], independence_key="src:A"),
            Evidence("e2", "static", "static", "src", target="B",
                     strength="inferred", supports=["B"], independence_key="src:B"),
        ]
        hyp = [
            Hypothesis("H-A", "issue at A", location="A",
                       supporting_evidence=["e1"], observed_symptoms=["o1"]),
            Hypothesis("H-B", "issue at B", location="B",
                       supporting_evidence=["e2"], observed_symptoms=["o1"]),
        ]
        result = EvidenceCenteredPipeline(problem, ev, hyp).run()
        self.assertTrue(result.experiments)
        self.assertTrue(any("inspect" in e.experiment_id for e in result.experiments))


if __name__ == "__main__":
    unittest.main()
