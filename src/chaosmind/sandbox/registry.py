"""Sandbox registry and detection.

Production factories always enforce trust authorization.  The gate reads a
pinned public-key store from ``CHAOSMIND_TRUST_STORE``.  When the variable is
missing or the store cannot be loaded, the sandbox refuses execution.  There
is no implicit bypass and no default key.

Construction never runs isolation canaries.  The returned sandbox carries an
unverified isolation report and is unavailable.  A verified, bound report
must come from an explicit, reviewed verification step.
"""

import os

from chaosmind.trust.authorization import AuthorizationGate
from chaosmind.trust.truststore import TrustStoreError, load_trust_store

from .docker import DockerSandbox, detect_docker
from .policy import (ExecutionPolicy, FailClosedSandbox, IsolationReport)


def load_production_gate():
    """Build the trust gate from the environment. None means refuse."""
    path = os.environ.get("CHAOSMIND_TRUST_STORE", "").strip()
    if not path:
        return None
    try:
        store = load_trust_store(path)
    except TrustStoreError:
        return None
    return AuthorizationGate(store)


def get_sandbox(preferred: str = "docker",
                allowed_commands: tuple[str, ...] = ("python", "python3"),
                privileged: bool = False):
    """Return the normal unprivileged, trust-gated sandbox.

    The default is unprivileged.  WSL root runtimes are disabled.  Privileged
    access requires an explicit caller request.  The isolation report is
    unverified and unbound, so this factory never runs a workload (including
    an isolation canary) during construction and never returns an available
    sandbox.
    """
    if preferred == "docker":
        backend = DockerSandbox(privileged_runtime=bool(privileged))
        policy = ExecutionPolicy(
            allowed_commands=allowed_commands,
            require_verified_isolation=True,
            max_env_keys=16,
        )
        report = IsolationReport()
        return FailClosedSandbox(backend, report, policy,
                                 trust_gate=load_production_gate())
    raise ValueError(f"unknown sandbox backend: {preferred}")


def get_privileged_sandbox(
        preferred: str = "docker",
        allowed_commands: tuple[str, ...] = ("python", "python3")):
    """Explicit privileged backend for administrative use only.

    It still requires a verified isolation report and a trust grant before
    any workload runs.  It is unavailable by default.
    """
    return get_sandbox(preferred=preferred, allowed_commands=allowed_commands,
                       privileged=True)
