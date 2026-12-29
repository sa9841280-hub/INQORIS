"""Release consistency checks for the download page."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import unittest

ROOT = Path(__file__).resolve().parents[1]


class TestReleaseConsistency(unittest.TestCase):
    def test_consistency_check_passes(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "check_release_consistency.py")],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_consistency_check_fails_on_bad_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_site = Path(tmp) / "download.html"
            bad_site.write_text("<p>no checksum here</p>", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "check_release_consistency.py"),
                 "--site", str(bad_site)],
                cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
