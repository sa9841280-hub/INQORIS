"""Round 194 / INQORIS DESIGN-03 Cycle 9: monochrome corrections and responsive layout."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
EVIDENCE = ROOT / "docs" / "evidence" / "design03" / "cycle9"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class ResponsiveMonochromeCycle9Tests(unittest.TestCase):
    def test_cycle9_corrections_remove_accent_glow_and_tint(self) -> None:
        css = _read("styles.css")
        self.assertNotIn("var(--color-focus-ring)", css)
        self.assertNotIn("background: var(--color-accent-soft);", css)
        self.assertIn(".palette-item:hover, .palette-item.active {\n  background: var(--color-surface-muted);", css)
        self.assertIn(".switch input:checked + .switch-track { background: var(--color-text); }", css)
        self.assertIn("outline: 2px solid var(--color-focus-visible);", css)

    def test_cycle9_responsive_css_contract(self) -> None:
        css = _read("styles.css")
        block = css[css.index("DESIGN-03 Cycle 9:") :]
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", block), [])
        self.assertNotIn("gradient", block.lower())
        self.assertNotIn("box-shadow", block.lower())
        for needle in (
            "max-width: 1280px;",
            "text-overflow: ellipsis;",
            "@media (max-width: 1099px)",
            "@media (max-width: 1280px)",
            "@media (max-width: 1279px)",
            ".project-files-host",
            "overflow-x: auto;",
            "overflow-x: clip;",
            ".split-pane-tabs",
            "flex-wrap: wrap;",
        ):
            self.assertIn(needle, block)

    def test_cycle9_shell_overlay_sidebar_wiring(self) -> None:
        js = _read("shell.js")
        for needle in (
            "var OVERLAY_BREAKPOINT = 1280;",
            "function isNarrowDesktop()",
            "function openOverlaySidebar()",
            "function syncSidebarForViewport()",
            "openOverlaySidebar: openOverlaySidebar",
        ):
            self.assertIn(needle, js)

    def test_cycle9_capture_meta_proves_corrections_and_responsive(self) -> None:
        meta_path = EVIDENCE / "CAPTURE_META.json"
        self.assertTrue(meta_path.exists(), "run scripts/round194_design03_cycle9.py first")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta.get("cycle"), "DESIGN-03 Cycle 9")
        self.assertEqual(meta.get("console_errors"), 0, meta.get("console_error_messages"))

        needed = [
            "home-1920.png",
            "home-1024-text-large.png",
            "overlay-sidebar-dark-1280.png",
            "focus-ring-monochrome-1366.png",
            "command-palette-neutral-1366.png",
        ]
        for w in (1024, 1280, 1366):
            for stem in ("home", "settings-appearance", "operations", "result", "split"):
                needed.append(f"{stem}-{w}.png")
        files = {item["file"].split("/")[-1] for item in meta["screenshots"]}
        for name in needed:
            self.assertIn(name, files)
            self.assertTrue((EVIDENCE / name).exists(), name)
        for shot in meta["screenshots"]:
            self.assertEqual(shot["overflow_px"], 0, shot["file"])

        corr = meta["checks"]["corrections"]
        self.assertTrue(corr["box_shadow_none"], corr)
        self.assertTrue(corr["all_monochrome"], corr)
        self.assertEqual(corr["light_focus"]["outlineColor"], "rgb(37, 37, 37)")
        self.assertEqual(corr["light_focus"]["outlineWidth"], "2px")
        self.assertEqual(corr["light_focus"]["outlineOffset"], "2px")
        self.assertEqual(corr["dark_focus"]["outlineColor"], "rgb(243, 244, 246)")

        sizes = meta["checks"]["sizes"]
        self.assertEqual(sizes["1024x768"]["home"]["sidebarWidth"], 60)
        self.assertEqual(sizes["1280x800"]["home"]["sidebarWidth"], 264)
        self.assertEqual(sizes["1366x768"]["home"]["sidebarWidth"], 264)
        self.assertEqual(sizes["1920x1080"]["home"]["sidebarWidth"], 264)
        for k, val in sizes.items():
            self.assertEqual(val["max_overflow"], 0, k)

        ov1024 = meta["checks"]["overlay_1024"]
        self.assertTrue(ov1024["overlaid_without_push"])
        self.assertTrue(ov1024["closed_on_escape"])
        self.assertTrue(ov1024["closed_on_backdrop"])

        ov1280 = meta["checks"]["overlay_1280_dark"]
        self.assertTrue(ov1280["drawer_open"])
        self.assertEqual(ov1280["overflow_px"], 0)


if __name__ == "__main__":
    unittest.main()
