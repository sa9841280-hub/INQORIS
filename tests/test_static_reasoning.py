"""Tests for generic static reasoning primitives."""

import os
import tempfile
import unittest

from chaosmind.analysis.static_reasoning import (
    DIRECT,
    HEURISTIC,
    INFERRED,
    StaticReasoningReport,
    analyze_tree,
    diagnose,
    rank_report,
    validate_engine_input,
)
from chaosmind.benchmarks.static_reasoning_eval import (
    fixture_hash,
    prepare,
    score,
)


def _program(td, text, name="logic.py"):
    os.makedirs(td, exist_ok=True)
    path = os.path.join(td, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return td


def _run(td, files=None):
    return analyze_tree(td, files or ["logic.py"])


class TestPrimitives(unittest.TestCase):
    def test_call_binding_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def scale(v, factor):\n    return v * factor\n\n\n"
                         "def apply(v):\n    return scale(v)\n")
            report = _run(td)
            evidence = [e for e in report.evidence
                        if e.evidence_type == "call_binding_mismatch"]
            self.assertEqual(len(evidence), 1)
            self.assertEqual(evidence[0].evidence_class, DIRECT)
            self.assertEqual(evidence[0].path, "logic.py")
            self.assertEqual(evidence[0].line_start, 6)
            self.assertEqual(evidence[0].function, "apply")

    def test_argument_swap_suspicion(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def blend(left, right):\n    return left + right\n\n\n"
                         "def apply(value):\n    left = value\n    right = value + 1\n"
                         "    return blend(right, left)\n")
            report = _run(td)
            evidence = [e for e in report.evidence
                        if e.evidence_type == "argument_swap_suspicion"]
            self.assertEqual(len(evidence), 1)
            self.assertEqual(evidence[0].evidence_class, HEURISTIC)
            self.assertEqual(evidence[0].function, "apply")
            self.assertIn("position 1", evidence[0].detail)

    def test_constant_condition(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def pick(v):\n    if 2 < 1:\n        return v\n    return v + 1\n")
            report = _run(td)
            evidence = [e for e in report.evidence
                        if e.evidence_type == "constant_condition"]
            self.assertEqual(len(evidence), 1)
            self.assertEqual(evidence[0].line_start, 2)
            self.assertEqual(evidence[0].evidence_class, DIRECT)
            self.assertIn("False", evidence[0].detail)

    def test_constant_expression_error(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def total():\n    return 1 + '2'\n")
            report = _run(td)
            evidence = [e for e in report.evidence
                        if e.evidence_type == "constant_expression_error"]
            self.assertEqual(len(evidence), 1)
            self.assertIn("TypeError", evidence[0].detail)

    def test_unreachable_statement(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def calc(v):\n    return v\n    v = v + 1\n")
            report = _run(td)
            evidence = [e for e in report.evidence
                        if e.evidence_type == "unreachable_statement"]
            self.assertEqual(len(evidence), 1)
            self.assertEqual(evidence[0].line_start, 3)

    def test_missing_return_path(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def rate(v):\n    if v > 0:\n        return v * 2\n")
            report = _run(td)
            evidence = [e for e in report.evidence
                        if e.evidence_type == "missing_return_path"]
            self.assertEqual(len(evidence), 1)
            self.assertEqual(evidence[0].evidence_class, HEURISTIC)

    def test_return_type_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def pick(flag):\n    if flag:\n        return 1\n"
                         "    return 'x'\n")
            report = _run(td)
            evidence = [e for e in report.evidence
                        if e.evidence_type == "return_type_conflict"]
            self.assertEqual(len(evidence), 1)
            self.assertEqual(evidence[0].evidence_class, HEURISTIC)

    def test_reassignment_type_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def run():\n    x = 1\n    x = 'one'\n    return x\n")
            report = _run(td)
            evidence = [e for e in report.evidence
                        if e.evidence_type == "reassignment_type_conflict"]
            self.assertEqual(len(evidence), 1)
            self.assertEqual(evidence[0].line_start, 3)
            self.assertIn("line 2", evidence[0].detail)

    def test_self_comparison_and_operation(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def check(v):\n    if v == v:\n        return v - v\n"
                         "    return 0\n")
            report = _run(td)
            types = {e.evidence_type for e in report.evidence}
            self.assertIn("self_comparison", types)
            self.assertIn("self_operation", types)

    def test_duplicate_branch(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def route(flag):\n    if flag:\n        return 1\n"
                         "    else:\n        return 1\n")
            report = _run(td)
            evidence = [e for e in report.evidence
                        if e.evidence_type == "duplicate_branch"]
            self.assertEqual(len(evidence), 1)

    def test_clean_program_abstains(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def add(a, b):\n    return a + b\n\n\n"
                         "def apply(a, b):\n    return add(a, b)\n")
            report = _run(td)
            self.assertTrue(report.abstain)
            self.assertEqual(report.evidence, [])
            self.assertEqual(report.reason, "no static evidence found")

    def test_ambiguous_tie_abstains(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def one(v):\n    return v - v\n\n\n"
                         "def two(v):\n    return v - v\n")
            report = _run(td)
            self.assertTrue(report.abstain)
            self.assertIn("tied", report.reason)
            self.assertEqual(len(report.candidates), 2)


class TestEvidenceModel(unittest.TestCase):
    def test_provenance_fields_and_record(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def pick(v):\n    if 2 < 1:\n        return v\n")
            report = _run(td)
            item = report.evidence[0]
            for name in ("evidence_type", "path", "line_start", "line_end",
                         "function", "symbol", "relationship", "relevance",
                         "confidence", "evidence_class", "detail"):
                self.assertTrue(hasattr(item, name))
            record = item.to_record()
            self.assertEqual(record.file_path, "logic.py")
            self.assertEqual(record.line_range, (2, 2))
            self.assertEqual(record.source_type, "static_reasoning")
            self.assertTrue(record.direct)

    def test_duplicate_evidence_is_not_double_counted(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def check(v):\n    if v == v:\n        return v - v\n"
                         "    if v == v:\n        return v - v\n    return 0\n")
            report = _run(td)
            self.assertEqual(len(report.evidence), 4)
            self.assertAlmostEqual(report.candidates[0]["score"], 2.083333333,
                                   places=6)

    def test_deterministic_repeated_analysis(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def pick(v):\n    if 2 < 1:\n        return v\n")
            first = _run(td).to_dict()
            second = _run(td).to_dict()
            self.assertEqual(first, second)

    def test_malformed_syntax_does_not_crash(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def broken(:\n    return 1\n")
            report = _run(td)
            self.assertTrue(report.parse_errors)
            self.assertTrue(report.abstain)
            self.assertEqual(report.functions_analyzed, 0)

    def test_input_guard_rejects_ground_truth(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "x = 1\n")
            with self.assertRaises(ValueError):
                validate_engine_input({"case_id": "x", "snapshot_root": td,
                                       "source_files": ["logic.py"],
                                       "ground_truth": {"defect_file": "logic.py"}})
            with self.assertRaises(ValueError):
                validate_engine_input({"case_id": "x", "snapshot_root": td})

    def test_rank_report_explains_candidates(self):
        with tempfile.TemporaryDirectory() as td:
            _program(td, "def pick(v):\n    if 2 < 1:\n        return v\n")
            report = _run(td)
            candidate = report.candidates[0]
            self.assertEqual(candidate["file"], "logic.py")
            self.assertEqual(candidate["function"], "pick")
            self.assertIn("strongest class", candidate["explanation"])
            self.assertEqual(candidate["evidence"][0]["evidence_class"], DIRECT)
            self.assertEqual(report.file_ranking, ["logic.py"])


class TestEvaluationRules(unittest.TestCase):
    def test_prepare_separates_ground_truth(self):
        fixtures = os.path.join(os.path.dirname(__file__), "fixtures",
                                "static_reasoning", "dev")
        with tempfile.TemporaryDirectory() as td:
            prepared = prepare(fixtures, td)
            self.assertEqual(len(prepared["cases"]), 12)
            for item in prepared["cases"]:
                with open(item["engine_input"], encoding="utf-8") as handle:
                    payload = __import__("json").load(handle)
                self.assertEqual(set(payload),
                                 {"case_id", "snapshot_root", "source_files"})
                self.assertNotIn("ground", __import__("json").dumps(payload).lower())

    def test_fixture_hash_is_stable(self):
        fixtures = os.path.join(os.path.dirname(__file__), "fixtures",
                                "static_reasoning", "dev")
        self.assertEqual(fixture_hash(fixtures), fixture_hash(fixtures))

    def test_ground_truth_kind_is_validated(self):
        with tempfile.TemporaryDirectory() as td:
            fixtures = _program(os.path.join(td, "fixtures", "case_01"), "x = 1\n")
            os.makedirs(os.path.join(td, "fixtures", "case_01", "program"),
                        exist_ok=True)
            os.replace(os.path.join(fixtures, "logic.py"),
                       os.path.join(td, "fixtures", "case_01", "program", "logic.py"))
            gt = os.path.join(td, "gt.json")
            with open(gt, "w", encoding="utf-8") as handle:
                __import__("json").dump({"cases": [{"case_id": "case_01",
                                                    "kind": "wrong"}]}, handle)
            prepared = prepare(os.path.join(td, "fixtures"), os.path.join(td, "work"))
            prepared["fixture_sha256"] = "x"
            with self.assertRaises(ValueError):
                score(prepared, gt, "dev")


if __name__ == "__main__":
    unittest.main()
