"""Tests for fail-closed sandbox composition.

Policy tests use a test-only gate subclass so the policy checks can be
observed.  Execution is disabled, so a fully authorized request still returns
UNAVAILABLE and never reaches the backend.
"""

import unittest
from dataclasses import replace

from chaosmind.sandbox.base import (
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    SandboxConfig,
)
from chaosmind.sandbox.policy import (
    REQUIRED_CONTROLS,
    ExecutionPolicy,
    FailClosedSandbox,
    IsolationReport,
    isolation_cache_key,
)
from chaosmind.sandbox.simulated import SimulatedSandbox
from chaosmind.trust.authorization import AuthorizationGate


class _AllowGate(AuthorizationGate):
    """Test-only gate subclass.  It records calls and accepts one request."""

    def __init__(self):
        super().__init__(None)
        self.calls = 0

    def available(self):
        return True

    def consume(self, grant, fingerprint):
        self.calls += 1


def _complete_report(verified=True, backend=None, policy=None, **overrides):
    controls = {name: (verified, "probe passed") for name in REQUIRED_CONTROLS}
    controls.update(overrides)
    key = isolation_cache_key(backend, policy) if backend is not None else ""
    return IsolationReport.from_controls(controls, config_key=key)


def _request(command=None):
    return ExecutionRequest(command=command or ["python", "-m", "pytest"],
                            project_path=".")


class _CountingSandbox(SimulatedSandbox):
    def __init__(self, result=None):
        super().__init__(result=result)
        self.calls = 0

    def run(self, request, config):
        self.calls += 1
        return super().run(request, config)


def _sandbox(backend, policy, report=None, gate=None, verified=True):
    if report is None:
        report = _complete_report(verified=verified, backend=backend, policy=policy)
    if gate is None:
        gate = _AllowGate()
    if verified:
        # Manually built reports are never verified.  Policy tests opt out of
        # the isolation check so the command/config policy can be exercised.
        policy = replace(policy, require_verified_isolation=False)
    return FailClosedSandbox(backend, report, policy, trust_gate=gate)


class TestIsolationReport(unittest.TestCase):
    def test_missing_control_is_unverified(self):
        report = IsolationReport.from_controls(
            {name: (True, "") for name in REQUIRED_CONTROLS[:-1]})
        self.assertFalse(report.verified())
        self.assertEqual(report.unverified_controls(), [REQUIRED_CONTROLS[-1]])

    def test_false_control_is_unverified(self):
        policy = ExecutionPolicy(allowed_commands=("python",))
        backend = _CountingSandbox()
        report = _complete_report(backend=backend, policy=policy,
                                  memory_limit=(False, "not enforced"))
        self.assertFalse(report.verified())
        self.assertIn("memory_limit", report.unverified_controls())

    def test_complete_report_from_controls_is_still_unverified(self):
        report = _complete_report()
        self.assertFalse(report.verified())
        self.assertFalse(report.to_dict()["verified"])

    def test_unbound_report_never_matches(self):
        policy = ExecutionPolicy(allowed_commands=("python",))
        backend = _CountingSandbox()
        self.assertFalse(_complete_report().matches(backend, policy))


class TestFailClosedSandbox(unittest.TestCase):
    def test_unverified_report_is_unavailable_and_never_calls_backend(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        sandbox = _sandbox(backend, policy, verified=False)
        self.assertFalse(sandbox.available())
        result = sandbox.run(_request(), SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.UNAVAILABLE)
        self.assertEqual(backend.calls, 0)

    def test_backend_unavailable_is_unavailable(self):
        backend = _CountingSandbox()
        backend._available = False
        policy = ExecutionPolicy(allowed_commands=("python",))
        sandbox = _sandbox(backend, policy)
        result = sandbox.run(_request(), SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("unavailable", result.error or "")

    def test_authorized_request_is_still_refused(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        gate = _AllowGate()
        sandbox = _sandbox(backend, policy, gate=gate)
        result = sandbox.run(_request(), SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", result.error or "")
        self.assertEqual(backend.calls, 0)
        self.assertEqual(gate.calls, 0)

    def test_missing_trust_gate_is_unavailable(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        report = _complete_report(backend=backend, policy=policy)
        sandbox = FailClosedSandbox(backend, report, policy, trust_gate=None)
        self.assertFalse(sandbox.available())
        result = sandbox.run(_request(), SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.UNAVAILABLE)
        self.assertEqual(backend.calls, 0)

    def test_trust_enforcement_cannot_be_disabled(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        with self.assertRaises(ValueError):
            FailClosedSandbox(backend, _complete_report(
                backend=backend, policy=policy), policy,
                trust_gate=_AllowGate(), enforce_trust=False)

    def test_duck_typed_gate_is_rejected(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))

        class FakeGate:
            def available(self):
                return True

            def consume(self, grant, fingerprint):
                return None

        with self.assertRaises(TypeError):
            FailClosedSandbox(backend, _complete_report(
                backend=backend, policy=policy), policy,
                trust_gate=FakeGate())

    def test_command_not_in_allowlist_is_rejected(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("pytest",))
        sandbox = _sandbox(backend, policy)
        result = sandbox.run(_request(), SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.REJECTED)
        self.assertEqual(backend.calls, 0)

    def test_empty_allowlist_denies_everything(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy()
        sandbox = _sandbox(backend, policy)
        result = sandbox.run(_request(), SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.REJECTED)
        self.assertEqual(backend.calls, 0)

    def test_shell_metacharacters_are_rejected(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        sandbox = _sandbox(backend, policy)
        result = sandbox.run(_request(["python", "-c", "print(1); import os"]),
                             SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.REJECTED)
        self.assertEqual(backend.calls, 0)

    def test_shell_executable_is_rejected(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("bash",))
        sandbox = _sandbox(backend, policy)
        result = sandbox.run(_request(["bash", "run.sh"]), SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.REJECTED)

    def test_network_or_writable_input_config_is_rejected(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        sandbox = _sandbox(backend, policy)
        result = sandbox.run(_request(), SandboxConfig(network_disabled=False))
        self.assertEqual(result.status, ExecutionStatus.REJECTED)
        result = sandbox.run(_request(), SandboxConfig(read_only_project=False))
        self.assertEqual(result.status, ExecutionStatus.REJECTED)
        self.assertEqual(backend.calls, 0)

    def test_backend_status_never_reaches_caller(self):
        policy = ExecutionPolicy(allowed_commands=("python",))
        for status in (ExecutionStatus.TIMEOUT, ExecutionStatus.FAILED,
                       ExecutionStatus.SUCCESS):
            backend = _CountingSandbox(result=ExecutionResult(status=status))
            sandbox = _sandbox(backend, policy)
            result = sandbox.run(_request(), SandboxConfig())
            self.assertEqual(result.status, ExecutionStatus.UNAVAILABLE)
            self.assertEqual(backend.calls, 0)

    def test_environment_limit(self):
        backend = _CountingSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",), max_env_keys=1)
        sandbox = _sandbox(backend, policy)
        request = _request()
        request.env = {"A": "1", "B": "2"}
        result = sandbox.run(request, SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.REJECTED)
        self.assertEqual(backend.calls, 0)


if __name__ == "__main__":
    unittest.main()
