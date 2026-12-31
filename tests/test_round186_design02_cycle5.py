"""Round 186 / INQORIS-CRISP-DESIGN-02 Cycle 5 focused tests.

Verifies:
- site tokens match app tokens via scripts/sync_site_tokens.py --check
- site has zero external asset requests and valid local links (including pricing.html)
- gallery.html has zero external requests, zero broken image paths, and excludes reference image
- no committed site page contains Windows user paths or unapproved signed/published claims
- all 20 required numbered final screenshots exist under docs/evidence/design02/final/
"""

from __future__ import annotations

import re
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
GALLERY = ROOT / "docs" / "evidence" / "design02" / "gallery.html"
FINAL_DIR = ROOT / "docs" / "evidence" / "design02" / "final"

EXPECTED_FINAL = [
    "01-home-dark.png", "02-home-light.png", "03-sidebar-collapsed.png", "04-project-workspace.png",
    "05-operations-catalogue.png", "06-folder-selection.png", "07-operation-config.png",
    "08-running-operation.png", "09-completed-operation.png", "10-diagnostics-report.png",
    "11-split-workspace.png", "12-multiple-tabs.png", "13-command-palette.png", "14-settings.png",
    "15-security-settings.png", "16-login.png", "17-registration.png", "18-first-run-onboarding.png",
    "19-website-home.png", "20-website-download.png",
]


class _AssetParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.imgs: list[str] = []
        self.local_links: list[str] = []
        self.external_assets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        amap = dict(attrs)
        for attr in ("src", "href"):
            val = (amap.get(attr) or "").strip()
            if not val:
                continue
            if tag in ("script", "img", "link") and val.startswith(("http://", "https://", "//")):
                self.external_assets.append(val)
            if tag == "img":
                self.imgs.append(val)
            if tag == "a" and not val.startswith(("http://", "https://", "#", "mailto:")):
                self.local_links.append(val.split("#", 1)[0])


class TestRound186Design02Cycle5(unittest.TestCase):
    def test_site_tokens_match_app_tokens(self):
        res = subprocess.run(
            ["python", str(ROOT / "scripts" / "sync_site_tokens.py"), "--check"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_site_pages_no_external_assets_no_paths_no_unapproved_claims(self):
        pages = sorted(SITE.glob("*.html"))
        names = {p.name for p in pages}
        for required in ("index.html", "download.html", "docs.html", "privacy.html", "feedback.html", "pricing.html"):
            self.assertIn(required, names)

        for page in pages:
            html = page.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", html, page.name)
            self.assertNotRegex(html, r"[A-Za-z]:\\Users\\", f"Windows user path leaked in {page.name}")
            self.assertNotIn("C:/Users/", html, page.name)
            parser = _AssetParser()
            parser.feed(html)
            self.assertEqual(parser.external_assets, [], f"external asset in {page.name}: {parser.external_assets}")
            for img in parser.imgs:
                self.assertTrue((SITE / img).is_file(), f"missing site image {img} in {page.name}")
            for link in parser.local_links:
                if link:
                    self.assertTrue((SITE / link).is_file(), f"broken local link {link} in {page.name}")

        dl = (SITE / "download.html").read_text(encoding="utf-8").lower()
        self.assertIn("unsigned", dl)
        self.assertIn("local portable preview", dl)
        self.assertIn("windows 10 or 11", dl)
        self.assertIn("webview2", dl)
        self.assertIn("not code-signed", dl)
        self.assertIn("not production ready", dl)

        pr = (SITE / "pricing.html").read_text(encoding="utf-8").lower()
        self.assertIn("billing is not enabled in this release", pr)
        self.assertIn("no payment is taken", pr)

    def test_in_repo_gallery_self_contained_no_broken_images_no_reference(self):
        self.assertTrue(GALLERY.is_file(), "gallery.html missing")
        html = GALLERY.read_text(encoding="utf-8")
        self.assertNotIn("approved-reference", html)
        self.assertNotRegex(html, r"[A-Za-z]:\\Users\\")
        parser = _AssetParser()
        parser.feed(html)
        self.assertEqual(parser.external_assets, [], f"external asset in gallery: {parser.external_assets}")
        self.assertGreaterEqual(len(parser.imgs), 20)
        for img in parser.imgs:
            self.assertTrue((GALLERY.parent / img).is_file(), f"broken gallery image: {img}")

    def test_twenty_required_final_screenshots_exist(self):
        for fname in EXPECTED_FINAL:
            fpath = FINAL_DIR / fname
            self.assertTrue(fpath.is_file(), f"missing final screenshot: {fname}")
            self.assertGreater(fpath.stat().st_size, 1000, f"tiny/empty screenshot: {fname}")


if __name__ == "__main__":
    unittest.main()
