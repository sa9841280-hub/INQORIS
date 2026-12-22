"""Sandbox execution abstraction.

External workload execution is disabled.  There is no in-process execution
ticket: an importable Python object is not a security boundary.  A future
execution design must use a boundary enforced outside the untrusted process.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class ExecutionStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    TIMEOUT = "timeout"
    UNAVAILABLE = "unavailable"
    REJECTED = "rejected"
    ERROR = "error"


@dataclass
class SandboxConfig:
    image: str = ""
    network_disabled: bool = True
    read_only_rootfs: bool = True
    read_only_project: bool = True
    non_root: bool = True
    drop_capabilities: bool = True
    no_new_privileges: bool = True
    cpu_limit: float = 1.0
    memory_limit_mb: int = 512
    pids_limit: int = 64
    timeout_seconds: int = 120
    tmpfs_size_mb: int = 64

    def validate(self) -> List[str]:
        errs = []
        if self.cpu_limit <= 0:
            errs.append("cpu_limit must be > 0")
        if self.memory_limit_mb <= 0:
            errs.append("memory_limit_mb must be > 0")
        if self.pids_limit <= 0:
            errs.append("pids_limit must be > 0")
        if self.timeout_seconds <= 0:
            errs.append("timeout_seconds must be > 0")
        return errs


@dataclass
class ExecutionRequest:
    command: List[str]
    project_path: str
    working_dir: str = "/project"
    env: dict = field(default_factory=dict)
    timeout_seconds: Optional[int] = None
    # Single-use grant from chaosmind.trust.authorization. It is checked by
    # FailClosedSandbox, but no backend executes a workload in this version.
    authorization: Optional[object] = None


@dataclass
class ExecutionResult:
    status: ExecutionStatus
    exit_code: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    duration_seconds: float = 0.0
    error: Optional[str] = None
    backend: str = ""
    config: Optional[dict] = None
    simulated: bool = False


class Sandbox:
    def available(self) -> bool:
        raise NotImplementedError

    def availability_reason(self) -> str:
        raise NotImplementedError

    def run(self, request: ExecutionRequest, config: SandboxConfig) -> ExecutionResult:
        raise NotImplementedError
