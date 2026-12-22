"""Tests for tolerance consistency across the evidence pipeline."""

import math
import unittest

from chaosmind.core.evidence import (
    compare_candidates,
    detect_contradictions,
    uncertainty_report,
    verify_constraints,
)
from chaosmind.core.execution import EvaluationRecord
from chaosmind.core.explanation import final_explanation


def _rec(cid, feasible=True, violation=0.0, objective=1.0):
    return EvaluationRecord(
        candidate_id=cid,
        inputs={},
        outputs={"objective": objective},
        feasible=feasible,
        constraint_violations={"g": violation},
        cost=1.0,
        seed=1,
    )


class TestToleranceConsistency(unittest.TestCase):
    def test_invalid_tolerance_negative(self):
        r = _rec("a")
        with self.assertRaises(ValueError):
            verify_constraints(r, tolerance=-0.1)

    def test_invalid_tolerance_nan(self):
        r = _rec("a")
        with self.assertRaises(ValueError):
            verify_constraints(r, tolerance=float("nan"))

    def test_invalid_tolerance_inf(self):
        r = _rec("a")
        with self.assertRaises(ValueError):
            verify_constraints(r, tolerance=float("inf"))

    def test_invalid_tolerance_bool(self):
        r = _rec("a")
        with self.assertRaises(TypeError):
            verify_constraints(r, tolerance=True)

    def test_invalid_tolerance_str(self):
        r = _rec("a")
        with self.assertRaises(TypeError):
            verify_constraints(r, tolerance="0.1")

    def test_none_means_zero(self):
        r = _rec("a", violation=0.05)
        self.assertFalse(verify_constraints(r, tolerance=None))
        self.assertFalse(verify_constraints(r, tolerance=0.0))

    def test_within_tolerance_feasible(self):
        r = _rec("a", violation=0.05)
        self.assertTrue(verify_constraints(r, tolerance=0.1))

    def test_outside_tolerance_infeasible(self):
        r = _rec("a", violation=0.2)
        self.assertFalse(verify_constraints(r, tolerance=0.1))

    def test_boundary_exact_tolerance(self):
        r = _rec("a", violation=0.1)
        self.assertTrue(verify_constraints(r, tolerance=0.1))

    def test_ranking_and_contradictions_agree_within_tolerance(self):
        # feasible flag recorded True, small violation within tolerance
        r = _rec("a", feasible=True, violation=0.05, objective=1.0)
        ranked = compare_candidates([r], tolerance=0.1)
        contras = detect_contradictions([r], tolerance=0.1)
        self.assertEqual(ranked[0]["feasible"], True)
        self.assertEqual(contras, [])
        u = uncertainty_report([r], tolerance=0.1)
        self.assertEqual(u["n_feasible"], 1)

    def test_ranking_and_contradictions_agree_outside_tolerance(self):
        # feasible flag recorded True but violation outside tolerance => contradiction
        r = _rec("a", feasible=True, violation=0.5, objective=1.0)
        ranked = compare_candidates([r], tolerance=0.1)
        contras = detect_contradictions([r], tolerance=0.1)
        self.assertEqual(ranked[0]["feasible"], False)
        self.assertTrue(len(contras) >= 1)
        u = uncertainty_report([r], tolerance=0.1)
        self.assertEqual(u["n_feasible"], 0)

    def test_detect_contradictions_validates_tolerance(self):
        r = _rec("a")
        with self.assertRaises(ValueError):
            detect_contradictions([r], tolerance=-1.0)
        with self.assertRaises(ValueError):
            detect_contradictions([r], tolerance=float("nan"))

    def test_minimization_order(self):
        r1 = _rec("a", objective=2.0)
        r2 = _rec("b", objective=1.0)
        ranked = compare_candidates([r1, r2], direction="minimize", tolerance=0.0)
        self.assertEqual(ranked[0]["candidate_id"], "b")

    def test_maximization_order(self):
        r1 = _rec("a", objective=2.0)
        r2 = _rec("b", objective=1.0)
        ranked = compare_candidates([r1, r2], direction="maximize", tolerance=0.0)
        self.assertEqual(ranked[0]["candidate_id"], "a")

    def test_final_explanation_no_abstain_when_consistent(self):
        r1 = _rec("a", objective=1.0)
        r2 = _rec("b", objective=2.0)
        ranked = compare_candidates([r1, r2], direction="minimize", tolerance=0.0)
        res = final_explanation(ranked, [r1, r2], reference={"objective": 1.0},
                                tolerance=0.0, direction="minimize")
        self.assertFalse(res["abstain"])
        self.assertEqual(res["best"]["candidate_id"], "a")

    def test_reference_agreement_match_minimize(self):
        r1 = _rec("a", objective=1.0)
        u = uncertainty_report([r1], reference={"objective": 1.0}, tolerance=1e-9,
                               direction="minimize")
        self.assertEqual(u["reference_agreement"], "match")

    def test_reference_agreement_mismatch(self):
        r1 = _rec("a", objective=2.0)
        u = uncertainty_report([r1], reference={"objective": 1.0}, tolerance=1e-9,
                               direction="minimize")
        self.assertEqual(u["reference_agreement"], "mismatch")

    def test_reference_agreement_maximize(self):
        r1 = _rec("a", objective=5.0)
        r2 = _rec("b", objective=3.0)
        u = uncertainty_report([r1, r2], reference={"objective": 5.0},
                               tolerance=1e-9, direction="maximize")
        self.assertEqual(u["reference_agreement"], "match")

    def test_valid_candidate_not_rejected_by_inconsistent_tolerance(self):
        # A feasible candidate with zero violation should remain feasible at any
        # non-negative tolerance.
        r = _rec("a", feasible=True, violation=0.0, objective=1.0)
        for tol in (0.0, 1e-12, 0.1, 1.0):
            self.assertTrue(verify_constraints(r, tolerance=tol))
            ranked = compare_candidates([r], tolerance=tol)
            self.assertTrue(ranked[0]["feasible"])
            self.assertEqual(detect_contradictions([r], tolerance=tol), [])

    def test_recorded_infeasible_with_zero_violation_is_not_contradiction(self):
        # verify_constraints also returns False because r.feasible is False,
        # so the recorded flag and the constraint check agree.
        r = _rec("a", feasible=False, violation=0.0, objective=1.0)
        contras = detect_contradictions([r], tolerance=0.5)
        self.assertEqual(contras, [])


if __name__ == "__main__":
    unittest.main()
