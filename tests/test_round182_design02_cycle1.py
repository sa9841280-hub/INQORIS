"""Round 182 / INQORIS-CRISP-DESIGN-02 Cycle 1 focused tests.

Covers the master design token contract and WCAG AA contrast, theme label
accuracy under system/light/dark modes, calm sidebar anatomy and feature
preservation, approved Home launcher and Recent work structure, real health
status indicator, and honest quick-action registry mapping.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chaosmind.collab import operation_catalogue  # noqa: E402


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    vals = []
    for idx in (0, 2, 4):
        c = int(h[idx : idx + 2], 16) / 255.0
        vals.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def _contrast(fg: str, bg: str) -> float:
    l1, l2 = _luminance(fg), _luminance(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


class TestRound182Design02Cycle1(unittest.TestCase):
    def test_token_contract_and_wcag_contrast(self) -> None:
        tokens = _read("tokens.css")
        styles = _read("styles.css")
        for needle in (
            "--color-bg: #0C0D0F;",
            "--color-sidebar-bg: #111216;",
            "--color-surface-input: #191B20;",
            "--color-surface-elevated: #202228;",
            "--color-surface-hover: #252830;",
            "--color-selected-nav: #303544;",
            "--color-text: #F3F4F6;",
            "--color-text-secondary: #A4A8B2;",
            "--color-text-muted: #858B96;",
            "--color-border: #2A2D34;",
            "--color-accent: #6C8BFF;",
            "--color-success: #62D993;",
            "--sidebar-width: 264px;",
            "--sidebar-width-collapsed: 60px;",
            "--radius-launcher: 14px;",
            "--radius-input: 10px;",
        ):
            self.assertIn(needle, tokens)
        for space in (4, 8, 12, 16, 20, 24, 32, 40, 48, 64):
            self.assertIn(f"{space}px;", tokens)
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b", styles), "styles.css must contain zero hex colors")

        # Contrast checks for key dark and light text pairs (WCAG AA >= 4.5:1)
        for fg, bg in (
            ("#F3F4F6", "#0C0D0F"),
            ("#A4A8B2", "#0C0D0F"),
            ("#858B96", "#0C0D0F"),
            ("#F3F4F6", "#111216"),
            ("#F3F4F6", "#303544"),
            ("#858B96", "#202228"),
            ("#6C8BFF", "#0C0D0F"),
            ("#62D993", "#0C0D0F"),
            ("#0B1020", "#6C8BFF"),
            ("#14161A", "#F7F8FA"),
            ("#4B5160", "#F7F8FA"),
            ("#5E6573", "#FFFFFF"),
            ("#2E54CC", "#F7F8FA"),
            ("#FFFFFF", "#2E54CC"),
            ("#187942", "#F7F8FA"),
        ):
            self.assertGreaterEqual(_contrast(fg, bg), 4.5, f"Low contrast {fg} on {bg}")

        # Launcher icon uses white on #6C8BFF (non-text UI graphical object >= 3.0:1)
        self.assertGreaterEqual(_contrast("#FFFFFF", "#6C8BFF"), 3.0)

        # Public site tokens stay in sync with app tokens
        sync_res = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "sync_site_tokens.py"), "--check"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(sync_res.returncode, 0, sync_res.stdout + sync_res.stderr)

    def test_theme_js_reports_true_current_setting_and_reacts_to_os_change(self) -> None:
        theme_js = _read("theme.js")
        harness = r"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(process.argv[1], "utf8");
let osDark = true;
let mediaCb = null;
const store = { "inqoris-theme": "system" };
const classes = new Set();
const attrs = {};
const btn = { textContent: "", attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, addEventListener() {} };
const choices = ["system", "light", "dark"].map(v => ({
  getAttribute(k) { return k === "data-theme-choice" ? v : null; },
  classList: { toggle() {} },
  attrs: {},
  setAttribute(k, val) { this.attrs[k] = val; }
}));
const sandbox = {
  window: {
    matchMedia() {
      return {
        get matches() { return osDark; },
        addEventListener(_e, cb) { mediaCb = cb; }
      };
    }
  },
  document: {
    documentElement: {
      classList: {
        add(...xs) { xs.forEach(x => classes.add(x)); },
        remove(...xs) { xs.forEach(x => classes.delete(x)); },
        contains(x) { return classes.has(x); }
      },
      setAttribute(k, v) { attrs[k] = v; },
      getAttribute(k) { return attrs[k] || null; }
    },
    getElementById(id) { return id === "theme-toggle" ? btn : null; },
    querySelectorAll(sel) { return sel === "[data-theme-choice]" ? choices : []; },
    addEventListener() {}
  },
  localStorage: {
    getItem(k) { return Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null; },
    setItem(k, v) { store[k] = String(v); }
  }
};
vm.runInNewContext(code, sandbox);
const out = {};
out.sysDarkLabel = btn.textContent;
out.sysDarkResolved = attrs["data-theme-resolved"];
osDark = false;
mediaCb();
out.sysLightLabel = btn.textContent;
out.sysLightResolved = attrs["data-theme-resolved"];
osDark = true;
mediaCb();
sandbox.window.InqorisTheme.toggle();
out.afterToggleFromSysDark = store["inqoris-theme"];
out.afterToggleLabel = btn.textContent;
sandbox.window.InqorisTheme.set("dark", true);
out.darkLabel = btn.textContent;
sandbox.window.InqorisTheme.toggle();
out.afterToggleFromDark = store["inqoris-theme"];
console.log(JSON.stringify(out));
"""
        res = subprocess.run(
            ["node", "-e", harness, str(STATIC / "theme.js")],
            capture_output=True,
            text=True,
            check=True,
        )
        import json

        data = json.loads(res.stdout.strip())
        self.assertEqual(data["sysDarkLabel"], "Theme: System (Dark)")
        self.assertEqual(data["sysDarkResolved"], "dark")
        self.assertEqual(data["sysLightLabel"], "Theme: System (Light)")
        self.assertEqual(data["sysLightResolved"], "light")
        self.assertEqual(data["afterToggleFromSysDark"], "light")
        self.assertEqual(data["afterToggleLabel"], "Theme: Light")
        self.assertEqual(data["darkLabel"], "Theme: Dark")
        self.assertEqual(data["afterToggleFromDark"], "light")

    def test_sidebar_matches_reference_and_preserves_existing_views(self) -> None:
        html = _read("index.html")
        sidebar = html[html.index('id="sidebar"') : html.index('id="sidebar-backdrop"')]
        primary = sidebar[sidebar.index("nav-group-primary") : sidebar.index("sidebar-pinned-section")]
        labels = re.findall(r'<span class="nav-label">([^<]+)</span>', primary)
        self.assertEqual(labels, ["Home", "Projects", "Operations", "Workflows", "Reports", "History"])
        self.assertIn('id="sidebar-search-btn"', sidebar)
        self.assertIn("Ctrl K", sidebar)
        self.assertIn("Pinned projects", sidebar)
        self.assertIn('id="sidebar-pinned-list"', sidebar)
        self.assertIn('id="sidebar-more"', sidebar)
        self.assertIn('id="profile-avatar"', sidebar)
        self.assertIn('data-theme-choice="system"', sidebar)
        self.assertIn('data-theme-choice="light"', sidebar)
        self.assertIn('data-theme-choice="dark"', sidebar)
        # Specialized existing features remain accessible inside More
        for view in (
            "autonomous", "results", "knowledge", "organizations", "invitations",
            "notifications", "diagnostics", "templates", "reviews", "relationships",
            "network", "federation", "ai", "search",
        ):
            self.assertIn(f'data-view="{view}"', sidebar)

    def test_home_launcher_quick_actions_recent_work_and_no_fake_names(self) -> None:
        html = _read("index.html")
        app_js = _read("app.js")
        home = html[html.index('id="view-discover"') : html.index('id="view-projects"')]
        self.assertIn("What would you like to run?", home)
        self.assertIn('placeholder="Find an operation..."', home)
        self.assertIn('id="home-launcher-project"', home)
        self.assertIn('id="home-launcher-attach-btn"', home)
        self.assertIn('id="home-launcher-file"', home)
        self.assertIn('id="home-launcher-run"', home)
        self.assertIn("Recent work", home)
        self.assertIn("View all", home)
        self.assertIn('id="home-recent-empty"', home)

        # Quick actions map only to real registered operations in operation_catalogue.py
        known_ops = {entry["name"] for entry in operation_catalogue.CATALOGUE}
        quick_ops = re.findall(r'data-quick-op="([^"]+)"', home)
        self.assertEqual(len(quick_ops), 3)
        for op_name in quick_ops:
            self.assertIn(op_name, known_ops)
        self.assertIn("Project diagnostics", home)
        self.assertIn("Review code", home)
        self.assertIn("Analyze logs", home)
        self.assertIn('data-quick-focus="log_file"', home)

        # Illustrative names from the reference image are never hardcoded
        for sample in ("Austin Sakthivel", "Checkout Service", "Payments API"):
            self.assertNotIn(sample, home)
            self.assertNotIn(sample, html)

        # Real health-backed connection status
        self.assertIn('id="workspace-status"', html)
        self.assertIn('fetch("/api/health"', app_js)
        self.assertIn('setWorkspaceStatus("disconnected"', app_js)
        self.assertIn('setWorkspaceStatus("connected"', app_js)
        self.assertNotIn("innerHTML", app_js)


if __name__ == "__main__":
    unittest.main()
