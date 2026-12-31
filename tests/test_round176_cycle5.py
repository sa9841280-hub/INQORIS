from __future__ import annotations

import json
import os
import re
import unittest
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "src", "chaosmind", "collab", "static")
EVIDENCE = os.path.join(ROOT, "docs", "evidence", "design01", "cycle5")


def _read(name: str) -> str:
    with open(os.path.join(STATIC, name), encoding="utf-8") as handle:
        return handle.read()


class _SidebarParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_sidebar = False
        self.sidebar_depth = 0
        self.open_buttons = 0
        self.close_buttons = 0
        self.control_stack: list[str] = []
        self.orphan_svgs = 0
        self.nav_labels: list[str] = []
        self.in_nav_label = False
        self.current_label: list[str] = []
        self.data_views: list[str] = []
        self.button_items: list[tuple[str | None, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "aside" and attr_map.get("id") == "sidebar":
            self.in_sidebar = True
            self.sidebar_depth = 1
            return
        if not self.in_sidebar:
            return
        self.sidebar_depth += 1
        if tag == "button":
            self.open_buttons += 1
            self.control_stack.append("button")
            if "data-view" in attr_map:
                self.data_views.append(attr_map["data-view"] or "")
                self.button_items.append((attr_map.get("data-view"), attr_map.get("data-preset-operation")))
        elif tag == "a":
            self.control_stack.append("a")
        elif tag == "svg":
            if not self.control_stack:
                self.orphan_svgs += 1
        elif tag == "span" and "nav-label" in (attr_map.get("class") or "").split():
            self.in_nav_label = True
            self.current_label = []

    def handle_data(self, data: str) -> None:
        if self.in_sidebar and self.in_nav_label:
            self.current_label.append(data)

    def handle_endtag(self, tag: str) -> None:
        if not self.in_sidebar:
            return
        if tag == "span" and self.in_nav_label:
            self.nav_labels.append("".join(self.current_label).strip())
            self.in_nav_label = False
        if tag == "button":
            self.close_buttons += 1
            if self.control_stack and self.control_stack[-1] == "button":
                self.control_stack.pop()
        elif tag == "a":
            if self.control_stack and self.control_stack[-1] == "a":
                self.control_stack.pop()
        self.sidebar_depth -= 1
        if self.sidebar_depth == 0:
            self.in_sidebar = False


class TestRound176Cycle5(unittest.TestCase):
    # ---------- Defect 1: Sidebar markup integrity ----------
    def test_1_sidebar_markup_has_no_orphan_svg_or_duplicate_reports(self):
        parser = _SidebarParser()
        parser.feed(_read("index.html"))
        self.assertEqual(parser.open_buttons, parser.close_buttons)
        self.assertEqual(parser.orphan_svgs, 0)
        self.assertEqual(parser.nav_labels.count("Reports"), 1)
        # Every nav button has a unique (data-view, data-preset-operation) pair.
        self.assertEqual(len(parser.button_items), len(set(parser.button_items)))
        self.assertGreaterEqual(len(parser.nav_labels), 8)

    # ---------- Defect 2: Tab strip overflow affordances ----------
    def test_2_tab_strip_scroll_fade_and_overflow_menu(self):
        index = _read("index.html")
        for element_id in ("doc-tab-strip", "doc-tab-scroll", "doc-tab-fade", "doc-tab-more", "doc-tab-menu"):
            self.assertIn(f'id="{element_id}"', index)
        app = _read("app.js")
        for snippet in ("updateDocTabOverflow", "scrollActiveDocTabIntoView", "doc-tab-scroll", "doc-tab-fade", "doc-tab-more"):
            self.assertIn(snippet, app)
        css = _read("styles.css")
        for selector in (".doc-tab-scroll", ".doc-tab-fade", ".doc-tabs-more", ".doc-tabs-menu"):
            self.assertIn(selector, css)

    # ---------- Defect 3: Distinguishable Results rows ----------
    def test_3_results_rows_show_real_short_id_and_seconds(self):
        ops = _read("opsView.js")
        self.assertIn("function timeWithSecondsEl", ops)
        self.assertIn('second: "2-digit"', ops)
        self.assertIn("result-run-ref", ops)
        self.assertIn('String(row.id).slice(0, 6)', ops)

    # ---------- Defect 4: Lone Home tab hidden consistently ----------
    def test_4_lone_home_tab_hidden_consistently(self):
        app = _read("app.js")
        self.assertIn('var onlyHome = docTabs.tabs.length <= 1', app)
        self.assertIn('strip.classList.toggle("hidden", onlyHome);', app)

    # ---------- Defect 5: Plain cancel wording & Active sessions spacing ----------
    def test_5_plain_cancel_wording_and_sessions_spacing(self):
        ops = _read("opsView.js")
        self.assertIn("This operation runs to completion. You cannot cancel it.", ops)
        self.assertNotIn("The backend has no cancel action", ops)
        css = _read("styles.css")
        self.assertIn("#security h3:not(:first-child)", css)

    # ---------- Cycle 5: Command palette, shortcuts sheet, reduced motion, settings Cancel ----------
    def test_command_palette_and_shortcuts_sheet_match_wired_handlers(self):
        index = _read("index.html")
        for element_id in ("command-palette", "palette-input", "palette-results", "palette-status",
                           "shortcuts-dialog", "shortcut-list", "profile-menu-btn", "profile-menu",
                           "profile-shortcuts-btn"):
            self.assertIn(f'id="{element_id}"', index)
        palette = _read("palette.js")
        for snippet in ('key === "k"', 'key === "w"', 'key === "o"', 'event.key === ","',
                        "ArrowDown", "ArrowUp", "Enter", "Escape",
                        "openProjectFromPalette", "closeActiveDocTab", "showShortcuts"):
            self.assertIn(snippet, palette)
        self.assertNotIn("innerHTML", palette)
        self.assertNotIn("console.log", palette)
        shell = _read("shell.js")
        self.assertIn('evt.key === "b"', shell)
        with open(os.path.join(ROOT, "src", "chaosmind", "collab", "server.py"), encoding="utf-8") as handle:
            server = handle.read()
        self.assertIn('"/static/palette.js"', server)

    def test_settings_cancel_buttons_and_reduced_motion(self):
        index = _read("index.html")
        for btn_id in ("cancel_profile", "cancel_password", "cancel_theme", "cancel_api_key",
                       "cancel_storage", "cancel_concurrency"):
            self.assertIn(f'id="{btn_id}"', index)
        settings_js = _read("settingsView.js")
        for btn_id in ("cancel_profile", "cancel_password", "cancel_theme", "cancel_storage", "cancel_concurrency"):
            self.assertIn(btn_id, settings_js)
        self.assertIn("setButtonBusy", settings_js)
        css = _read("styles.css")
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertNotIn("=======", css)
        # No hardcoded hex/rgb/hsl colors in styles.css (ignore id selectors like #back-to-projects-btn)
        no_ids = re.sub(r"#[a-zA-Z][\w-]*", "", css)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(", no_ids), [])

    def test_secondary_views_have_no_raw_underscore_option_labels(self):
        index = _read("index.html")
        self.assertNotIn("syntax_error", index)
        self.assertNotIn("missing_required_file", index)
        self.assertNotIn(">under_review<", index)
        self.assertNotIn(">evidence_supported<", index)
        self.assertNotIn(">independently_validated<", index)
        self.assertIn('aria-label="Key scope"', index)

    # ---------- Evidence verification (runs once capture is generated) ----------
    def test_cycle5_evidence_meta(self):
        meta_path = os.path.join(EVIDENCE, "CAPTURE_META.json")
        if not os.path.exists(meta_path):
            self.skipTest("cycle5 CAPTURE_META.json not yet generated")
        with open(meta_path, encoding="utf-8") as handle:
            meta = json.load(handle)
        self.assertTrue(meta["checks"]["unique_screenshots"])
        self.assertEqual(meta["checks"]["screenshot_count"], len(meta["screenshots"]))
        for shot in meta["screenshots"]:
            if shot["viewport"] == "1024x768":
                self.assertEqual(shot["horizontal_overflow_px"], 0)
        for vp in ("1366x768_dark", "1920x1080_dark", "1024x768_dark"):
            sb = meta["checks"]["sidebar_" + vp]
            self.assertEqual(sb["orphanSvgs"], 0)
            self.assertEqual(sb["reportsLabels"], 1)
            self.assertLessEqual(sb["maxSvgW"], 64)
            self.assertLessEqual(sb["maxSvgH"], 48)
            self.assertLessEqual(sb["maxItemH"], 48)
        self.assertTrue(meta["checks"]["tab_overflow"]["overflows"])
        self.assertTrue(meta["checks"]["tab_overflow"]["activeFullyInside"])
        self.assertTrue(meta["checks"]["tab_overflow"]["moreVisible"])
        self.assertTrue(meta["checks"]["settings_lone_home_hidden_dark"])
        self.assertTrue(meta["checks"]["settings_lone_home_hidden_light"])
        self.assertGreaterEqual(meta["checks"]["security_sessions_gap_dark"]["gapPx"], 20)
        self.assertGreaterEqual(meta["checks"]["results_distinguishable_dark"]["unique_refs"], 3)
        self.assertTrue(meta["checks"]["results_distinguishable_dark"]["has_seconds"])
        self.assertNotIn("backend", meta["checks"]["cancel_note_plain"].lower())
        self.assertTrue(meta["checks"]["palette_open"]["inputFocused"])
        self.assertTrue(meta["checks"]["palette_escape_closes"])


if __name__ == "__main__":
    unittest.main()
