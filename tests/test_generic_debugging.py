"""Tests for generic debugging execution lifecycle."""

import os
import unittest

from chaosmind.sandbox.base import ExecutionResult, ExecutionStatus, SandboxConfig
from chaosmind.sandbox.simulated import SimulatedSandbox
from chaosmind.domains.software_debugging.generic import GenericDebuggingDomain

BASE = os.path.join(os.path.dirname(__file__), "test_projects", "flat")


class TestGenericDebugging(unittest.TestCase):
    def test_ingestion(self):
        d = GenericDebuggingDomain(BASE, sandbox=SimulatedSandbox(),
                                   allow_simulation=True)
        self.assertTrue(d.project.supported)
        self.assertGreater(len(d.project.source_files), 0)
        self.assertTrue(d.is_simulation_only)
        self.assertFalse(d.execution_available)

    def test_sandbox_unavailable_fail_closed(self):
        from chaosmind.sandbox.simulated import SimulatedSandbox
        d = GenericDebuggingDomain(BASE, sandbox=SimulatedSandbox(available=False),
                                   allow_simulation=True)
        res = d.run_tests(["python", "-m", "pytest"])
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

    def test_reject_bad_command(self):
        d = GenericDebuggingDomain(BASE, sandbox=SimulatedSandbox(),
                                   allow_simulation=True)
        res = d.run_tests("python -m pytest")
        self.assertEqual(res.status, ExecutionStatus.REJECTED)

    def test_successful_run(self):
        sim = SimulatedSandbox(ExecutionResult(status=ExecutionStatus.SUCCESS,
                                             exit_code=0, stdout="1 passed",
                                             stderr="", duration_seconds=0.1))
        d = GenericDebuggingDomain(BASE, sandbox=sim, allow_simulation=True)
        res = d.run_tests(["python", "-m", "pytest"])
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertTrue(res.simulated)
        summary = d.analyze_execution(res)
        self.assertTrue(summary["simulated"])
        self.assertFalse(summary["passed"])

    def test_simulation_requires_explicit_opt_in(self):
        with self.assertRaises(ValueError):
            GenericDebuggingDomain(BASE, sandbox=SimulatedSandbox(),
                                   trusted_sandbox=True)

    def test_failed_run(self):
        sim = SimulatedSandbox(ExecutionResult(status=ExecutionStatus.FAILED,
                                             exit_code=1, stdout="", stderr="error",
                                             duration_seconds=0.1))
        d = GenericDebuggingDomain(BASE, sandbox=sim, allow_simulation=True)
        res = d.run_tests(["python", "-m", "pytest"])
        self.assertEqual(res.status, ExecutionStatus.FAILED)
        self.assertTrue(res.simulated)
        summary = d.analyze_execution(res)
        self.assertFalse(summary["passed"])

    def test_timeout_config(self):
        cfg = SandboxConfig(timeout_seconds=0)
        d = GenericDebuggingDomain(BASE, sandbox=SimulatedSandbox(),
                                   allow_simulation=True)
        res = d.run_tests(["python", "-m", "pytest"], config=cfg)
        self.assertEqual(res.status, ExecutionStatus.REJECTED)