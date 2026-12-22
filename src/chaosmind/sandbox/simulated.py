"""Simulated sandbox backend for testing the execution lifecycle.

Does not execute any code. Returns configured results. Clearly labeled simulated.
"""

from __future__ import annotations

import time

from .base import Sandbox, SandboxConfig, ExecutionRequest, ExecutionResult, ExecutionStatus


class SimulatedSandbox(Sandbox):
    """Concrete simulated backend.  Simulation status is read-only."""

    __slots__ = ("_result", "_available")

    def __init__(self, result: ExecutionResult = None, available: bool = True):
        self._result = result
        self._available = available

    @property
    def is_simulated(self) -> bool:
        # Read-only property: ordinary instance assignment raises
        # AttributeError and cannot turn a simulation into a real backend.
        return True

    def available(self) -> bool:
        return self._available

    def availability_reason(self) -> str:
        return "simulated backend" if self._available else "simulated unavailable"

    def run(self, request, config):
        if not self._available:
            return ExecutionResult(status=ExecutionStatus.UNAVAILABLE,
                                  error="simulated unavailable", backend="simulated",
                                  simulated=True)
        errs = config.validate()
        if errs:
            return ExecutionResult(status=ExecutionStatus.REJECTED,
                                  error="; ".join(errs), backend="simulated",
                                  simulated=True)
        if self._result is not None:
            r = self._result
            r.backend = "simulated"
            r.simulated = True
            return r
        # Default simulated response.  ``simulated=True`` prevents callers
        # from mistaking this for a real workload result.
        return ExecutionResult(status=ExecutionStatus.SUCCESS, exit_code=0,
                              stdout="OK", stderr="", duration_seconds=0.0,
                              backend="simulated", simulated=True)
