"""Fail-closed sandbox composition.

External workload execution is disabled in this version.  The wrapper still
performs policy checks, but it never consumes an authorization grant and
never calls a backend execution method.  It always returns UNAVAILABLE when a
request passes policy checks.

Why: an in-process ticket or a Python-private object is not a security
boundary.  A future execution path must use a boundary enforced outside the
untrusted Python process (for example a separate privileged service with its
own authorization and isolation evidence).

Isolation verification is unsupported while execution is disabled.  A probe
that cannot run is never treated as proof of isolation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from chaosmind.trust.authorization import AuthorizationGate

from .base import (ExecutionRequest, ExecutionResult, ExecutionStatus,
                   Sandbox, SandboxConfig)
from .command import validate_command


REQUIRED_CONTROLS: Tuple[str, ...] = (
    "network_isolation",
    "filesystem_isolation",
    "read_only_input",
    "separate_writable_tmp",
    "cpu_limit",
    "memory_limit",
    "process_limit",
    "timeout",
    "capability_restriction",
    "host_fs_hidden",
    "no_host_fallback",
)

EXECUTION_DISABLED_REASON = (
    "execution disabled: no independently enforced isolation boundary exists")


@dataclass(frozen=True)
class ControlEvidence:
    verified: bool
    evidence: str = ""


@dataclass(frozen=True)
class IsolationReport:
    """Diagnostic report only.  No public construction can verify isolation."""

    controls: Dict[str, ControlEvidence] = field(default_factory=dict)
    config_key: str = ""
    _authority_verified: bool = field(default=False, init=False)

    def matches(self, backend, policy) -> bool:
        """A manually constructed report never matches."""
        if not self._authority_verified:
            return False
        if not self.config_key:
            return False
        return self.config_key == isolation_cache_key(backend, policy)

    @classmethod
    def from_controls(cls, controls: Dict[str, Tuple[bool, str]],
                      config_key: str = "") -> "IsolationReport":
        evidence = {name: ControlEvidence(bool(pair[0]), str(pair[1]))
                    for name, pair in controls.items()}
        # Always unverified: no independent isolation authority exists.
        return cls(controls=evidence, config_key=config_key)

    def unverified_controls(self) -> List[str]:
        return sorted(name for name in REQUIRED_CONTROLS
                      if name not in self.controls or not self.controls[name].verified)

    def verified(self) -> bool:
        return False

    def to_dict(self) -> Dict[str, object]:
        return {
            "required": list(REQUIRED_CONTROLS),
            "verified": self.verified(),
            "unverified": self.unverified_controls(),
            "controls": {name: {"verified": value.verified,
                                "evidence": value.evidence}
                         for name, value in sorted(self.controls.items())},
        }


@dataclass(frozen=True)
class ExecutionPolicy:
    allowed_commands: Tuple[str, ...] = ()
    require_verified_isolation: bool = True
    max_env_keys: int = 16

    def command_allowed(self, command: List[str]) -> bool:
        if not command or not isinstance(command[0], str):
            return False
        return command[0] in self.allowed_commands


class FailClosedSandbox(Sandbox):
    """Check policy, then refuse execution without consuming a grant.

    A caller-supplied gate must be an ``AuthorizationGate``.  This rejects
    accidental duck-typed gates.  It is not a defence against malicious code
    in the same process, which can subclass the gate or call internals.
    """

    def __init__(self, backend: Sandbox, report: IsolationReport,
                 policy: ExecutionPolicy, trust_gate=None,
                 enforce_trust: bool = True):
        if enforce_trust is not True:
            raise ValueError(
                "trust enforcement cannot be disabled; pass a trust_gate "
                "or accept that execution is refused")
        if trust_gate is not None and not isinstance(trust_gate, AuthorizationGate):
            raise TypeError(
                "trust_gate must be an AuthorizationGate or None; "
                "duck-typed gates are not accepted")
        self.backend = backend
        self.report = report
        self.policy = policy
        self.trust_gate = trust_gate
        # Kept as a readable attribute only.  There is no disabled state.
        self.enforce_trust = True

    def trust_available(self) -> bool:
        """True only when a usable trust gate is configured."""
        return bool(self.trust_gate is not None
                    and self.trust_gate.available())

    def available(self) -> bool:
        # Execution is disabled, so no sandbox is available for workloads.
        return False

    def availability_reason(self) -> str:
        reasons = [EXECUTION_DISABLED_REASON]
        if self.policy.require_verified_isolation and not self.report.verified():
            reasons.append("isolation controls unverified: "
                           + ", ".join(self.report.unverified_controls()))
        elif self.policy.require_verified_isolation and not self.report.matches(
                self.backend, self.policy):
            reasons.append("isolation report is not bound to this backend and policy")
        if not self.trust_available():
            reasons.append("trust gate is not configured")
        if not self.backend.available():
            reasons.append(self.backend.availability_reason())
        return "; ".join(reasons)

    def run(self, request: ExecutionRequest,
            config: SandboxConfig) -> ExecutionResult:
        # Policy checks run first, so a rejected request never reaches a gate
        # or a backend.  No grant is consumed because execution is disabled.
        errs = validate_command(request.command)
        if errs:
            return ExecutionResult(status=ExecutionStatus.REJECTED,
                                   error="; ".join(errs), backend="fail-closed")
        if not self.policy.command_allowed(request.command):
            return ExecutionResult(
                status=ExecutionStatus.REJECTED,
                error="command not in allowlist: %s" % request.command[0],
                backend="fail-closed")
        if len(request.env) > self.policy.max_env_keys:
            return ExecutionResult(status=ExecutionStatus.REJECTED,
                                   error="too many environment variables",
                                   backend="fail-closed")
        cfg_errs = config.validate()
        if cfg_errs:
            return ExecutionResult(status=ExecutionStatus.REJECTED,
                                   error="; ".join(cfg_errs), backend="fail-closed")
        if not config.network_disabled:
            return ExecutionResult(status=ExecutionStatus.REJECTED,
                                   error="network must be disabled",
                                   backend="fail-closed")
        if not config.read_only_project:
            return ExecutionResult(status=ExecutionStatus.REJECTED,
                                   error="read-only project input required",
                                   backend="fail-closed")
        if self.trust_gate is None:
            return ExecutionResult(
                status=ExecutionStatus.UNAVAILABLE,
                error="sandbox unavailable: trust gate is not configured",
                backend="fail-closed")
        if self.policy.require_verified_isolation:
            if not self.report.verified():
                if self.report.config_key and not self.report.matches(
                        self.backend, self.policy):
                    error = "sandbox unavailable: stale or unbound isolation report"
                else:
                    error = ("sandbox unavailable: isolation not verified ("
                             + ", ".join(self.report.unverified_controls())
                             + ")")
                return ExecutionResult(
                    status=ExecutionStatus.UNAVAILABLE, error=error,
                    backend="fail-closed")
            if not self.report.matches(self.backend, self.policy):
                return ExecutionResult(
                    status=ExecutionStatus.UNAVAILABLE,
                    error="sandbox unavailable: stale or unbound isolation report",
                    backend="fail-closed")
        if not self.backend.available():
            return ExecutionResult(
                status=ExecutionStatus.UNAVAILABLE,
                error="sandbox unavailable: " + self.backend.availability_reason(),
                backend="fail-closed")
        # No authorization consumption and no backend call.
        return ExecutionResult(
            status=ExecutionStatus.UNAVAILABLE,
            error=EXECUTION_DISABLED_REASON,
            backend="fail-closed")


def isolation_cache_key(backend, policy=None) -> str:
    backend_key = getattr(backend, "isolation_key", lambda: (id(backend),))()
    if policy is None:
        policy_key = ()
    else:
        policy_key = (tuple(policy.allowed_commands), policy.max_env_keys,
                      policy.require_verified_isolation)
    return repr((backend_key, policy_key))


# Backwards-compatible private name used by older code and tests.
_isolation_cache_key = isolation_cache_key


def verify_isolation(backend, policy=None) -> IsolationReport:
    """Isolation verification is unsupported while execution is disabled.

    No probe is run.  The returned report has no verified controls, so it can
    never be mistaken for proof of isolation.
    """
    return IsolationReport()


def get_verified_isolation_report(backend, policy=None) -> IsolationReport:
    """Return an unverified report.  Construction never runs probes."""
    return IsolationReport()
