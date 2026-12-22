"""Regression tests for security containment.

These tests cover the closed bypasses and unsafe defaults:

- direct Docker backend execution is refused;
- the backend is unavailable and unprivileged by default;
- the WSL root runtime is disabled and never mounts Windows drives;
- sandbox construction never runs isolation probes;
- unbound isolation reports never match;
- trust enforcement cannot be turned off;
- the CLI debug path refuses execution without a trust gate.
"""

import unittest
from unittest.mock import patch

from chaosmind.sandbox.base import (
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    SandboxConfig,
)
from chaosmind.sandbox.docker import DockerSandbox, _wsl_available
from chaosmind.sandbox.policy import (
    REQUIRED_CONTROLS,
    ExecutionPolicy,
    FailClosedSandbox,
    IsolationReport,
    isolation_cache_key,
)
from chaosmind.sandbox.registry import (
    get_privileged_sandbox,
    get_sandbox,
)
from chaosmind.sandbox.simulated import SimulatedSandbox


def _request(command=None):
    return ExecutionRequest(command=command or ["python", "--version"],
                            project_path=".")


class TestDockerDefaults(unittest.TestCase):
    def test_default_backend_is_unprivileged_and_unavailable(self):
        sb = DockerSandbox()
        self.assertFalse(sb.privileged_runtime)
        self.assertFalse(sb.available())
        self.assertEqual(sb.runtime, "none")

    def test_direct_run_is_refused_even_when_available(self):
        sb = DockerSandbox(privileged_runtime=True)
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "direct"
        with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
            res = sb.run(_request(), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", res.error or "")
        mock_run.assert_not_called()

    def test_wsl_runtime_is_disabled(self):
        self.assertEqual(_wsl_available(), (False, _wsl_available()[1]))
        self.assertFalse(_wsl_available()[0])
        self.assertIn("disabled", _wsl_available()[1])
        with patch("chaosmind.sandbox.docker.detect_docker",
                   return_value=(False, "no docker")):
            with patch("chaosmind.sandbox.docker._wsl_available",
                       return_value=(True, "fake wsl")) as wsl:
                sb = DockerSandbox(privileged_runtime=True)
                self.assertFalse(sb.available())
                self.assertEqual(sb.runtime, "none")
                wsl.assert_not_called()

    def test_wsl_mount_helper_removed(self):
        import chaosmind.sandbox.docker as docker_module
        self.assertFalse(hasattr(docker_module, "_ensure_wsl_mount"))

    def test_no_wsl_subprocess_helpers_in_docker_module(self):
        import pathlib
        import chaosmind.sandbox.docker as docker_module
        source = pathlib.Path(docker_module.__file__).read_text(encoding="utf-8")
        self.assertNotIn("wsl.exe", source)
        self.assertNotIn("drvfs", source)


class TestConstructionRunsNothing(unittest.TestCase):
    def test_get_sandbox_does_not_run_probes(self):
        with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
            sb = get_sandbox("docker")
        mock_run.assert_not_called()
        self.assertFalse(sb.backend.privileged_runtime)
        self.assertFalse(sb.available())
        self.assertFalse(sb.report.verified())

    def test_privileged_factory_is_unavailable_by_default(self):
        with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
            sb = get_privileged_sandbox("docker")
        mock_run.assert_not_called()
        self.assertTrue(sb.backend.privileged_runtime)
        self.assertFalse(sb.available())

    def test_get_verified_isolation_report_does_not_call_backend(self):
        from chaosmind.sandbox.policy import get_verified_isolation_report
        backend = SimulatedSandbox()
        backend.run = lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("probe must not run during construction"))
        report = get_verified_isolation_report(backend, ExecutionPolicy())
        self.assertFalse(report.verified())
        self.assertFalse(report.matches(backend, ExecutionPolicy()))


class TestTrustContainment(unittest.TestCase):
    def test_enforce_trust_false_is_rejected(self):
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        report = IsolationReport.from_controls(
            {name: (True, "ok") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        with self.assertRaises(ValueError):
            FailClosedSandbox(backend, report, policy, trust_gate=None,
                              enforce_trust=False)

    def test_unbound_report_is_unavailable(self):
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        report = IsolationReport.from_controls(
            {name: (True, "ok") for name in REQUIRED_CONTROLS})
        sb = FailClosedSandbox(backend, report, policy, trust_gate=None)
        res = sb.run(_request(), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

    def test_missing_gate_is_unavailable_even_with_verified_report(self):
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        report = IsolationReport.from_controls(
            {name: (True, "ok") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        sb = FailClosedSandbox(backend, report, policy, trust_gate=None)
        self.assertFalse(sb.available())
        res = sb.run(_request(), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("trust gate", res.error or "")

    def test_no_grant_is_not_consumed_and_execution_is_unavailable(self):
        from chaosmind.trust.authorization import AuthorizationGate
        calls = []

        class _Gate(AuthorizationGate):
            def __init__(self):
                super().__init__(None)

            def available(self):
                return True

            def consume(self, grant, fingerprint):
                calls.append(grant)

        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",),
                                 require_verified_isolation=False)
        report = IsolationReport.from_controls(
            {name: (True, "ok") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        sb = FailClosedSandbox(backend, report, policy, trust_gate=_Gate())
        res = sb.run(_request(), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", res.error or "")
        self.assertEqual(calls, [])


class TestCliDebugRefusal(unittest.TestCase):
    def test_debug_refuses_without_trust_store(self):
        import json
        import os
        import tempfile
        from argparse import Namespace
        from chaosmind import cli

        if os.environ.get("CHAOSMIND_TRUST_STORE"):
            self.skipTest("trust store set in environment")
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "src")
            os.makedirs(src)
            with open(os.path.join(src, "app.py"), "w", encoding="utf-8") as f:
                f.write("def add(a, b):\n    return a + b\n")
            out = os.path.join(d, "out")
            with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
                code = cli.cmd_debug(Namespace(project=d, out=out))
            mock_run.assert_not_called()
            self.assertEqual(code, 2)
            with open(os.path.join(out, "debug_report.json"),
                      encoding="utf-8") as f:
                report = json.load(f)
            self.assertEqual(report["status"], "trust_unavailable")
            self.assertFalse(report["executed"])


if __name__ == "__main__":
    unittest.main()
