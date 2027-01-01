"""Round 196 / INQORIS DESIGN-03 Cycle 11: independent visual audit fixes."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
EVIDENCE = ROOT / "docs" / "evidence" / "design03" / "cycle11"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class VisualAuditCycle11Tests(unittest.TestCase):
    def test_cycle11_audit_doc_and_fixes_in_source(self) -> None:
        audit = (ROOT / "docs" / "DESIGN_03_AUDIT.md").read_text(encoding="utf-8")
        for needle in ("D-15", "D-16", "D-17", "D-12", "D-11", "3.19:1", "20px"):
            self.assertIn(needle, audit)

        css = _read("styles.css")
        blk = css[css.index("DESIGN-03 Cycle 11:") :]
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", blk), [])
        self.assertNotIn("gradient", blk.lower())
        self.assertNotIn("box-shadow", blk.lower())
        self.assertIn("#view-settings #settings-plan > h2", blk)
        self.assertIn("font-size: 20px;", blk)
        self.assertIn("border-right-color: var(--color-border-strong);", blk)
        self.assertIn("content: attr(title);", blk)

        tokens = _read("tokens.css")
        self.assertIn("--color-border-strong: #606776;", tokens)

        html = _read("index.html")
        for label in ("Home", "Projects", "Operations", "Workflows", "Reports", "History", "Settings", "Account menu"):
            self.assertIn(f'aria-label="{label}"', html)

        ops_js = _read("opsView.js")
        self.assertIn("var ensureProjects =", ops_js)

    def test_cycle11_capture_meta_proves_audit_fixes(self) -> None:
        meta_path = EVIDENCE / "CAPTURE_META.json"
        self.assertTrue(meta_path.exists(), "run scripts/round196_design03_cycle11.py first")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta.get("cycle"), "DESIGN-03 Cycle 11")
        self.assertEqual(meta.get("console_errors"), 0, meta.get("console_error_messages"))

        needed = [
            "raw-json-long-line-1366.png",
            "settings-general-hierarchy-1366.png",
            "settings-dark-borders-1366.png",
            "rail-tooltip-1024.png",
        ]
        for w in (1366, 1920):
            for stem in ("home", "project", "operations", "results-expanded", "split", "settings-appearance"):
                needed.append(f"{stem}-{w}.png")
        files = {item["file"].split("/")[-1] for item in meta["screenshots"]}
        for name in needed:
            self.assertIn(name, files)
            self.assertTrue((EVIDENCE / name).exists(), name)
        for shot in meta["screenshots"]:
            self.assertEqual(shot["overflow_px"], 0, shot["file"])

        checks = meta["checks"]
        self.assertEqual(checks["settings_headings"]["general"], "32px")
        self.assertEqual(checks["settings_headings"]["plan"], "20px")
        self.assertEqual(checks["settings_headings"]["apikeys"], "20px")
        self.assertIn("Checkout service", checks["result_context_text"])
        self.assertTrue(checks["raw_json_long_line"]["scrollsInternally"])
        self.assertEqual(checks["raw_json_long_line"]["pageOverflowPx"], 0)
        self.assertEqual(checks["dark_sidebar_border"], "rgb(96, 103, 118)")
        self.assertGreaterEqual(checks["dark_contrast"]["border_strong_on_surface"], 3.0)
        self.assertGreaterEqual(checks["dark_contrast"]["faint_on_surface"], 4.5)
        self.assertIn("Projects", checks["rail_tooltip_after_content"])
        for entry in checks["rail_aria"]:
            self.assertTrue(entry["ariaLabel"], entry)


if __name__ == "__main__":
    unittest.main()
