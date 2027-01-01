"""Round 193 / INQORIS DESIGN-03 Cycle 8: motion, focus rings and keyboard interaction."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
EVIDENCE = ROOT / "docs" / "evidence" / "design03" / "cycle8"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class MotionInteractionCycle8Tests(unittest.TestCase):
    def test_cycle8_motion_and_focus_tokens(self) -> None:
        tokens = _read("tokens.css")
        for needle in (
            "--motion-fast: 120ms;",
            "--motion-base: 160ms;",
            "--motion-slow: 220ms;",
            "--ease-out: cubic-bezier(0.22, 1, 0.36, 1);",
            "--ease-in-out: cubic-bezier(0.4, 0, 0.2, 1);",
            "--color-focus-visible: #252525;",
            "--color-focus-visible: #F3F4F6;",
            "--motion-fast: 0ms;",
            "--motion-base: 0ms;",
            "--motion-slow: 0ms;",
        ):
            self.assertIn(needle, tokens)
        site_tokens = (ROOT / "site" / "assets" / "tokens.css").read_text(encoding="utf-8")
        self.assertIn(tokens.strip(), site_tokens)

    def test_cycle8_css_contract_no_forbidden_literals_or_layout_anim(self) -> None:
        css = _read("styles.css")
        block = css[css.index("DESIGN-03 Cycle 8:") :]
        no_comments = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", no_comments), [])
        self.assertNotIn("gradient", block.lower())
        self.assertNotIn("box-shadow", block.lower())
        # Must not animate width/height/top/left inside transition declarations.
        for prop_match in re.findall(r"transition\s*:([^;]+);", no_comments):
            for forbidden in ("width", "height", "top", "left"):
                self.assertNotRegex(prop_match, rf"\b{forbidden}\b", f"forbidden animated property in {prop_match}")
        for needle in (
            "var(--motion-fast)",
            "var(--motion-base)",
            "var(--ease-out)",
            "var(--ease-in-out)",
            "var(--color-focus-visible)",
            "outline: 2px solid var(--color-focus-visible);",
            "outline-offset: 2px;",
            "html.reduce-motion *,",
            "transition: none !important;",
            "animation: none !important;",
            "@media (prefers-reduced-motion: reduce)",
            ".settings-v7-theme-tile:has(.settings-v7-theme-input:focus-visible)",
            "d03-c8-popover-in",
            "d03-c8-palette-in",
            "d03-c8-card-open",
        ):
            self.assertIn(needle, block)

    def test_cycle8_js_keyboard_and_focus_wiring(self) -> None:
        settings_js = _read("settingsView.js")
        for needle in (
            "wireRadioGroupKeyboard",
            'btn.setAttribute("tabindex", on ? "0" : "-1");',
            'wireRadioGroupKeyboard("[data-text-size-choice]"',
            'wireRadioGroupKeyboard("[data-density-choice]"',
            'event.key === "ArrowRight"',
            'event.key === "ArrowLeft"',
            'event.key === "Home"',
            'event.key === "End"',
        ):
            self.assertIn(needle, settings_js)

        palette_js = _read("palette.js")
        for needle in (
            "paletteTrigger",
            "shortcutsTrigger",
            "function trapFocus(",
            "trapFocus(openSheet, event)",
            "closeProfileMenu(true)",
            'event.key === "Escape"',
        ):
            self.assertIn(needle, palette_js)

        shell_js = _read("shell.js")
        for needle in (
            "var modalTrigger = document.activeElement;",
            "function modalFocusables()",
            'if (evt.key === "Tab")',
        ):
            self.assertIn(needle, shell_js)

        app_js = _read("app.js")
        for needle in (
            "function topbarMenuItems()",
            "closeTopbarMenu(true)",
            'topbarOverflowMenu.addEventListener("keydown"',
            'divider.addEventListener("keydown"',
            'event.key === "Escape"',
        ):
            self.assertIn(needle, app_js)

    def test_cycle8_capture_meta_proves_motion_and_keyboard(self) -> None:
        meta_path = EVIDENCE / "CAPTURE_META.json"
        self.assertTrue(meta_path.exists(), "run scripts/round193_design03_cycle8.py first")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta.get("cycle"), "DESIGN-03 Cycle 8")
        self.assertEqual(meta.get("console_errors"), 0, meta.get("console_error_messages"))

        needed = []
        for stem in (
            "sidebar-hover-active",
            "settings-tab-selection",
            "theme-tile-hover",
            "focus-ring",
            "overflow-menu-open",
            "command-palette-open",
            "finding-card-expanded",
            "split-divider-focused",
        ):
            needed.extend([f"{stem}-1366.png", f"{stem}-1920.png"])
        files = {item["file"].split("/")[-1] for item in meta["screenshots"]}
        for name in needed:
            self.assertIn(name, files)
            self.assertTrue((EVIDENCE / name).exists(), name)
        for shot in meta["screenshots"]:
            self.assertEqual(shot["overflow_px"], 0, shot["file"])

        motion = meta["checks"]["motion"]
        self.assertTrue(motion["normal_nonzero"], motion["normal"])
        self.assertTrue(motion["reduce_motion_zero"], motion["reduce_motion"])

        kb = meta["checks"]["keyboard"]
        self.assertTrue(kb["sidebar_collapse"]["collapsed_class"])
        self.assertGreater(kb["sidebar_collapse"]["width_expanded"], kb["sidebar_collapse"]["width_collapsed"])
        self.assertEqual(kb["settings_tabs"]["sequence"], ["appearance", "account", "shortcuts", "notifications", "general"])
        self.assertEqual(kb["settings_tabs"]["focus_ring"]["outlineColor"], "rgb(37, 37, 37)")
        self.assertEqual(kb["settings_tabs"]["focus_ring"]["outlineWidth"], "2px")
        self.assertEqual(kb["dark_focus_ring"]["outlineColor"], "rgb(243, 244, 246)")
        self.assertEqual(kb["theme_tiles"]["after_right"], "dark")
        self.assertEqual(kb["theme_tiles"]["after_left"], "light")
        self.assertEqual(kb["segmented_controls"]["text_size_after_right"]["px"], "18px")
        self.assertEqual(kb["segmented_controls"]["text_size_after_home"]["px"], "14px")
        self.assertEqual(kb["segmented_controls"]["density_after_right"], "compact")
        self.assertTrue(kb["reduce_motion_switch"]["on"])
        self.assertFalse(kb["reduce_motion_switch"]["off"])
        self.assertNotEqual(kb["finding_card"]["initial_open"], kb["finding_card"]["after_enter"])
        self.assertNotEqual(kb["finding_card"]["after_enter"], kb["finding_card"]["after_space"])
        self.assertTrue(kb["topbar_overflow_menu"]["closed"])
        self.assertEqual(kb["topbar_overflow_menu"]["returned_focus_id"], "topbar-overflow-btn")
        self.assertTrue(kb["project_overflow_menu"]["closed"])
        self.assertIn("project-more-btn", kb["project_overflow_menu"]["returned_focus_class"])
        self.assertTrue(kb["command_palette"]["opened"])
        self.assertTrue(kb["command_palette"]["tab_trapped"])
        self.assertTrue(kb["command_palette"]["closed"])
        self.assertEqual(kb["command_palette"]["returned_focus_id"], "topbar-overflow-btn")
        self.assertTrue(kb["shortcuts_dialog"]["tab_trapped"])
        self.assertTrue(kb["shortcuts_dialog"]["closed"])
        self.assertEqual(kb["shortcuts_dialog"]["returned_focus_id"], "profile-menu-btn")
        self.assertGreater(kb["split_divider"]["after_right"], kb["split_divider"]["before"])
        self.assertLess(kb["split_divider"]["after_left"], kb["split_divider"]["after_right"])
        self.assertTrue(kb["sidebar_focus"]["tabbed_into_sidebar"])


if __name__ == "__main__":
    unittest.main()
