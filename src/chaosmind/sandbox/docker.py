"""Docker sandbox backend.

External workload execution is disabled.  ``DockerSandbox.run`` never starts
a container and never calls a Docker or WSL command.  The class keeps the
command builder and image-reference checks for review and future design, but
it is not an execution path.

Why: a Docker daemon reachable from the calling process is a privileged host
runtime.  An in-process ticket is not a boundary.  A future design must use a
separately enforced boundary outside the untrusted Python process.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from .base import (Sandbox, SandboxConfig, ExecutionRequest, ExecutionResult,
                   ExecutionStatus)
from .command import validate_command, validate_image_reference

_WSL_DISABLED_REASON = (
    "WSL root runtime is disabled: use the verified dedicated execution "
    "distribution, not Ubuntu-24.04 as root")
EXECUTION_DISABLED_REASON = (
    "execution disabled: no independently enforced isolation boundary exists")


def detect_docker() -> tuple[bool, str]:
    """Diagnostic only.  Does not install anything and is not an execution path."""
    exe = shutil.which("docker")
    if not exe:
        return False, "docker executable not found on PATH"
    try:
        proc = subprocess.run(["docker", "info"], capture_output=True, text=True,
                              timeout=10)
    except Exception as e:
        return False, f"docker info failed: {e}"
    if proc.returncode != 0:
        return False, f"docker daemon not reachable: {proc.stderr.strip()[:200]}"
    try:
        v = subprocess.run(["docker", "--version"], capture_output=True, text=True, timeout=10)
        ver = v.stdout.strip()
    except Exception:
        ver = "unknown"
    return True, ver


def _wsl_available() -> Tuple[bool, str]:
    """WSL runtime is disabled.  Kept as a named seam; runs no command."""
    return False, _WSL_DISABLED_REASON


def _windows_to_wsl(path: str) -> str:
    raise RuntimeError(_WSL_DISABLED_REASON)


def _image_repository(reference: str) -> str:
    """Return the repository name without tag or digest."""
    name = reference.split("@", 1)[0]
    last_slash = name.rfind("/")
    last_colon = name.rfind(":")
    if last_colon > last_slash:
        name = name[:last_colon]
    return name


class DockerSandbox(Sandbox):
    def __init__(self, image: str = "python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34",
                 privileged_runtime: bool = False,
                 allow_privileged_runtime: Optional[bool] = None,
                 privileged: Optional[bool] = None):
        if allow_privileged_runtime is not None:
            privileged_runtime = bool(allow_privileged_runtime)
        if privileged is not None:
            privileged_runtime = bool(privileged)
        self.image = image
        self.pinned = "@" in image
        self.privileged_runtime = bool(privileged_runtime)
        # No runtime is selected.  Construction runs no command.
        self.runtime = "none"
        self._avail = False
        self._reason = EXECUTION_DISABLED_REASON

    def _build_command(self, request, config, root, image, container_name=None):
        cmd = ["docker", "run", "--rm", "--pull", "never",
               "--network", "none"]
        if container_name:
            cmd += ["--name", container_name]
        if config.read_only_rootfs:
            cmd.append("--read-only")
        cmd += ["--tmpfs", f"/tmp:size={config.tmpfs_size_mb}m"]
        if config.cpu_limit and config.cpu_limit > 0:
            cmd += ["--cpus", str(config.cpu_limit)]
        if config.memory_limit_mb and config.memory_limit_mb > 0:
            cmd += ["--memory", f"{config.memory_limit_mb}m"]
        if config.pids_limit and config.pids_limit > 0:
            cmd += ["--pids-limit", str(config.pids_limit)]
        if config.no_new_privileges:
            cmd += ["--security-opt", "no-new-privileges"]
        if config.drop_capabilities:
            cmd += ["--cap-drop", "ALL"]
        if config.non_root:
            cmd += ["--user", "1000:1000"]
        mount = f"{root}:/project"
        if config.read_only_project:
            mount += ":ro"
        cmd += ["-v", mount, "-w", request.working_dir, image]
        cmd.extend(request.command)
        return cmd

    def isolation_key(self) -> tuple:
        return (self.runtime, self.privileged_runtime, self.image, self._avail, self._reason)

    def available(self) -> bool:
        return False

    def availability_reason(self) -> str:
        return self._reason

    def run(self, request: ExecutionRequest, config: SandboxConfig) -> ExecutionResult:
        # No workload is executed.  There is no ticket, no direct path and no
        # fallback.  Validation helpers remain for review and tests only.
        return ExecutionResult(
            status=ExecutionStatus.UNAVAILABLE,
            error=EXECUTION_DISABLED_REASON,
            backend="docker")

    def _verify_image_digest(self, image: str) -> tuple[bool, str]:
        """Review helper.  Runs ``docker image inspect`` only when called.

        It is not reachable from ``run`` and is not an execution path for a
        workload.
        """
        image_errors = validate_image_reference(image)
        if image_errors:
            return False, "; ".join(image_errors)
        expected_repo = _image_repository(image)
        expected_digest = image.rsplit("@", 1)[-1]
        expected_ref = expected_repo + "@" + expected_digest
        cmd = ["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", image]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except Exception as e:
            return False, str(e)
        if proc.returncode != 0:
            return False, (proc.stderr or "").strip()[:200]
        try:
            digests = json.loads(proc.stdout.strip() or "[]")
        except (json.JSONDecodeError, TypeError):
            return False, (proc.stdout or "").strip()[:200]
        if not isinstance(digests, list):
            return False, str(digests)
        return expected_ref in digests, (digests[0] if digests else proc.stdout.strip())

    def _kill_container(self, name: str) -> bool:
        # No container can be started, so there is nothing to kill.
        return False

    def container_present(self, name: str) -> bool:
        # No container can be started, so none is present.
        return False

    def _windows_to_wsl_guarded(self, path: str) -> str:
        raise RuntimeError(_WSL_DISABLED_REASON)
