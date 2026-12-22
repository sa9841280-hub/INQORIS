"""Leakage audit tests for the Phase 6.1 held-out benchmark."""

import os
import unittest

from chaosmind.domains.software_debugging.diagnosis import build_diagnosis

SRC_ROOT = os.path.join(os.path.dirname(__file__), "..", "src", "chaosmind")
FORBIDDEN_TERMS = [
    "holdout_ground_truth",
    "holdout_benchmarks",
    "holdout",
]


class TestLeakageAudit(unittest.TestCase):
    def test_source_does_not_reference_holdout_ground_truth(self):
        for dp, _, files in os.walk(SRC_ROOT):
            for name in files:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(dp, name)
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
                for term in FORBIDDEN_TERMS:
                    self.assertNotIn(term, text, msg=f"{term} found in {path}")

    def test_blind_mode_disables_test_name_hints(self):
        # Minimal empty diagnosis call is not practical; inspect the returned
        # mode flags using a tiny synthetic fixture through the public API.
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "a.py"), "w") as f:
                f.write("def alpha(x):\n    return x + 1\n")
            with open(os.path.join(td, "test_a.py"), "w") as f:
                f.write("import a\n\ndef test_alpha():\n    assert a.alpha(1) == 2\n")
            from chaosmind.analysis.source import analyze_project
            from chaosmind.parsing.test_results import parse_test_output
            sa = analyze_project(td, ["a.py"], ["test_a.py"])
            parsed = parse_test_output("test_a.py::test_alpha FAILED\ntest_a.py:2: AssertionError\n1 failed\n")
            diag = build_diagnosis(td, sa, parsed, blind_mode=True)
            self.assertFalse(diag["modes"]["use_test_name_hints"])
            self.assertTrue(diag["modes"]["blind_mode"])


if __name__ == "__main__":
    unittest.main()
