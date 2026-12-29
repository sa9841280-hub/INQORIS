"""Round 119 desktop launcher tests (no GUI, no pywebview)."""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from chaosmind.desktop import app_data, launcher
from chaosmind.desktop.app_data import (
    DesktopLockError,
    acquire_lock,
    app_data_dir,
    is_pid_alive,
    lock_path,
    release_lock,
    secret_path,
    write_secret_file,
)
from chaosmind.desktop.launcher import Launcher, find_free_port


class TestPhase119DesktopLauncher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p119-")
        self.old_local = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.tmp

    def tearDown(self):
        if self.old_local is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old_local
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_find_free_port_returns_usable_port(self):
        port = find_free_port()
        self.assertIsInstance(port, int)
        self.assertGreaterEqual(port, 1)
        self.assertLessEqual(port, 65535)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(1)
            self.assertNotEqual(sock.connect_ex(("127.0.0.1", port)), 0)

    def test_app_data_folder_created(self):
        d = app_data_dir()
        self.assertTrue(d.exists())
        self.assertTrue(d.is_dir())
        self.assertEqual(d, Path(self.tmp) / "INQORIS")
        self.assertTrue((d / "logs").exists())

    def test_secret_file_permissions(self):
        if os.name == "nt":
            self.skipTest("POSIX mode check")
        path = secret_path()
        write_secret_file(path, "top-secret")
        self.assertEqual(path.read_text(encoding="utf-8"), "top-secret")
        mode = path.stat().st_mode & 0o777
        self.assertEqual(mode, 0o600)

    def test_lock_refuses_second_live_instance(self):
        lock_path().write_text("999999", encoding="utf-8")
        with patch("chaosmind.desktop.app_data.is_pid_alive", return_value=True):
            with self.assertRaises(DesktopLockError):
                acquire_lock()
        release_lock()

    def test_lock_stale_removed(self):
        lock_path().write_text("999999", encoding="utf-8")
        with patch("chaosmind.desktop.app_data.is_pid_alive", return_value=False):
            path = acquire_lock()
        self.assertTrue(path.exists())
        release_lock(path)

    def test_early_exit_returns_nonzero_and_writes_log(self):
        bad_backend = [sys.executable, "-c", "import sys; sys.exit(3)"]
        launcher_obj = Launcher(no_window=True, backend_argv=bad_backend,
                                health_timeout=2.0)
        rc = launcher_obj.run()
        self.assertEqual(rc, 1)
        self.assertIsNotNone(launcher_obj.log_file)
        self.assertTrue(launcher_obj.log_file.exists())
        self.assertIn("backend failed to start",
                      launcher_obj.log_file.read_text(encoding="utf-8"))
        release_lock()

    def test_no_window_starts_backend_and_health(self):
        launcher_obj = Launcher(no_window=True, health_timeout=30.0)
        thread = threading.Thread(target=lambda: setattr(launcher_obj, "_rc",
                                                       launcher_obj.run()),
                                  daemon=True, name="chaosmind-launcher-run")
        thread.start()
        try:
            deadline = time.time() + 20.0
            while time.time() < deadline and launcher_obj.port is None:
                time.sleep(0.1)
            self.assertIsNotNone(launcher_obj.port)
            import urllib.request
            url = "http://127.0.0.1:%d/api/health" % launcher_obj.port
            ok = False
            deadline = time.time() + 20.0
            while time.time() < deadline:
                try:
                    with urllib.request.urlopen(url, timeout=2) as response:
                        if response.status == 200:
                            ok = True
                            break
                except Exception:
                    time.sleep(0.25)
            self.assertTrue(ok, "health endpoint did not return 200")
        finally:
            launcher_obj.stop()
            thread.join(timeout=20)
            ended = not thread.is_alive()
            self.assertTrue(ended, "launcher thread did not exit within 20 seconds")
            self.assertIsNone(launcher_obj.process,
                              "backend process was not cleared by stop()")
            leftover = [t for t in threading.enumerate()
                        if t.name == "chaosmind-launcher-run" and t.is_alive()]
            self.assertFalse(leftover,
                             "a launcher-named thread outlived stop()")

    def test_clean_child_shutdown(self):
        launcher_obj = Launcher(no_window=True, health_timeout=20.0)
        thread = threading.Thread(target=launcher_obj.run, daemon=True)
        thread.start()
        deadline = time.time() + 20.0
        while time.time() < deadline and launcher_obj.port is None:
            time.sleep(0.1)
        self.assertIsNotNone(launcher_obj.port)
        import urllib.request
        url = "http://127.0.0.1:%d/api/health" % launcher_obj.port
        deadline = time.time() + 20.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(url, timeout=2) as response:
                    if response.status == 200:
                        break
            except Exception:
                time.sleep(0.25)
        launcher_obj.stop()
        thread.join(timeout=20)
        self.assertFalse(thread.is_alive())
        self.assertIsNone(launcher_obj.process)

    def test_second_launch_refuses_while_first_runs(self):
        from unittest.mock import patch
        lock_path().write_text("999999", encoding="utf-8")
        with patch("chaosmind.desktop.app_data.is_pid_alive", return_value=True):
            second = Launcher(no_window=True, health_timeout=1.0)
            rc = second.run()
            self.assertNotEqual(rc, 0)
        release_lock()

    @unittest.skip("requires a real desktop window and pywebview")
    def test_window_opens(self):
        launcher_obj = Launcher(no_window=False)
        self.assertTrue(callable(launcher_obj.run))


if __name__ == "__main__":
    unittest.main()
