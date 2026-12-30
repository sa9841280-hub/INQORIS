from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "docs" / "release_manifest.json"
INSTALLER = ROOT / "dist" / "INQORIS-Setup-0.1.0rc9-x64.exe"
CHECKER = ROOT / "scripts" / "check_release_consistency.py"


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class TestRound155Installer(unittest.TestCase):
    @unittest.skipUnless(INSTALLER.is_file(), "installer artifact not present")
    def test_installer_matches_manifest(self):
        self.assertTrue(INSTALLER.is_file(), "installer artifact missing")
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        locals_ = manifest["artifacts"]["local"]
        entry = next((a for a in locals_ if a["filename"] == INSTALLER.name), None)
        self.assertIsNotNone(entry, "installer not in manifest")
        self.assertEqual(entry["size_bytes"], INSTALLER.stat().st_size)
        self.assertEqual(entry["sha256"], sha256_file(INSTALLER))

    @unittest.skipUnless(INSTALLER.is_file(), "installer artifact not present")
    def test_release_consistency_checker(self):
        result = subprocess.run(
            [sys.executable, str(CHECKER)],
            cwd=ROOT, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


    def test_installer_entry_well_formed(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        locals_ = manifest["artifacts"]["local"]
        entry = next((a for a in locals_ if a.get("filename") == "INQORIS-Setup-0.1.0rc9-x64.exe"), None)
        self.assertIsNotNone(entry)
        self.assertTrue(entry.get("filename"))
        self.assertTrue(entry.get("role"))
        self.assertTrue(entry.get("note"))
        self.assertGreater(entry.get("size_bytes", 0), 0)
        self.assertEqual(len(entry.get("sha256", "")), 64)

