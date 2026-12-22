"""Tests for test output parser."""

import unittest

from chaosmind.parsing.test_results import parse_test_output


class TestParsing(unittest.TestCase):
    def test_pytest_pass_fail(self):
        out = "test_a.py::test_x PASSED\ntest_a.py::test_y FAILED\ntest_b.py::test_z PASSED\n================ 2 passed, 1 failed in 0.1s ================"
        r = parse_test_output(out)
        self.assertEqual(r.passed, 2)
        self.assertEqual(r.failed, 1)
        self.assertEqual(r.total, 3)

    def test_empty_output(self):
        r = parse_test_output("")
        self.assertFalse(r.parse_ok)
        self.assertTrue(r.crashed)

    def test_unittest_summary(self):
        out = "Ran 3 tests in 0.001s\n\nOK"
        r = parse_test_output(out)
        self.assertEqual(r.total, 3)
        self.assertEqual(r.passed, 3)

    def test_failure_traceback(self):
        out = ("FAILED test_calc.py::test_add - AssertionError: assert 1 == 2\n"
               "test_calc.py:5: AssertionError\n"
               "E   assert 1 == 2\n")
        r = parse_test_output(out)
        self.assertTrue(len(r.failures) >= 1)