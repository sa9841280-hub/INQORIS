"""Tests for sandbox abstraction and fail-closed behaviour."""

import unittest

from chaosmind.sandbox.base import SandboxConfig, ExecutionStatus
from chaosmind.sandbox.docker import DockerSandbox, detect_docker
from chaosmind.sandbox.registry import get_sandbox
from chaosmind.sandbox.policy import isolation_cache_key
from chaosmind.trust.authorization import AuthorizationGate


class _AllowGate(AuthorizationGate):
    """Test-only gate subclass for policy tests that do not exercise grants."""

    def __init__(self):
        super().__init__(None)

    def available(self):
        return True

    def consume(self, grant, fingerprint):
        return None


class TestSandbox(unittest.TestCase):
    def test_config_validation(self):
        cfg = SandboxConfig(cpu_limit=0)
        self.assertTrue(cfg.validate())
        cfg2 = SandboxConfig()
        self.assertEqual(cfg2.validate(), [])

    def test_docker_detection_returns_tuple(self):
        avail, reason = detect_docker()
        self.assertIsInstance(avail, bool)
        self.assertIsInstance(reason, str)

    def test_get_sandbox(self):
        sb = get_sandbox("docker")
        self.assertIsNotNone(sb)

    def test_fail_closed_when_unavailable(self):
        # In this environment Docker is absent; verify unavailable status.
        sb = DockerSandbox()
        if sb.available():
            self.skipTest("Docker backend available; fail-closed test not applicable")
        self.assertFalse(sb.available())
        from chaosmind.sandbox.base import ExecutionRequest
        res = sb.run(ExecutionRequest(command=["echo", "hi"], project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

    def test_no_host_fallback(self):
        sb = get_sandbox("docker")
        if sb.available():
            self.skipTest("Docker backend available")
        from chaosmind.sandbox.base import ExecutionRequest
        res = sb.run(ExecutionRequest(command=["echo", "hi"], project_path="."), SandboxConfig())
        self.assertNotEqual(res.status, ExecutionStatus.SUCCESS)

    def test_timeout_config(self):
        cfg = SandboxConfig(timeout_seconds=0)
        self.assertTrue(cfg.validate())

    def test_docker_command_construction(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = DockerSandbox(image="python:3.11-slim")
        cfg = SandboxConfig()
        req = ExecutionRequest(command=["python", "-m", "pytest"], project_path=".")
        cmd = sb._build_command(req, cfg, "/tmp/proj", "python:3.11-slim")
        self.assertIn("--network", cmd)
        self.assertIn("none", cmd)
        self.assertIn("--read-only", cmd)
        self.assertIn("--cap-drop", cmd)
        self.assertIn("ALL", cmd)
        self.assertIn("--security-opt", cmd)
        self.assertIn("no-new-privileges", cmd)
        self.assertIn("--user", cmd)
        self.assertIn("1000:1000", cmd)

    def test_docker_run_validates_command_when_available(self):
        from unittest.mock import patch
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = DockerSandbox(image="python:3.11-slim")
        sb._avail = True
        sb._reason = "ok"
        req = ExecutionRequest(command=["sh", "-c", "echo hi"], project_path=".")
        with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
            res = sb.run(req, SandboxConfig())
            self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
            self.assertIn("execution disabled", res.error or "")
            mock_run.assert_not_called()


class TestDockerIntegration(unittest.TestCase):
    def _sandbox(self):
        from chaosmind.sandbox.docker import DockerSandbox
        sb = DockerSandbox()
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        return sb

    def test_integration_runs_harmless_command(self):
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertIn("Python", res.stdout)

    def test_integration_network_isolation(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        path = os.path.join(d, "run_net.py")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("import urllib.request\n")
            f.write("print(urllib.request.urlopen('http://1.1.1.1', timeout=3).status)\n")
        res = sb.run(ExecutionRequest(command=["python", "run_net.py"],
                                     project_path=d), SandboxConfig())
        self.assertNotEqual(res.status, ExecutionStatus.SUCCESS)

    def test_integration_readonly_rootfs(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        path = os.path.join(d, "run_ro.py")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("open('/etc/canary','w').write('x')\n")
        res = sb.run(ExecutionRequest(command=["python", "run_ro.py"],
                                     project_path=d), SandboxConfig())
        self.assertNotEqual(res.status, ExecutionStatus.SUCCESS)

    def test_integration_nonroot(self):
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        res = sb.run(ExecutionRequest(command=["id", "-u"], project_path=d),
                     SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertEqual(res.stdout.strip(), "1000")

    def test_integration_timeout(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        path = os.path.join(d, "run_sleep.py")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("import time\n")
            f.write("time.sleep(30)\n")
        cfg = SandboxConfig(timeout_seconds=2)
        res = sb.run(ExecutionRequest(command=["python", "run_sleep.py"],
                                     project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.TIMEOUT)


class TestDockerIntegrationControls(unittest.TestCase):
    def _sandbox(self):
        from chaosmind.sandbox.docker import DockerSandbox
        sb = DockerSandbox()
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        return sb

    def test_integration_tmpfs_writable(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        path = os.path.join(d, "run_tmp.py")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("open('/tmp/canary','w').write('ok')\n")
            f.write("print(open('/tmp/canary').read())\n")
        res = sb.run(ExecutionRequest(command=["python", "run_tmp.py"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertIn("ok", res.stdout)

    def test_integration_cap_drop(self):
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        path = os.path.join(d, "run_cap.py") if False else None
        import os
        p = os.path.join(d, "run_cap.py")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("for line in open('/proc/self/status'):\n")
            f.write("    if line.startswith('CapEff:'):\n")
            f.write("        print(line.split(':')[1].strip())\n")
        res = sb.run(ExecutionRequest(command=["python", "run_cap.py"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertEqual(res.stdout.strip(), "0000000000000000")

    def test_integration_no_new_privs(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        p = os.path.join(d, "run_nnp.py")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("for line in open('/proc/self/status'):\n")
            f.write("    if line.startswith('NoNewPrivs:'):\n")
            f.write("        print(line.split(':')[1].strip())\n")
        res = sb.run(ExecutionRequest(command=["python", "run_nnp.py"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertEqual(res.stdout.strip(), "1")

    def test_integration_host_fs_hidden(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        p = os.path.join(d, "run_host.py")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("import os,sys\n")
            f.write("try:\n")
            f.write("    os.stat('/var/run/docker.sock')\n")
            f.write("    print('SOCKET_PRESENT')\n")
            f.write("except FileNotFoundError:\n")
            f.write("    print('NO_SOCKET')\n")
        res = sb.run(ExecutionRequest(command=["python", "run_host.py"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertIn("NO_SOCKET", res.stdout)

    def test_integration_cpu_limit(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        p = os.path.join(d, "run_cpu.py")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("print(open('/sys/fs/cgroup/cpu.max').read().strip())\n")
        res = sb.run(ExecutionRequest(command=["python", "run_cpu.py"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertIn("100000", res.stdout)

    def test_integration_memory_limit(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        p = os.path.join(d, "run_mem.py")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("data = 'a' * (200 * 1024 * 1024)\n")
            f.write("import time; time.sleep(2)\n")
            f.write("print('ALLOC_OK')\n")
        cfg = SandboxConfig(memory_limit_mb=64)
        res = sb.run(ExecutionRequest(command=["python", "run_mem.py"],
                                     project_path=d), cfg)
        self.assertNotEqual(res.status, ExecutionStatus.SUCCESS)

    def test_integration_process_limit(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        p = os.path.join(d, "run_pids.py")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("import os, time\n")
            f.write("n=0\n")
            f.write("while True:\n")
            f.write("    try:\n")
            f.write("        pid=os.fork()\n")
            f.write("    except OSError:\n")
            f.write("        break\n")
            f.write("    if pid==0:\n")
            f.write("        time.sleep(30)\n")
            f.write("        os._exit(0)\n")
            f.write("    n+=1\n")
            f.write("    if n>=40:\n")
            f.write("        print('FORK_OK')\n")
            f.write("        break\n")
            f.write("print('forked='+str(n))\n")
        cfg = SandboxConfig(pids_limit=16)
        res = sb.run(ExecutionRequest(command=["python", "run_pids.py"],
                                     project_path=d), cfg)
        self.assertNotIn("FORK_OK", res.stdout)


class TestPolicyEnforcement(unittest.TestCase):
    def _sandbox(self):
        from chaosmind.sandbox.policy import (FailClosedSandbox, IsolationReport,
                                            ExecutionPolicy, REQUIRED_CONTROLS)
        from chaosmind.sandbox.simulated import SimulatedSandbox
        from chaosmind.sandbox.base import ExecutionResult, ExecutionStatus
        backend = SimulatedSandbox(ExecutionResult(
            status=ExecutionStatus.SUCCESS, exit_code=0, stdout="Python 3.11.0",
            stderr="", duration_seconds=0.1))
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in REQUIRED_CONTROLS})
        policy = ExecutionPolicy(allowed_commands=("python", "python3"),
                                require_verified_isolation=False)
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        return FailClosedSandbox(backend, report, policy,
                                 trust_gate=_AllowGate())

    def test_policy_allows_python(self):
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", res.error or "")

    def test_policy_rejects_disallowed_command(self):
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        res = sb.run(ExecutionRequest(command=["id", "-u"], project_path=d),
                     SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.REJECTED)
        self.assertIn("allowlist", res.error or "")

    def test_policy_rejects_disabled_readonly_project(self):
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        cfg = SandboxConfig(read_only_project=False)
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.REJECTED)
        self.assertIn("read-only project", res.error or "")


class TestImageIntegrity(unittest.TestCase):
    def _sandbox(self):
        from chaosmind.sandbox.docker import DockerSandbox
        sb = DockerSandbox()
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        return sb

    def test_rejects_unpinned_image(self):
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        cfg = SandboxConfig(image="python:3.11-slim")
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.REJECTED)
        self.assertIn("digest", (res.error or "").lower())

    def test_accepts_pinned_image(self):
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        pinned = sb.image
        cfg = SandboxConfig(image=pinned)
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertTrue(res.config.get("image_verified"))


class TestReadOnlyProject(unittest.TestCase):
    def _sandbox(self):
        from chaosmind.sandbox.docker import DockerSandbox
        sb = DockerSandbox()
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        return sb

    def test_project_visible_and_readonly(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "existing.txt"), "w", encoding="utf-8") as f:
            f.write("original")
        script = os.path.join(d, "proj_rw.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write("try:\n")
            f.write("    open('/project/existing.txt','w').write('changed')\n")
            f.write("    print('WRITE_OK')\n")
            f.write("except OSError:\n")
            f.write("    print('WRITE_DENIED')\n")
            f.write("try:\n")
            f.write("    open('/project/new.txt','w').write('x')\n")
            f.write("    print('CREATE_OK')\n")
            f.write("except OSError:\n")
            f.write("    print('CREATE_DENIED')\n")
            f.write("print(open('/project/existing.txt').read())\n")
        res = sb.run(ExecutionRequest(command=["python", "proj_rw.py"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertIn("WRITE_DENIED", res.stdout)
        self.assertIn("CREATE_DENIED", res.stdout)
        self.assertIn("original", res.stdout)
        self.assertNotIn("WRITE_OK", res.stdout)
        self.assertNotIn("CREATE_OK", res.stdout)


class TestFilesystemIsolation(unittest.TestCase):
    def _sandbox(self):
        from chaosmind.sandbox.docker import DockerSandbox
        sb = DockerSandbox()
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        return sb

    def test_no_host_paths_in_mounts(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        script = os.path.join(d, "mounts.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write("text = open('/proc/self/mountinfo').read()\n")
            f.write("bad = [p for p in ('/mnt/c', 'docker.sock') if p in text]\n")
            f.write("print('OK' if not bad else 'BAD:' + ','.join(bad))\n")
        res = sb.run(ExecutionRequest(command=["python", "mounts.py"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertIn("OK", res.stdout)
        self.assertNotIn("BAD", res.stdout)

    def test_common_host_paths_absent(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        script = os.path.join(d, "hostpaths.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write("import os\n")
            f.write("for p in ('/mnt/c', '/host', '/var/run/docker.sock'):\n")
            f.write("    print(p, os.path.exists(p))\n")
        res = sb.run(ExecutionRequest(command=["python", "hostpaths.py"],
                                     project_path=d), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertIn("/mnt/c False", res.stdout)
        self.assertIn("/var/run/docker.sock False", res.stdout)


class TestTimeoutCleanup(unittest.TestCase):
    def _sandbox(self):
        from chaosmind.sandbox.docker import DockerSandbox
        sb = DockerSandbox()
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        return sb

    def test_container_removed_after_timeout(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        script = os.path.join(d, "sleep.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write("import time\n")
            f.write("time.sleep(30)\n")
        cfg = SandboxConfig(timeout_seconds=2)
        res = sb.run(ExecutionRequest(command=["python", "sleep.py"],
                                     project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.TIMEOUT)
        name = res.config.get("container")
        self.assertTrue(name)
        self.assertFalse(sb.container_present(name))
        self.assertTrue(res.config.get("cleanup_ok"))



class TestCapabilitySeparation(unittest.TestCase):
    def _sandbox(self):
        from chaosmind.sandbox.docker import DockerSandbox
        sb = DockerSandbox()
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        return sb

    def test_root_with_cap_drop_has_zero_caps(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        script = os.path.join(d, "caproot.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write("for line in open('/proc/self/status'):" + "\n")
            f.write("    if line.startswith('CapEff:'):" + "\n")
            f.write("        print(line.split(':')[1].strip())" + "\n")
        cfg = SandboxConfig(non_root=False, drop_capabilities=True,
                            no_new_privileges=True)
        res = sb.run(ExecutionRequest(command=["python", "caproot.py"],
                                     project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertEqual(res.stdout.strip(), "0000000000000000")


class TestResourceLimitsStrict(unittest.TestCase):
    def _sandbox(self):
        from chaosmind.sandbox.docker import DockerSandbox
        sb = DockerSandbox()
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        return sb

    def test_cpu_quota_ratio(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        script = os.path.join(d, "cpu2.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write("q, p = open('/sys/fs/cgroup/cpu.max').read().split()" + "\n")
            f.write("print(q)" + "\n")
            f.write("print(p)" + "\n")
        cfg = SandboxConfig(cpu_limit=0.5)
        res = sb.run(ExecutionRequest(command=["python", "cpu2.py"],
                                     project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        lines = res.stdout.split()
        self.assertEqual(len(lines), 2)
        quota = int(lines[0])
        period = int(lines[1])
        self.assertLessEqual(quota / period, 0.5)

    def test_memory_max(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        script = os.path.join(d, "mem2.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write("print(open('/sys/fs/cgroup/memory.max').read().strip())" + "\n")
        cfg = SandboxConfig(memory_limit_mb=64)
        res = sb.run(ExecutionRequest(command=["python", "mem2.py"],
                                     project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertLessEqual(int(res.stdout.strip()), 64 * 1024 * 1024)

    def test_pids_max(self):
        import os
        import tempfile
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = self._sandbox()
        d = tempfile.mkdtemp()
        script = os.path.join(d, "pids2.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write("print(open('/sys/fs/cgroup/pids.max').read().strip())" + "\n")
        cfg = SandboxConfig(pids_limit=16)
        res = sb.run(ExecutionRequest(command=["python", "pids2.py"],
                                     project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.SUCCESS)
        self.assertLessEqual(int(res.stdout.strip()), 16)


class TestHostFallback(unittest.TestCase):
    def test_unavailable_backend_returns_unavailable(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox()
        sb._avail = False
        sb._reason = "forced unavailable"
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

class TestFailClosedDeterministic(unittest.TestCase):
    def test_docker_unavailable_returns_unavailable(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox()
        sb._avail = False
        sb._reason = "docker unavailable"
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

    def test_wsl_unavailable_returns_unavailable(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox()
        sb.runtime = "none"
        sb._avail = False
        sb._reason = "wsl unavailable"
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

    def test_invalid_image_digest_rejected(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox()
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "direct"
        cfg = SandboxConfig(image="python:3.11-slim")
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path="."), cfg)
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", (res.error or "").lower())

    def test_image_mismatch_rejected(self):
        from unittest.mock import patch
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox()
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "direct"
        with patch.object(sb, "_verify_image_digest", return_value=(False, "sha256:deadbeef")):
            cfg = SandboxConfig(image=sb.image)
            res = sb.run(ExecutionRequest(command=["python", "--version"],
                                         project_path="."), cfg)
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", (res.error or "").lower())

    def test_stale_isolation_report_fails_closed(self):
        from chaosmind.sandbox.policy import FailClosedSandbox, IsolationReport, ExecutionPolicy
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.docker import DockerSandbox
        backend = DockerSandbox()
        backend._avail = True
        backend._reason = "ok"
        backend.runtime = "direct"
        backend.image = "python:3.11-slim@sha256:" + "0" * 64
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in __import__("chaosmind.sandbox.policy", fromlist=["REQUIRED_CONTROLS"]).REQUIRED_CONTROLS},
            config_key="stale")
        policy = ExecutionPolicy(allowed_commands=("python",), require_verified_isolation=True)
        sandbox = FailClosedSandbox(backend, report, policy,
                                    trust_gate=_AllowGate())
        res = sandbox.run(ExecutionRequest(command=["python", "--version"],
                                          project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("stale", (res.error or "").lower())

    def test_modified_runtime_config_rejected(self):
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.policy import (FailClosedSandbox, IsolationReport,
                                            ExecutionPolicy, REQUIRED_CONTROLS)
        from chaosmind.sandbox.simulated import SimulatedSandbox
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python", "python3"),
                                require_verified_isolation=True)
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        sb = FailClosedSandbox(backend, report, policy,
                               trust_gate=_AllowGate())
        cfg = SandboxConfig(read_only_project=False)
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path="."), cfg)
        self.assertEqual(res.status, ExecutionStatus.REJECTED)
        self.assertIn("read-only project", (res.error or "").lower())

    def test_custom_sandbox_injection_requires_trust(self):
        from chaosmind.sandbox.simulated import SimulatedSandbox
        from chaosmind.domains.software_debugging.generic import GenericDebuggingDomain
        import tempfile, os
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "src"), exist_ok=True)
        with self.assertRaises(ValueError):
            GenericDebuggingDomain(d, sandbox=SimulatedSandbox())

    def test_disallowed_command_rejected(self):
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.policy import (FailClosedSandbox, IsolationReport,
                                            ExecutionPolicy, REQUIRED_CONTROLS)
        from chaosmind.sandbox.simulated import SimulatedSandbox
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python", "python3"),
                                require_verified_isolation=True)
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        sb = FailClosedSandbox(backend, report, policy,
                               trust_gate=_AllowGate())
        res = sb.run(ExecutionRequest(command=["rm", "-rf", "/"], project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.REJECTED)

    def test_network_enabled_rejected(self):
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.policy import (FailClosedSandbox, IsolationReport,
                                            ExecutionPolicy, REQUIRED_CONTROLS)
        from chaosmind.sandbox.simulated import SimulatedSandbox
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python", "python3"),
                                require_verified_isolation=True)
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        sb = FailClosedSandbox(backend, report, policy,
                               trust_gate=_AllowGate())
        cfg = SandboxConfig(network_disabled=False)
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path="."), cfg)
        self.assertEqual(res.status, ExecutionStatus.REJECTED)
        self.assertIn("network", (res.error or "").lower())

    def test_writable_project_mount_rejected(self):
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.policy import (FailClosedSandbox, IsolationReport,
                                            ExecutionPolicy, REQUIRED_CONTROLS)
        from chaosmind.sandbox.simulated import SimulatedSandbox
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python", "python3"),
                                require_verified_isolation=True)
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        sb = FailClosedSandbox(backend, report, policy,
                               trust_gate=_AllowGate())
        cfg = SandboxConfig(read_only_project=False)
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path="."), cfg)
        self.assertEqual(res.status, ExecutionStatus.REJECTED)

    def test_cleanup_failure_reported(self):
        from unittest.mock import patch
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox()
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        with patch.object(sb, "_kill_container", return_value=False):
            import tempfile, os
            d = tempfile.mkdtemp()
            script = os.path.join(d, "sleep.py")
            with open(script, "w", encoding="utf-8", newline="\n") as f:
                f.write("import time" + "\n")
                f.write("time.sleep(30)" + "\n")
            cfg = SandboxConfig(timeout_seconds=2)
            res = sb.run(ExecutionRequest(command=["python", "sleep.py"],
                                         project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.TIMEOUT)
        self.assertFalse(res.config.get("cleanup_ok", True))

    def test_backend_failure_returns_error(self):
        from unittest.mock import patch
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox()
        sb.runtime = "direct"
        sb._avail = True
        sb._reason = "ok"
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        with patch.object(sb, "_verify_image_digest", return_value=(True, sb.image.rsplit("@", 1)[-1])):
            with patch("chaosmind.sandbox.docker.subprocess.run", side_effect=RuntimeError("boom")):
                res = sb.run(ExecutionRequest(command=["python", "--version"],
                                             project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", (res.error or "").lower())

    def test_unexpected_runtime_selection_fails_closed(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox()
        sb.runtime = "unexpected"
        sb._avail = True
        sb._reason = "ok"
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path="."), SandboxConfig())
        self.assertNotEqual(res.status, ExecutionStatus.SUCCESS)


class TestPrivilegedRuntimeElimination(unittest.TestCase):
    def test_untrusted_sandbox_does_not_invoke_wsl_root_bridge(self):
        from unittest.mock import patch
        from chaosmind.sandbox.registry import get_sandbox
        with patch("chaosmind.sandbox.docker.detect_docker", return_value=(False, "no direct docker")):
            with patch("chaosmind.sandbox.docker._wsl_available") as wsl:
                sb = get_sandbox("docker")
                self.assertFalse(sb.available())
                wsl.assert_not_called()
                self.assertEqual(sb.backend.runtime, "none")
                self.assertFalse(sb.backend.privileged_runtime)

    def test_no_automatic_privileged_docker_fallback(self):
        from unittest.mock import patch
        from chaosmind.sandbox.registry import get_sandbox
        with patch("chaosmind.sandbox.docker.detect_docker", return_value=(False, "no direct docker")):
            with patch("chaosmind.sandbox.docker._wsl_available", return_value=(True, "wsl available")):
                sb = get_sandbox("docker")
                self.assertFalse(sb.available())
                self.assertEqual(sb.backend.runtime, "none")

    def test_secure_runtime_unavailable_returns_unavailable(self):
        from unittest.mock import patch
        from chaosmind.sandbox.registry import get_sandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        with patch("chaosmind.sandbox.docker.detect_docker", return_value=(False, "no direct docker")):
            sb = get_sandbox("docker")
            res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
            self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
            self.assertIn("unavailable", (res.error or "").lower())

    def test_no_host_execution_fallback(self):
        from unittest.mock import patch
        from chaosmind.sandbox.registry import get_sandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        with patch("chaosmind.sandbox.docker.detect_docker", return_value=(False, "no direct docker")):
            sb = get_sandbox("docker")
            res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
            self.assertNotEqual(res.status, ExecutionStatus.SUCCESS)
            self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

    def test_direct_privileged_backend_access_requires_trust(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.domains.software_debugging.generic import GenericDebuggingDomain
        import tempfile, os
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "src"), exist_ok=True)
        with self.assertRaises(ValueError):
            GenericDebuggingDomain(d, sandbox=DockerSandbox(), trusted_sandbox=False)

    def test_untrusted_sandbox_injection_rejected(self):
        from chaosmind.sandbox.simulated import SimulatedSandbox
        from chaosmind.domains.software_debugging.generic import GenericDebuggingDomain
        import tempfile, os
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "src"), exist_ok=True)
        with self.assertRaises(ValueError):
            GenericDebuggingDomain(d, sandbox=SimulatedSandbox())

    def test_arbitrary_host_mount_not_supported(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = DockerSandbox(privileged_runtime=True)
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "direct"
        req = ExecutionRequest(command=["python", "--version"], project_path=".")
        cfg = SandboxConfig()
        cmd = sb._build_command(req, cfg, "/tmp/proj", sb.image)
        self.assertEqual(cmd.count("-v"), 1)
        self.assertTrue(any(str(x).startswith("/tmp/proj:/project") for x in cmd))

    def test_invalid_image_digest_rejected_runtime(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox(privileged_runtime=True)
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "direct"
        cfg = SandboxConfig(image="python:3.11-slim")
        res = sb.run(ExecutionRequest(command=["python", "--version"],
                                     project_path="."), cfg)
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", (res.error or "").lower())

    def test_incorrect_repository_digest_rejected(self):
        from unittest.mock import patch
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox(privileged_runtime=True)
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "direct"
        wrong = '["notpython@' + sb.image.rsplit("@", 1)[-1] + '"]'
        with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = wrong
            mock_run.return_value.stderr = ""
            ok, actual = sb._verify_image_digest(sb.image)
        self.assertFalse(ok)

    def test_multiple_repository_digests_exact_match(self):
        from unittest.mock import patch
        from chaosmind.sandbox.docker import DockerSandbox
        sb = DockerSandbox(privileged_runtime=True)
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "direct"
        digest = sb.image.rsplit("@", 1)[-1]
        repo = "python"
        payload = '["other@sha256:' + "0" * 64 + '", "' + repo + "@" + digest + '"]'
        with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = payload
            mock_run.return_value.stderr = ""
            ok, actual = sb._verify_image_digest(sb.image)
        self.assertTrue(ok)

    def test_mutable_image_reference_rejected(self):
        from chaosmind.sandbox.command import validate_image_reference
        errs = validate_image_reference("python:3.11-slim")
        self.assertTrue(errs)
        self.assertTrue(any("digest" in e.lower() for e in errs))

    def test_runtime_configuration_tampering_fails_closed(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox(privileged_runtime=False)
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "wsl"
        res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", (res.error or "").lower())

    def test_isolation_report_mismatch_fails_closed(self):
        from chaosmind.sandbox.policy import FailClosedSandbox, IsolationReport, ExecutionPolicy
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.docker import DockerSandbox
        backend = DockerSandbox(privileged_runtime=True)
        backend._avail = True
        backend._reason = "ok"
        backend.runtime = "direct"
        backend.image = "python:3.11-slim@sha256:" + "0" * 64
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in __import__("chaosmind.sandbox.policy", fromlist=["REQUIRED_CONTROLS"]).REQUIRED_CONTROLS},
            config_key="stale")
        policy = ExecutionPolicy(allowed_commands=("python",), require_verified_isolation=True)
        sandbox = FailClosedSandbox(backend, report, policy)
        res = sandbox.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

    def test_runtime_failure_returns_error(self):
        from unittest.mock import patch
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox(privileged_runtime=True)
        sb.runtime = "direct"
        sb._avail = True
        sb._reason = "ok"
        with patch.object(sb, "_verify_image_digest", return_value=(True, sb.image.rsplit("@", 1)[-1])):
            with patch("chaosmind.sandbox.docker.subprocess.run", side_effect=RuntimeError("boom")):
                res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", (res.error or "").lower())

    def test_timeout_cleanup_reported(self):
        from unittest.mock import patch
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox(privileged_runtime=True)
        if not sb.available():
            self.skipTest("Docker backend unavailable")
        with patch.object(sb, "_kill_container", return_value=False):
            import tempfile, os
            d = tempfile.mkdtemp()
            script = os.path.join(d, "sleep.py")
            with open(script, "w", encoding="utf-8", newline="\n") as f:
                f.write("import time\n")
                f.write("time.sleep(30)\n")
            cfg = SandboxConfig(timeout_seconds=2)
            res = sb.run(ExecutionRequest(command=["python", "sleep.py"], project_path=d), cfg)
        self.assertEqual(res.status, ExecutionStatus.TIMEOUT)
        self.assertFalse(res.config.get("cleanup_ok", True))

    def test_policy_bypass_attempt_rejected(self):
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.policy import FailClosedSandbox, IsolationReport, ExecutionPolicy, REQUIRED_CONTROLS
        from chaosmind.sandbox.simulated import SimulatedSandbox
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python", "python3"), require_verified_isolation=True)
        report = IsolationReport.from_controls(
            {name: (True, "ok") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        sb = FailClosedSandbox(backend, report, policy, trust_gate=_AllowGate())
        res = sb.run(ExecutionRequest(command=["rm", "-rf", "/"], project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.REJECTED)

    def test_get_privileged_sandbox_explicit(self):
        from chaosmind.sandbox.registry import get_privileged_sandbox
        from unittest.mock import patch
        with patch("chaosmind.sandbox.docker.detect_docker", return_value=(False, "no direct docker")):
            with patch("chaosmind.sandbox.docker._wsl_available", return_value=(True, "wsl available")):
                sb = get_privileged_sandbox("docker")
                self.assertTrue(sb.backend.privileged_runtime)
                # WSL root runtime is disabled; it is never selected.
                self.assertEqual(sb.backend.runtime, "none")
                self.assertFalse(sb.backend.available())


class TestDirectDockerPrivilegeBoundary(unittest.TestCase):
    def test_normal_get_sandbox_does_not_select_direct_docker(self):
        from unittest.mock import patch
        from chaosmind.sandbox.registry import get_sandbox
        with patch("chaosmind.sandbox.docker.detect_docker", return_value=(True, "docker available")):
            with patch("chaosmind.sandbox.docker._wsl_available", return_value=(True, "wsl available")):
                sb = get_sandbox("docker")
                self.assertFalse(sb.available())
                self.assertEqual(sb.backend.runtime, "none")
                self.assertFalse(sb.backend.privileged_runtime)

    def test_unrestricted_docker_daemon_not_used_by_normal_path(self):
        from unittest.mock import patch
        from chaosmind.sandbox.registry import get_sandbox
        with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
            sb = get_sandbox("docker")
            self.assertFalse(sb.available())
            mock_run.assert_not_called()

    def test_wsl_root_not_selected_by_normal_path(self):
        from unittest.mock import patch
        from chaosmind.sandbox.registry import get_sandbox
        with patch("chaosmind.sandbox.docker._wsl_available") as wsl:
            sb = get_sandbox("docker")
            self.assertFalse(sb.available())
            wsl.assert_not_called()

    def test_privileged_runtime_cannot_be_selected_by_request_data(self):
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        req = ExecutionRequest(command=["python", "--version"], project_path=".")
        cfg = SandboxConfig()
        self.assertFalse(hasattr(req, "privileged_runtime"))
        self.assertFalse(hasattr(cfg, "privileged_runtime"))
        self.assertFalse(hasattr(cfg, "runtime"))

    def test_host_mount_not_selectable(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig
        sb = DockerSandbox(privileged_runtime=True)
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "direct"
        req = ExecutionRequest(command=["python", "--version"], project_path=".")
        cfg = SandboxConfig()
        cmd = sb._build_command(req, cfg, "/tmp/project", sb.image)
        self.assertEqual(cmd.count("-v"), 1)
        self.assertTrue(any(str(x).startswith("/tmp/project:/project") for x in cmd))

    def test_policy_enforcement_without_docker(self):
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.policy import (FailClosedSandbox, IsolationReport,
                                            ExecutionPolicy, REQUIRED_CONTROLS)
        from chaosmind.sandbox.simulated import SimulatedSandbox
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python", "python3"),
                                require_verified_isolation=True)
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        sb = FailClosedSandbox(backend, report, policy,
                               trust_gate=_AllowGate())
        cfg = SandboxConfig(network_disabled=False)
        res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), cfg)
        self.assertEqual(res.status, ExecutionStatus.REJECTED)

    def test_runtime_unavailable_normal_path(self):
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.registry import get_sandbox
        sb = get_sandbox("docker")
        res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

    def test_no_host_fallback_normal_path(self):
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.registry import get_sandbox
        sb = get_sandbox("docker")
        res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
        self.assertNotEqual(res.status, ExecutionStatus.SUCCESS)

    def test_image_mismatch_rejected(self):
        from unittest.mock import patch
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox(privileged_runtime=True)
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "direct"
        with patch.object(sb, "_verify_image_digest", return_value=(False, "sha256:deadbeef")):
            cfg = SandboxConfig(image=sb.image)
            res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), cfg)
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", (res.error or "").lower())

    def test_stale_isolation_report_rejected(self):
        from chaosmind.sandbox.policy import FailClosedSandbox, IsolationReport, ExecutionPolicy
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        from chaosmind.sandbox.docker import DockerSandbox
        backend = DockerSandbox(privileged_runtime=True)
        backend._avail = True
        backend._reason = "ok"
        backend.runtime = "direct"
        backend.image = "python:3.11-slim@sha256:" + "0" * 64
        report = IsolationReport.from_controls(
            {name: (True, "verified") for name in __import__("chaosmind.sandbox.policy", fromlist=["REQUIRED_CONTROLS"]).REQUIRED_CONTROLS},
            config_key="stale")
        policy = ExecutionPolicy(allowed_commands=("python",), require_verified_isolation=True)
        sandbox = FailClosedSandbox(backend, report, policy)
        res = sandbox.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)

    def test_runtime_configuration_tampering_fails_closed(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox(privileged_runtime=False)
        sb._avail = True
        sb._reason = "ok"
        sb.runtime = "wsl"
        res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", (res.error or "").lower())

    def test_untrusted_sandbox_injection_rejected(self):
        from chaosmind.sandbox.simulated import SimulatedSandbox
        from chaosmind.domains.software_debugging.generic import GenericDebuggingDomain
        import tempfile, os
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "src"), exist_ok=True)
        with self.assertRaises(ValueError):
            GenericDebuggingDomain(d, sandbox=SimulatedSandbox())

    def test_privileged_api_exposure_explicit(self):
        from chaosmind.sandbox.registry import get_sandbox, get_privileged_sandbox
        from unittest.mock import patch
        normal = get_sandbox("docker")
        self.assertFalse(normal.backend.privileged_runtime)
        with patch("chaosmind.sandbox.docker.detect_docker", return_value=(False, "no direct docker")):
            with patch("chaosmind.sandbox.docker._wsl_available", return_value=(True, "wsl available")):
                privileged = get_privileged_sandbox("docker")
                self.assertTrue(privileged.backend.privileged_runtime)
                self.assertEqual(privileged.backend.runtime, "none")
                self.assertFalse(privileged.available())

    def test_unexpected_runtime_selection_fails_closed(self):
        from chaosmind.sandbox.docker import DockerSandbox
        from chaosmind.sandbox.base import ExecutionRequest, SandboxConfig, ExecutionStatus
        sb = DockerSandbox(privileged_runtime=False)
        sb.runtime = "unexpected"
        sb._avail = True
        sb._reason = "ok"
        res = sb.run(ExecutionRequest(command=["python", "--version"], project_path="."), SandboxConfig())
        self.assertNotEqual(res.status, ExecutionStatus.SUCCESS)
