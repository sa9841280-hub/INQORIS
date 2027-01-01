"""Round 195 / INQORIS DESIGN-03 Cycle 10: monochrome primary buttons, perf & security."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
EVIDENCE = ROOT / "docs" / "evidence" / "design03" / "cycle10"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class CloseoutCycle10Tests(unittest.TestCase):
    def test_cycle10_monochrome_primary_button_tokens_and_css(self) -> None:
        tokens = _read("tokens.css")
        for needle in (
            "--color-primary-bg: #252525;",
            "--color-primary-hover: #141414;",
            "--color-primary-active: #000000;",
            "--color-primary-fg: #FFFFFF;",
            "--color-primary-bg: #F3F4F6;",
            "--color-primary-hover: #FFFFFF;",
            "--color-primary-active: #E5E7EB;",
            "--color-primary-fg: #14161B;",
        ):
            self.assertIn(needle, tokens)
        css = _read("styles.css")
        self.assertIn(".btn-primary { background: var(--color-primary-bg); color: var(--color-primary-fg); border-color: var(--color-primary-bg); }", css)
        # No non-semantic accent backgrounds/borders/text remain in styles.css
        non_outline_accent = [
            line.strip()
            for line in css.splitlines()
            if ("var(--color-accent" in line or "var(--color-info" in line) and "outline:" not in line
        ]
        self.assertEqual(non_outline_accent, [], non_outline_accent)
        # No hex colors, gradients, or box-shadows in Cycle 9+ rules
        blk = css[css.index("DESIGN-03 Cycle 9:") :]
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", blk), [])
        self.assertNotIn("gradient", blk.lower())
        self.assertNotIn("box-shadow", blk.lower())

    def test_cycle10_perf_and_evidence_artifacts(self) -> None:
        meta_path = EVIDENCE / "CAPTURE_META.json"
        perf_path = EVIDENCE / "perf_design03.json"
        self.assertTrue(meta_path.exists(), "run scripts/round195_design03_cycle10.py first")
        self.assertTrue(perf_path.exists(), "run scripts/round195_design03_cycle10.py first")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        perf = json.loads(perf_path.read_text(encoding="utf-8"))
        self.assertEqual(meta.get("cycle"), "DESIGN-03 Cycle 10")
        self.assertEqual(meta.get("console_errors"), 0, meta.get("console_error_messages"))

        needed = (
            "account-primary-button-1366.png",
            "general-buttons-1366.png",
            "focused-primary-button-1366.png",
            "home-dark-1366.png",
            "settings-dark-1366.png",
            "result-xss-inert-1366.png",
            "account-primary-button-1920.png",
        )
        files = {item["file"].split("/")[-1] for item in meta["screenshots"]}
        for name in needed:
            self.assertIn(name, files)
            self.assertTrue((EVIDENCE / name).exists(), name)
        for shot in meta["screenshots"]:
            self.assertEqual(shot["overflow_px"], 0, shot["file"])

        c3 = meta["checks"]["correction3"]
        self.assertTrue(c3["all_monochrome"], c3)
        self.assertTrue(c3["box_shadow_none"], c3)
        self.assertEqual(c3["btn_primary_light"]["bg"], "rgb(37, 37, 37)")
        self.assertEqual(c3["btn_primary_dark"]["bg"], "rgb(243, 244, 246)")

        sec = meta["checks"]["security"]
        self.assertEqual(sec["unauth_get_settings"], 401)
        self.assertEqual(sec["unauth_post_appearance"], 401)
        self.assertEqual(sec["malformed_status"], 400)
        self.assertTrue(sec["malformed_no_partial_write"])
        self.assertTrue(sec["sentinel_preserved"])
        self.assertTrue(sec["user_b_isolated_read"])
        self.assertTrue(sec["user_b_cannot_modify_a"])
        self.assertTrue(sec["no_secret_in_html"])
        self.assertEqual(sec["xss_alerts_fired"], 0)
        self.assertTrue(sec["xss_all_inert"], sec["xss_dom"])

        for k in ("shell_load_ms", "home_first_paint_ms", "start_a_run_ms", "click_to_dom_ms"):
            self.assertEqual(perf[k]["n"], 20)
            self.assertEqual(perf["dark_mode_20_trials"][k]["n"], 20)
        for k in ("settings_appearance_paint_ms", "operations_catalogue_paint_ms", "result_view_paint_ms",
                  "pref_theme_switch_ms", "pref_text_size_ms", "pref_density_ms", "pref_reduce_motion_ms"):
            self.assertEqual(perf["extra_10_trials"][k]["n"], 10)
        for fname, info in perf["byte_sizes_vs_cycle6"].items():
            if fname == "_total":
                continue
            self.assertLessEqual(info["pct"], 40.0, f"{fname} grew > 40%")


if __name__ == "__main__":
    unittest.main()
