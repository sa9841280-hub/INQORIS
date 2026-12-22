"""Security tests for filesystem and special-file handling."""

import os
import stat
import tempfile
import unittest

from chaosmind.analysis.safety import load_source, parse_source


def _write(path, data="def f(): return 1\n"):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(data)


class TestFilesystemSafety(unittest.TestCase):
    def test_regular_file_loads(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "ok.py"))
            self.assertEqual(load_source(td, "ok.py").status, "ok")

    def test_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "subdir"))
            self.assertEqual(load_source(td, "subdir").status, "not_a_file")

    def test_fifo_is_rejected_where_supported(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO creation is not supported on this platform")
        with tempfile.TemporaryDirectory() as td:
            fifo = os.path.join(td, "pipe")
            os.mkfifo(fifo)
            self.assertEqual(load_source(td, "pipe").status, "not_a_file")

    def test_broken_symlink_is_not_a_silent_success(self):
        with tempfile.TemporaryDirectory() as td:
            link = os.path.join(td, "broken.py")
            try:
                os.symlink(os.path.join(td, "missing.py"), link)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are not available for this user")
            result = load_source(td, "broken.py").status
            self.assertIn(result, ("missing", "path_rejected"))

    def test_internal_symlink_behavior_is_platform_dependent(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "src"), exist_ok=True)
            _write(os.path.join(td, "src", "real.py"))
            link = os.path.join(td, "alias.py")
            try:
                os.symlink(os.path.join(td, "src", "real.py"), link)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are not available for this user")
            # The result depends on whether O_NOFOLLOW is available. Both
            # outcomes are explicit and neither executes the target.
            self.assertIn(load_source(td, "alias.py").status, ("ok", "path_rejected"))

    def test_hardlink_is_not_detected_as_escape(self):
        with tempfile.TemporaryDirectory() as td:
            outside = tempfile.mkdtemp(prefix="chaosmind-hardlink-")
            try:
                outside_file = os.path.join(outside, "secret.py")
                _write(outside_file, "def secret(): return 1\n")
                link = os.path.join(td, "hardlink.py")
                try:
                    os.link(outside_file, link)
                except (OSError, NotImplementedError):
                    self.skipTest("hardlinks are not supported in this environment")
                # A hardlink has no path-level marker. This test documents the
                # supported threat-model limitation rather than claiming safety.
                self.assertEqual(load_source(td, "hardlink.py").status, "ok")
            finally:
                import shutil
                shutil.rmtree(outside, ignore_errors=True)

    def test_parse_source_rejects_directory(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "subdir"))
            self.assertEqual(parse_source(td, "subdir").status, "not_a_file")


if __name__ == "__main__":
    unittest.main()
