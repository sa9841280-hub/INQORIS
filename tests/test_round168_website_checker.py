"""Targeted tests for Round 168 website release consistency rules."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts" / "check_release_consistency.py"

CURRENT_COMMIT = "c0d7057509b551f0d5aa707b484961792cd5f592"
VERSION = "0.1.0rc9"
PORTABLE_NAME = "INQORIS-0.1.0rc9-x64-portable.zip"
WHEEL_NAME = "inqoris-0.1.0rc9-py3-none-any.whl"
RELEASE_URL = "https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc9"
WHEEL_URL = "https://github.com/sa9841280-hub/INQORIS/releases/download/v0.1.0rc9/inqoris-0.1.0rc9-py3-none-any.whl"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Round168WebsiteCheckerTests(unittest.TestCase):
    def make_repo(self, tmp: Path) -> Path:
        root = tmp / "repo"
        (root / "src" / "chaosmind").mkdir(parents=True)
        (root / "src" / "chaosmind" / "__init__.py").write_text(
            f'__version__ = "{VERSION}"\n', encoding="utf-8"
        )
        (root / "dist").mkdir()
        portable_bytes = b"portable-bytes"
        (root / "dist" / PORTABLE_NAME).write_bytes(portable_bytes)
        (root / "site" / "assets").mkdir(parents=True)
        (root / "site" / "assets" / "style.css").write_text("body{}\n", encoding="utf-8")
        (root / "docs").mkdir()

        manifest = {
            "schema_version": 1,
            "authority": {"document": "docs/release_manifest.json"},
            "current_candidate_version": VERSION,
            "published_release_version": VERSION,
            "current_code_commit": CURRENT_COMMIT,
            "documentation_commits_after_code_head": [],
            "release_url": RELEASE_URL,
            "artifacts": {
                "published": [
                    {
                        "name": "Python wheel",
                        "filename": WHEEL_NAME,
                        "role": "published_release_asset",
                        "published_as_release_asset": True,
                        "size_bytes": 100,
                        "sha256": "a" * 64,
                        "release_url": RELEASE_URL,
                    }
                ],
                "local": [
                    {
                        "name": "Windows portable preview",
                        "filename": PORTABLE_NAME,
                        "role": "verified_local_build",
                        "published_as_release_asset": False,
                        "path": f"dist/{PORTABLE_NAME}",
                        "size_bytes": len(portable_bytes),
                        "sha256": sha256_bytes(portable_bytes),
                        "build_commit": CURRENT_COMMIT,
                        "release_url": RELEASE_URL,
                    }
                ],
            },
            "test_evidence": {
                "command": "tests",
                "tests_run": 10,
                "errors": 0,
                "failures": 0,
                "skipped": 0,
                "status": "passed",
            },
            "ci_workflows": [{"name": "tests", "path": ".github/workflows/tests.yml"}],
            "release_gate_status": {
                "status": "PASS",
                "source": "docs/FINAL_VERIFICATION_CRISP_PRODUCT_03.md",
                "limitations": [],
                "expiry_condition": "2027-01-02",
                "chappt_condition": "CHAPPT security review must pass",
            },
        }
        (root / "docs" / "release_manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        (root / "site" / "download.html").write_text(
            f'<!DOCTYPE html><html><head><link rel="stylesheet" href="assets/style.css"></head><body>'
            f'<p>Version: {VERSION}. Portable zip: {PORTABLE_NAME}. '
            f'Size: {len(portable_bytes)} bytes. SHA-256: {sha256_bytes(portable_bytes)}. '
            f'Candidate commit {CURRENT_COMMIT}.</p>'
            f'<p>Stable 0.1.0 is planned for 2 January 2027 and is not released.</p>'
            f'<p>The Windows installer is built locally, unsigned, and is not published yet.</p>'
            f'<p><a href="{RELEASE_URL}">Release</a> <a href="{WHEEL_URL}">Wheel</a></p>'
            f'</body></html>',
            encoding="utf-8",
        )
        (root / "site" / "index.html").write_text(
            '<!DOCTYPE html><html><head><link rel="stylesheet" href="assets/style.css"></head><body>'
            '<p>Current pre-release: 0.1.0rc9. The Windows installer is not available for download yet.</p>'
            '<p><a href="download.html">Download</a></p>'
            '</body></html>',
            encoding="utf-8",
        )
        return root

    def run_checker(self, root: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CHECKER), "--root", str(root)],
            capture_output=True,
            text=True,
        )

    def test_clean_fixture_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            result = self.run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_fails_on_stale_version_in_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            (root / "site" / "index.html").write_text(
                "<html><body><p>Version 0.1.0rc8 is available.</p></body></html>",
                encoding="utf-8",
            )
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("0.1.0rc8", result.stdout + result.stderr)

    def test_fails_on_unreleased_stable_version_claimed_as_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            (root / "site" / "index.html").write_text(
                "<html><body><p>Download version 0.1.0 today.</p></body></html>",
                encoding="utf-8",
            )
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("0.1.0", result.stdout + result.stderr)

    def test_fails_on_version_in_link_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            (root / "site" / "index.html").write_text(
                '<html><body><a href="https://example.com/inqoris-0.2.0.whl">Old</a></body></html>',
                encoding="utf-8",
            )
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("0.2.0", result.stdout + result.stderr)

    def test_fails_on_download_link_to_nonexistent_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            page = (root / "site" / "download.html").read_text(encoding="utf-8")
            bad = "https://github.com/sa9841280-hub/INQORIS/releases/download/v0.1.0rc9/INQORIS-Setup-0.1.0rc9-x64.exe"
            page = page.replace("</body>", f'<a href="{bad}">Setup</a></body>')
            (root / "site" / "download.html").write_text(page, encoding="utf-8")
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("not a published release asset", result.stdout + result.stderr)

    def test_fails_on_download_link_to_wrong_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            page = (root / "site" / "download.html").read_text(encoding="utf-8")
            bad = "https://github.com/sa9841280-hub/INQORIS/releases/download/v0.1.0rc9-bad/inqoris-0.1.0rc9-py3-none-any.whl"
            page = page.replace("</body>", f'<a href="{bad}">WrongTag</a></body>')
            (root / "site" / "download.html").write_text(page, encoding="utf-8")
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("points to tag", result.stdout + result.stderr)

    def test_fails_on_missing_local_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            (root / "site" / "index.html").write_text(
                '<html><body><img src="assets/does-not-exist.png" alt="missing"></body></html>',
                encoding="utf-8",
            )
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing local asset", result.stdout + result.stderr)

    def test_fails_when_installer_claimed_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            (root / "site" / "index.html").write_text(
                "<html><body><p>The portable zip is not published, and the Windows installer is published on GitHub.</p></body></html>",
                encoding="utf-8",
            )
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("installer is published", result.stdout + result.stderr)

    def test_fails_when_installer_claimed_available_for_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            (root / "site" / "index.html").write_text(
                "<html><body><p>The Windows installer is available for download.</p></body></html>",
                encoding="utf-8",
            )
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("installer is published or available for download", result.stdout + result.stderr)

    def test_fails_when_installer_linked_as_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(Path(tmp))
            (root / "site" / "index.html").write_text(
                '<html><body><a href="https://example.com/INQORIS-Setup-0.1.0rc9-x64.exe">Get installer</a></body></html>',
                encoding="utf-8",
            )
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("installer download link", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
