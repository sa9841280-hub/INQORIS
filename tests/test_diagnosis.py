"""Dynamic blind diagnosis tests using repository-owned fixture execution.

These tests import and execute fixtures under ``tests/benchmarks`` and one
invoke ``pytest`` in a temporary directory.  They are the explicit dynamic
fixture test category and are skipped unless
``CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1`` is set.
"""

import os
import unittest

from chaosmind.parsing.test_results import parse_test_output
from chaosmind.analysis.source import analyze_project
from chaosmind.domains.software_debugging.diagnosis import build_diagnosis
from tests.benchmark_harness import run_fixture
from tests.ground_truth import GROUND_TRUTH

BASE = os.path.join(os.path.dirname(__file__), "benchmarks")


DYNAMIC_FIXTURE_OPT_IN = (
    os.environ.get("CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS") == "1")


@unittest.skipUnless(
    DYNAMIC_FIXTURE_OPT_IN,
    "dynamic fixture execution requires CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1")
class TestDiagnosisBlind(unittest.TestCase):
    dynamic_fixture_execution = True
    executes_target_fixture_code = True
    subprocess_purpose = "pytest on a temporary clean fixture"

    def _diagnose(self, proj):
        root = os.path.join(BASE, proj)
        src = []; tests = []
        for dp, _, fs in os.walk(root):
            for f in fs:
                if f.endswith(".py"):
                    rel = os.path.relpath(os.path.join(dp, f), root)
                    (tests if f.startswith("test_") else src).append(rel)
        output = run_fixture(root)
        parsed = parse_test_output(output)
        sa = analyze_project(root, src, tests)
        diag = build_diagnosis(root, sa, parsed)
        return diag, parsed, output

    def test_arith_top1(self):
        diag, parsed, out = self._diagnose("arith")
        gt_file, gt_func = GROUND_TRUTH["arith"]
        self.assertGreater(parsed.failed, 0)
        top = diag["ranked"][0]["component"] if diag["ranked"] else None
        self.assertIsNotNone(top)
        self.assertIn(gt_file, top)
        # record for audit
        self._last = (diag, parsed, out)

    def test_boundary_top1(self):
        diag, parsed, out = self._diagnose("boundary")
        gt_file, gt_func = GROUND_TRUTH["boundary"]
        self.assertGreater(parsed.failed, 0)
        top = diag["ranked"][0]["component"] if diag["ranked"] else None
        self.assertIsNotNone(top)
        self.assertIn(gt_file, top)

    def test_collection_top1(self):
        diag, parsed, out = self._diagnose("collection")
        gt_file, gt_func = GROUND_TRUTH["collection"]
        self.assertGreater(parsed.failed, 0)
        top = diag["ranked"][0]["component"] if diag["ranked"] else None
        self.assertIsNotNone(top)
        self.assertIn(gt_file, top)

    def test_exception_top1(self):
        diag, parsed, out = self._diagnose("exception")
        gt_file, gt_func = GROUND_TRUTH["exception"]
        self.assertGreater(parsed.failed, 0)
        top = diag["ranked"][0]["component"] if diag["ranked"] else None
        self.assertIsNotNone(top)
        self.assertIn(gt_file, top)

    def test_clean_project_abstains(self):
        # create a clean project on the fly? Use a temp dir with passing tests
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(td, exist_ok=True)
            with open(os.path.join(td, "ok.py"), "w") as f:
                f.write("def add(a,b): return a+b\n")
            with open(os.path.join(td, "test_ok.py"), "w") as f:
                f.write("import ok\ndef test_add(): assert ok.add(1,2)==3\n")
            # run via subprocess manually (not harness, outside allowed root)
            import subprocess, sys
            proc = subprocess.run([sys.executable, "-m", "pytest", "-q"],
                                  cwd=td, capture_output=True, text=True, timeout=60)
            output = (proc.stdout or "") + "\n" + (proc.stderr or "")
            src = ["ok.py"]; tests = ["test_ok.py"]
            from chaosmind.analysis.source import analyze_project
            sa = analyze_project(td, src, tests)
            parsed = parse_test_output(output)
            diag = build_diagnosis(td, sa, parsed)
            self.assertEqual(parsed.failed, 0)
            self.assertTrue(diag["abstain"])

    def test_clean1_abstains(self):
        diag, parsed, out = self._diagnose("clean1")
        self.assertEqual(parsed.failed, 0)
        self.assertTrue(diag["abstain"])

    def test_clean2_abstains(self):
        diag, parsed, out = self._diagnose("clean2")
        self.assertEqual(parsed.failed, 0)
        self.assertTrue(diag["abstain"])

    def test_multi_has_failures(self):
        diag, parsed, out = self._diagnose("multi")
        self.assertGreater(parsed.failed, 0)
        self.assertFalse(diag["abstain"])

    def test_statebug_top1(self):
        diag, parsed, out = self._diagnose("statebug")
        top = diag["ranked"][0]["component"] if diag["ranked"] else None
        self.assertIsNotNone(top)
        # Test-name hints are disabled, so the diagnosis may tie; it must not
        # depend on the test name.
        self.assertIn(top, ("state.py::add", "state.py::clear"))

    def test_indirect_top1(self):
        diag, parsed, out = self._diagnose("indirect")
        gt_file, gt_func = GROUND_TRUTH["indirect"]
        top = diag["ranked"][0]["component"]
        self.assertIn(gt_file, top)
        self.assertIn(gt_func, top)

    def test_shared_top1(self):
        diag, parsed, out = self._diagnose("shared")
        gt_file, gt_func = GROUND_TRUTH["shared"]
        top = diag["ranked"][0]["component"]
        self.assertIn(gt_file, top)
        self.assertIn(gt_func, top)

    def test_misnamed_top1(self):
        diag, parsed, out = self._diagnose("misnamed")
        gt_file, gt_func = GROUND_TRUTH["misnamed"]
        top = diag["ranked"][0]["component"]
        self.assertIn(gt_file, top)
        self.assertIn(gt_func, top)

    def test_generic_top1(self):
        diag, parsed, out = self._diagnose("generic")
        gt_file, gt_func = GROUND_TRUTH["generic"]
        top = diag["ranked"][0]["component"]
        self.assertIn(gt_file, top)
        self.assertIn(gt_func, top)

    def test_passing_top1(self):
        diag, parsed, out = self._diagnose("passing")
        gt_file, gt_func = GROUND_TRUTH["passing"]
        top = diag["ranked"][0]["component"]
        self.assertIn(gt_file, top)
        self.assertIn(gt_func, top)

    def test_unrelated_top1(self):
        diag, parsed, out = self._diagnose("unrelated")
        gt_file, gt_func = GROUND_TRUTH["unrelated"]
        top = diag["ranked"][0]["component"]
        self.assertIn(gt_file, top)
        self.assertIn(gt_func, top)

    def test_nodefect_abstains(self):
        diag, parsed, out = self._diagnose("nodefect")
        self.assertEqual(parsed.failed, 0)
        self.assertTrue(diag["abstain"])

    def test_state_clean_abstains(self):
        diag, parsed, out = self._diagnose("state")
        self.assertEqual(parsed.failed, 0)
        self.assertTrue(diag["abstain"])

    def test_insufficient_abstains(self):
        diag, parsed, out = self._diagnose("insufficient")
        self.assertTrue(diag["abstain"])
