"""Tests for optional location evidence."""

import os
import tempfile
import unittest

from chaosmind.analysis.source import analyze_project
from chaosmind.domains.software_debugging.diagnosis import build_diagnosis
from chaosmind.evidence_v2.evidence import EvidenceRecord, Provenance
from chaosmind.parsing.test_results import TestFailure, TestResult


class TestEvidenceLocationFields(unittest.TestCase):
    def test_record_defaults_have_no_location(self):
        record = EvidenceRecord(source_type="static", origin="x", subject="t",
                                target="a.py::f", collection_method="x",
                                direct=True)
        self.assertIsNone(record.file_path)
        self.assertIsNone(record.line_number)
        self.assertIsNone(record.line_range)

    def test_record_keeps_location_and_provenance(self):
        record = EvidenceRecord(source_type="traceback", origin="traceback",
                                subject="t", target="a.py::f",
                                collection_method="traceback_parse",
                                direct=True, file_path="a.py", line_number=4,
                                line_range=(3, 6))
        self.assertEqual(record.file_path, "a.py")
        self.assertEqual(record.line_number, 4)
        self.assertEqual(record.line_range, (3, 6))
        self.assertIsInstance(record.provenance(), Provenance)


class TestTracebackLocations(unittest.TestCase):
    def test_traceback_hit_carries_line_and_range(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "pkg"))
            source = os.path.join(td, "pkg", "mod.py")
            with open(source, "w", encoding="utf-8") as handle:
                handle.write("def run(value):\n"
                             "    result = value + 1\n"
                             "    return result\n")
            analysis = analyze_project(td, ["pkg/mod.py"], [])
            result = TestResult(framework="pytest", total=1, failed=1, failures=[
                TestFailure(test_name="tests/test_mod.py::test_run",
                            file_path=source, line_number=2,
                            function_name="run")])
            diag = build_diagnosis(td, analysis, result)
            self.assertEqual(len(diag["traceback_hits"]), 1)
            hit = diag["traceback_hits"][0]
            self.assertEqual(hit["file"], "pkg/mod.py")
            self.assertEqual(hit["line"], 2)
            self.assertEqual(hit["line_range"], [1, 3])
            self.assertEqual(hit["component"], "pkg/mod.py::run")


if __name__ == "__main__":
    unittest.main()
