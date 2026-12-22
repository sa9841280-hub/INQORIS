"""Adversarial reliability checks for the Phase 6.8 audit."""

import json
import os
import unittest

from chaosmind.analysis.cross_file import analyze_program
from chaosmind.analysis.static_reasoning import analyze_tree


ROOT = os.path.join(os.path.dirname(__file__), "fixtures", "adversarial", "suite")
GROUND_TRUTH = os.path.join(os.path.dirname(__file__), "fixtures",
                            "adversarial", "ground_truth", "suite.json")


def _files(case_id):
    program = os.path.join(ROOT, case_id, "program")
    result = []
    for directory, _, names in os.walk(program):
        for name in names:
            if name.endswith(".py"):
                result.append(os.path.relpath(
                    os.path.join(directory, name), program).replace(os.sep, "/"))
    return sorted(result), program


class TestAdversarialReliability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(GROUND_TRUTH, encoding="utf-8") as handle:
            cls.truth = {row["case_id"]: row for row in
                         json.load(handle)["cases"]}

    def test_clean_cases_have_no_direct_or_inferred_prediction(self):
        for case_id, truth in self.truth.items():
            if truth["kind"] != "clean":
                continue
            files, program = _files(case_id)
            report = analyze_program(program, files)
            if report.abstain:
                continue
            strongest = report.candidates[0]["strongest_class"]
            self.assertEqual(
                strongest, "heuristic",
                msg=f"{case_id}: clean program produced {strongest} evidence")

    def test_defect_cases_are_detected_and_localized(self):
        for case_id, truth in self.truth.items():
            if truth["kind"] != "defect":
                continue
            files, program = _files(case_id)
            report = analyze_program(program, files)
            self.assertFalse(report.abstain, msg=case_id)
            candidate = report.candidates[0]
            self.assertEqual(candidate["file"], truth["defect_file"],
                             msg=case_id)
            self.assertEqual(candidate["function"],
                             truth["defect_function"], msg=case_id)

    def test_ambiguous_cases_abstain(self):
        for case_id, truth in self.truth.items():
            if truth["kind"] != "ambiguous":
                continue
            files, program = _files(case_id)
            report = analyze_program(program, files)
            self.assertTrue(report.abstain, msg=case_id)

    def test_evidence_is_deduplicated(self):
        for case_id in list(self.truth)[:5]:
            files, program = _files(case_id)
            for report in (analyze_tree(program, files),
                           analyze_program(program, files)):
                ids = [item.evidence_id for item in report.evidence]
                self.assertEqual(len(ids), len(set(ids)), msg=case_id)

    def test_analysis_is_deterministic(self):
        for case_id in ("v01_defaults_variadic", "d05_cross_return_type",
                        "d18_reordered_names"):
            files, program = _files(case_id)
            first = analyze_program(program, files).to_dict()
            second = analyze_program(program, files).to_dict()
            self.assertEqual(first, second, msg=case_id)


if __name__ == "__main__":
    unittest.main()