"""Sandbox execution abstraction."""

from .base import (SandboxConfig, ExecutionRequest, ExecutionResult,
                   ExecutionStatus, Sandbox)
from .docker import DockerSandbox, detect_docker
from .simulated import SimulatedSandbox
from .registry import get_sandbox, get_privileged_sandbox
from .policy import (ControlEvidence, ExecutionPolicy, FailClosedSandbox,
                     IsolationReport, REQUIRED_CONTROLS)

__all__ = ["SandboxConfig", "ExecutionRequest", "ExecutionResult",
           "ExecutionStatus", "Sandbox", "DockerSandbox", "detect_docker",
           "get_sandbox", "get_privileged_sandbox", "ControlEvidence", "ExecutionPolicy",
           "FailClosedSandbox", "IsolationReport", "REQUIRED_CONTROLS"]