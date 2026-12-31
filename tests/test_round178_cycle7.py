from __future__ import annotations

import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
DESIGN_DIR = ROOT / "docs" / "evidence" / "design01"
AFTER = DESIGN_DIR / "after"
GALLERY = DESIGN_DIR / "gallery.html"
REVIEW = ROOT / "docs" / "DESIGN_AFTER_REVIEW_0.1.0.md"


class _GalleryParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.images: list[str] = []
        self.scripts: int = 0
        self.external: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        amap = dict(attrs)
        if tag == "script":
            self.scripts += 1
        if tag == "img":
            src = amap.get("src") or ""
            self.images.append(src)
            if src.startswith(("http://", "https://")):
                self.external.append(src)
        if tag == "link" and (amap.get("href") or "").startswith(("http://", "https://")):
            self.external.append(amap["href"] or "")


class TestRound178Cycle7(unittest.TestCase):
    def test_mobile_header_css_single_scroll_row_and_spacing(self):
        css = (SITE / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertIn("flex-wrap: nowrap;", css)
        self.assertIn("overflow-x: auto;", css)
        self.assertIn("border-color: var(--color-border);", css)
        self.assertIn("gap: var(--space-3);", css)

    def test_cycle7_fixes_in_app_sources(self):
        index = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn("<h1>Investigations</h1>", index)
        # Design-02 Cycle 2 (Round 183) simplified the Projects heading from "Your projects" to "Projects".
        self.assertIn("<h1>Projects</h1>", index)
        self.assertIn('id="execution-create-request" name="request" class="mono"', index)
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("operationLabel(name)", app)
        self.assertIn("var fadeClear = 48;", app)
        self.assertIn("plainInvestigationTitle(inv)", app)
        self.assertIn('text: "Public projects"', app)
        css = (STATIC / "styles.css").read_text(encoding="utf-8")
        self.assertIn("scroll-padding-right: 52px;", css)

    def test_gallery_is_self_contained_and_every_image_exists(self):
        self.assertTrue(GALLERY.is_file())
        parser = _GalleryParser()
        parser.feed(GALLERY.read_text(encoding="utf-8"))
        self.assertEqual(parser.scripts, 0)
        self.assertEqual(parser.external, [])
        self.assertGreaterEqual(len(parser.images), 40)
        for rel in parser.images:
            self.assertTrue((DESIGN_DIR / rel).is_file(), f"missing gallery image: {rel}")

    def test_after_review_covers_all_26_surfaces(self):
        text = REVIEW.read_text(encoding="utf-8")
        self.assertIn("PASS WITH DOCUMENTED LIMITATIONS", text)
        for i in range(1, 27):
            self.assertRegex(text, rf"\|\s*{i}\s*\|")

    def test_after_capture_meta_and_390_header_geometry(self):
        meta_path = AFTER / "CAPTURE_META.json"
        if not meta_path.is_file():
            self.skipTest("after CAPTURE_META.json not yet generated")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta["checks"]["surface_count"], 26)
        self.assertEqual(meta["checks"]["screenshot_count"], 99)
        self.assertTrue(meta["checks"]["unique_screenshots"])
        for shot in meta["screenshots"]:
            if shot["viewport"].startswith(("390x", "1024x")):
                self.assertEqual(shot["horizontal_overflow_px"], 0, shot["file"])
        for page_name, geom in meta["checks"]["site_390_header_geometry"].items():
            self.assertGreaterEqual(geom["minTopRowGap"], 8, page_name)
            self.assertGreaterEqual(geom["minLinkGap"], 8, page_name)
            self.assertEqual(geom["uniqueLinkRows"], 1, page_name)
            self.assertTrue(geom["linksInsideVertically"], page_name)


if __name__ == "__main__":
    unittest.main()
