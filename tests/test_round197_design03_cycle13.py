"""Round 197 / INQORIS DESIGN-03 Cycle 13: closure checks.

Covers:
- First-run `#first-run-theme` defaults to `light` while preserving saved
  `dark` / `system` preferences and `system` support.
- `docs/DESIGN_03_AUDIT.md` individually disposes every remaining P2/P3 item
  (`D-01`..`D-08`, `D-09`, `D-10`, `D-13`, `D-14`, `D-18`, `D-19`, `D-20`, `D-21`).
- Cycle 13 DPI-aware desktop capture metadata and E2E workflow evidence.
"""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
EVIDENCE = ROOT / "docs" / "evidence" / "design03" / "cycle13"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class Design03Cycle13ClosureTests(unittest.TestCase):
    def test_first_run_theme_defaults_to_light_and_preserves_saved(self) -> None:
        html = _read("index.html")
        self.assertIn(
            '<select id="first-run-theme"><option value="light" selected>Light</option>'
            '<option value="dark">Dark</option><option value="system">System</option></select>',
            html,
        )
        app_js = _read("app.js")
        self.assertIn('var themeSelect = $("first-run-theme");', app_js)
        self.assertIn("var initialTheme = (window.InqorisTheme && window.InqorisTheme.get) ? window.InqorisTheme.get() : \"light\";", app_js)
        self.assertIn("themeSelect.value = initialTheme;", app_js)
        self.assertIn('var value = themeSelect.value || "light";', app_js)

        # Verify actual Node execution of theme.js default + saved values
        theme_js_path = STATIC / "theme.js"
        script = f"""
const fs = require('fs');
const vm = require('vm');
function runWith(stored) {{
  const store = stored ? {{ 'inqoris-theme': stored }} : {{}};
  const cls = new Set();
  const root = {{
    dataset: {{}},
    attrs: {{}},
    style: {{}},
    setAttribute(k, v) {{ this.attrs[k] = v; }},
    getAttribute(k) {{ return this.attrs[k]; }},
    classList: {{ add(c) {{ cls.add(c); }}, remove(c) {{ cls.delete(c); }}, contains(c) {{ return cls.has(c); }} }}
  }};
  const ctx = {{
    window: {{ matchMedia: () => ({{ matches: false, addEventListener() {{}}, addListener() {{}} }}), addEventListener() {{}}, removeEventListener() {{}} }},
    document: {{ documentElement: root, addEventListener() {{}}, querySelectorAll: () => [], getElementById: () => null }},
    localStorage: {{ getItem: (k) => store[k] || null, setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }}
  }};
  root.removeAttribute = (k) => {{ delete root.attrs[k]; }};
  ctx.window.document = ctx.document;
  ctx.window.localStorage = ctx.localStorage;
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync({json.dumps(str(theme_js_path))}, 'utf8'), ctx);
  return ctx.window.InqorisTheme.get();
}}
console.log(JSON.stringify({{
  fresh: runWith(null),
  savedDark: runWith('dark'),
  savedSystem: runWith('system'),
  savedLight: runWith('light')
}}));
"""
        res = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        data = json.loads(res.stdout.strip())
        self.assertEqual(data["fresh"], "light")
        self.assertEqual(data["savedDark"], "dark")
        self.assertEqual(data["savedSystem"], "system")
        self.assertEqual(data["savedLight"], "light")

    def test_audit_disposes_every_remaining_finding_individually(self) -> None:
        audit = (ROOT / "docs" / "DESIGN_03_AUDIT.md").read_text(encoding="utf-8")
        section = audit[audit.index("## Cycle 13 individual disposition") :]
        for fid in (
            "D-01", "D-02", "D-03", "D-04", "D-05", "D-06", "D-07", "D-08",
            "D-09", "D-10", "D-13", "D-14", "D-18", "D-19", "D-20", "D-21",
        ):
            self.assertIn(f"| {fid} |", section, f"missing individual row for {fid}")
        self.assertIn("Fixed (Cycle 13)", section)

    def test_cycle13_capture_and_e2e_evidence_valid(self) -> None:
        cap_meta_path = EVIDENCE / "CAPTURE_META.json"
        e2e_meta_path = EVIDENCE / "E2E_META.json"
        self.assertTrue(cap_meta_path.exists(), "missing cycle13 CAPTURE_META.json")
        self.assertTrue(e2e_meta_path.exists(), "missing cycle13 E2E_META.json")

        cap = json.loads(cap_meta_path.read_text(encoding="utf-8"))
        self.assertEqual(cap["native_dpi_pct"], 125)
        self.assertTrue(cap["dpi_aware_capture"]["width"] > cap["dpi_unaware_repro"]["width"])
        self.assertTrue((EVIDENCE / "desktop-125pct-dpiaware.png").exists())
        self.assertTrue((EVIDENCE / "desktop-125pct-unaware.png").exists())
        for row in cap["dpr_layout_checks"]:
            self.assertEqual(row["overflow_px"], 0, row)

        e2e = json.loads(e2e_meta_path.read_text(encoding="utf-8"))
        self.assertEqual(e2e["console_errors"], 0, e2e.get("console_error_messages"))
        self.assertEqual(e2e["first_run_theme"]["fresh_default"], "light")
        self.assertEqual(e2e["first_run_theme"]["reloaded_dark"], "dark")
        self.assertEqual(e2e["first_run_theme"]["reloaded_system"], "system")
        self.assertGreaterEqual(e2e["export"]["findings_count"], 1)
        self.assertTrue(e2e["restart_persistence"]["project_survived"])
        self.assertTrue(e2e["restart_persistence"]["execution_survived"])
        self.assertTrue(e2e["restart_persistence"]["theme_survived"])
        self.assertEqual(e2e["shutdown"]["first_rc"], 0)
        self.assertEqual(e2e["shutdown"]["second_rc"], 0)
        self.assertEqual(e2e["shutdown"]["orphans"], 0)


if __name__ == "__main__":
    unittest.main()
