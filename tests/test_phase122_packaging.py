"""Round 122 Windows packaging tests (no built binary required)."""

from __future__ import annotations

import unittest
from pathlib import Path

from chaosmind import __version__


ROOT = Path(__file__).resolve().parents[1]


class TestPhase122Packaging(unittest.TestCase):
    def test_spec_references_entry_point_and_static_assets(self):
        spec = (ROOT / "packaging" / "inqoris.spec").read_text(encoding="utf-8")
        self.assertIn("inqoris_entry.py", spec)
        self.assertIn("chaosmind/collab/static", spec)

    def test_build_script_writes_zip_and_checksums(self):
        script = (ROOT / "packaging" / "build_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("Compress-Archive", script)
        self.assertIn("SHA256SUMS.txt", script)
        self.assertIn("-x64-portable.zip", script)
        self.assertIn("README-FIRST.txt", script)

    def test_readme_states_unsigned_and_data_folder(self):
        script = (ROOT / "packaging" / "build_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("unsigned", script.lower())
        self.assertIn("%LOCALAPPDATA%", script)
        self.assertIn("Unknown publisher", script)
        self.assertIn("Database, session secret, keys", script)

    def test_version_in_spec_matches_package_version(self):
        spec = (ROOT / "packaging" / "inqoris.spec").read_text(encoding="utf-8")
        self.assertIn("from chaosmind import __version__", spec)
        self.assertIn("APP_VERSION = __version__", spec)
        version_info = (ROOT / "packaging" / "version_info.txt").read_text(encoding="utf-8")
        self.assertIn(__version__, version_info)


if __name__ == "__main__":
    unittest.main()
