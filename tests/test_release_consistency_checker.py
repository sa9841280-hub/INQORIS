"""Unit tests for the release consistency checker."""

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

CURRENT_COMMIT = "17dcf8aa22af5699b3493afdf00724df64a35188"
VERSION = "0.1.0rc9"
PORTABLE_NAME = "INQORIS-0.1.0rc9-x64-portable.zip"


def sha256_file(path: Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ReleaseConsistencyCheckerTests(unittest.TestCase):
    def make_fixture(self, tmp: Path, *, mutate=None):
        root = tmp / "repo"
        (root / "src" / "chaosmind").mkdir(parents=True)
        (root / "src" / "chaosmind" / "__init__.py").write_text(
            '__version__ = "0.1.0rc9"\n', encoding="utf-8"
        )
        (root / "dist").mkdir()
        portable = root / "dist" / PORTABLE_NAME
        portable.write_bytes(b"portable-bytes")
        (root / "site").mkdir()
        (root / "docs").mkdir()

        manifest = {
            "schema_version": 1,
            "authority": {"document": "docs/release_manifest.json"},
            "current_candidate_version": VERSION,
            "published_release_version": VERSION,
            "current_code_commit": CURRENT_COMMIT,
            "documentation_commits_after_code_head": [CURRENT_COMMIT],
            "release_url": "https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc9",
            "artifacts": {
                "published": [
                    {
                        "name": "Python wheel",
                        "filename": "inqoris-0.1.0rc9-py3-none-any.whl",
                        "role": "published_release_asset",
                        "published_as_release_asset": True,
                        "size_bytes": 3,
                        "sha256": "2" * 64,
                        "release_url": "https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc9",
                    }
                ],
                "local": [
                    {
                        "name": "Windows portable preview",
                        "filename": PORTABLE_NAME,
                        "role": "verified_local_build",
                        "published_as_release_asset": False,
                        "path": f"dist/{PORTABLE_NAME}",
                        "size_bytes": portable.stat().st_size,
                        "sha256": sha256_file(portable),
                        "build_commit": CURRENT_COMMIT,
                        "release_url": "https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc9",
                    }
                ],
            },
            "test_evidence": {
                "command": "tests",
                "tests_run": 10,
                "errors": 0,
                "failures": 0,
                "skipped": 1,
                "status": "passed",
            },
            "ci_workflows": [{"name": "tests", "path": ".github/workflows/tests.yml", "purpose": "tests"}],
            "release_gate_status": {"status": "PASS", "source": "docs/FINAL_VERIFICATION_CRISP_PRODUCT_03.md", "limitations": [], "expiry_condition": "2027-01-02", "chappt_condition": "CHAPPT security review must pass"},
        }
        site = (
            f"Version: {VERSION}. Portable zip: {PORTABLE_NAME}. "
            f"Size: {portable.stat().st_size} bytes. SHA-256: {sha256_file(portable)}. "
            f"release URL https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc9 "
            f"candidate commit {CURRENT_COMMIT}"
        )
        doc = f"Current code HEAD: `{CURRENT_COMMIT}`\nFull suite: Ran 10 tests, OK (skipped=1)\n"

        if mutate:
            mutate(root, manifest, site, doc, portable)

        (root / "docs" / "release_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        (root / "site" / "download.html").write_text(site, encoding="utf-8")
        (root / "docs" / "REVIEW_PACKAGE_0.1.0.md").write_text(doc, encoding="utf-8")
        return root

    def run_checker(self, root: Path, extra=None):
        cmd = [sys.executable, str(CHECKER), "--root", str(root)]
        if extra:
            cmd.extend(extra)
        return subprocess.run(cmd, capture_output=True, text=True)

    def test_real_repository_passes(self):
        cmd = [sys.executable, str(CHECKER)]
        portable = ROOT / "dist" / "INQORIS-0.1.0rc9-x64-portable.zip"
        if not portable.is_file():
            cmd.append("--allow-missing-local-artifacts")
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_conflicting_candidate_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            def mutate(root, manifest, site, doc, portable):
                doc[0:0]
            # Rebuild doc with stale commit.
            def mutate2(root, manifest, site, doc, portable):
                pass
            root = self.make_fixture(Path(tmp), mutate=None)
            (root / "docs" / "STALE.md").write_text("Commit: 0000000000000000000000000000000000000000\n", encoding="utf-8")
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("stale candidate commit", result.stdout + result.stderr)

    def test_wrong_artifact_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)

            def mutate_manifest(path):
                data = json.loads(path.read_text())
                data["artifacts"]["local"][0]["size_bytes"] += 1
                path.write_text(json.dumps(data, indent=2))

            mutate_manifest(root / "docs" / "release_manifest.json")
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("size", result.stdout + result.stderr)

    def test_wrong_artifact_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)
            data = json.loads((root / "docs" / "release_manifest.json").read_text())
            data["artifacts"]["local"][0]["sha256"] = "0" * 64
            (root / "docs" / "release_manifest.json").write_text(json.dumps(data, indent=2))
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("SHA-256", result.stdout + result.stderr)

    def test_stale_release_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)
            (root / "docs" / "REVIEW_PACKAGE_0.1.0.md").write_text(
                f"Candidate commit: 0000000000000000000000000000000000000000\nPortable zip: {PORTABLE_NAME}\n",
                encoding="utf-8",
            )
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("stale candidate commit", result.stdout + result.stderr)

    def test_missing_download_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)
            site = (root / "site" / "download.html").read_text()
            site = site.replace("https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc9", "https://example.com/missing")
            (root / "site" / "download.html").write_text(site)
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("release URL", result.stdout + result.stderr)

    def test_missing_local_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)
            data = json.loads((root / "docs" / "release_manifest.json").read_text())
            data["artifacts"]["local"][0]["path"] = "dist/does-not-exist.zip"
            (root / "docs" / "release_manifest.json").write_text(json.dumps(data, indent=2))
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("does not exist", result.stdout + result.stderr)

    def test_test_total_pass_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)
            data = json.loads((root / "docs" / "release_manifest.json").read_text())
            data["test_evidence"]["status"] = "reported"
            (root / "docs" / "release_manifest.json").write_text(json.dumps(data, indent=2))
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("describes tests as passed", result.stdout + result.stderr)

    def test_local_artifact_as_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)
            data = json.loads((root / "docs" / "release_manifest.json").read_text())
            data["artifacts"]["local"][0]["published_as_release_asset"] = True
            (root / "docs" / "release_manifest.json").write_text(json.dumps(data, indent=2))
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("local artifact presented as a published asset", result.stdout + result.stderr)

    def test_required_manifest_field_empty_or_null(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)
            data = json.loads((root / "docs" / "release_manifest.json").read_text())
            data["release_gate_status"] = None
            (root / "docs" / "release_manifest.json").write_text(json.dumps(data, indent=2))
            result = self.run_checker(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("non-empty object", result.stdout + result.stderr)

    def test_published_asset_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)
            published_dir = root / "published"
            published_dir.mkdir()
            (published_dir / "inqoris-0.1.0rc9-py3-none-any.whl").write_bytes(b"abc")
            data = json.loads((root / "docs" / "release_manifest.json").read_text())
            data["artifacts"]["published"][0]["sha256"] = "1" * 64
            (root / "docs" / "release_manifest.json").write_text(json.dumps(data, indent=2))
            result = self.run_checker(root, ["--published-assets-dir", str(published_dir)])
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("SHA-256", result.stdout + result.stderr)


    def test_review_package_installer_blocked_contradiction(self):
                with tempfile.TemporaryDirectory() as tmp:
                    root = self.make_fixture(Path(tmp), mutate=None)
                    setup = root / "dist" / "INQORIS-Setup-0.1.0rc9-x64.exe"
                    setup.write_bytes(b"setup-bytes")
                    data = json.loads((root / "docs" / "release_manifest.json").read_text())
                    data["artifacts"]["local"].append({
                        "name": "Windows installer",
                        "filename": "INQORIS-Setup-0.1.0rc9-x64.exe",
                        "role": "verified_local_build",
                        "published_as_release_asset": False,
                        "path": "dist/INQORIS-Setup-0.1.0rc9-x64.exe",
                        "size_bytes": setup.stat().st_size,
                        "sha256": sha256_file(setup),
                    })
                    (root / "docs" / "release_manifest.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
                    (root / "docs" / "REVIEW_PACKAGE_0.1.0.md").write_text(
                        "| C Windows installer | BLOCKED (no compiler) |" + chr(10), encoding="utf-8"
            )
                    result = self.run_checker(root)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("BLOCKED", result.stdout + result.stderr)


    def test_review_package_signing_blocked_outside_table_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_fixture(Path(tmp), mutate=None)
            setup = root / "dist" / "INQORIS-Setup-0.1.0rc9-x64.exe"
            setup.write_bytes(b"setup-bytes")
            data = json.loads((root / "docs" / "release_manifest.json").read_text())
            data["artifacts"]["local"].append({
                "name": "Windows installer",
                "filename": "INQORIS-Setup-0.1.0rc9-x64.exe",
                "role": "verified_local_build",
                "published_as_release_asset": False,
                "path": "dist/INQORIS-Setup-0.1.0rc9-x64.exe",
                "size_bytes": setup.stat().st_size,
                "sha256": sha256_file(setup),
            })
            (root / "docs" / "release_manifest.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
            (root / "docs" / "REVIEW_PACKAGE_0.1.0.md").write_text(
                "Signing is BLOCKED until budget is approved.", encoding="utf-8"
            )
            result = self.run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()

if __name__ == "__main__":
    unittest.main()
