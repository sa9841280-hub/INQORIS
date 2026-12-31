from __future__ import annotations

import json
import os
import re
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
EVIDENCE = ROOT / "docs" / "evidence" / "design01" / "cycle6"

SITE_PAGES = [
    "index.html",
    "download.html",
    "install.html",
    "docs.html",
    "security.html",
    "privacy.html",
    "feedback.html",
]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class _PageAuditParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.headings: list[int] = []
        self.imgs_missing_alt: list[str] = []
        self.external_resources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        amap = dict(attrs)
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings.append(int(tag[1]))
        elif tag == "img":
            alt = (amap.get("alt") or "").strip()
            if not alt:
                self.imgs_missing_alt.append(amap.get("src") or "<no src>")
        if tag in ("script", "img") and (amap.get("src") or "").startswith(("http://", "https://")):
            self.external_resources.append(amap["src"] or "")
        if tag == "link" and (amap.get("href") or "").startswith(("http://", "https://")):
            self.external_resources.append(amap["href"] or "")


class TestRound177Cycle6(unittest.TestCase):
    # ---------- Defect 1: Plan limits deduplicated & formatted price ----------
    def test_defect1_plan_limits_deduplicated_and_price_formatted(self):
        app = _read(STATIC / "app.js")
        start = app.index("  function formatPlanPrice(plan) {")
        end = app.index("  function loadPlan() {", start)
        helpers = app[start:end]
        script = (
            helpers
            + "\nconst price = formatPlanPrice({price_amount: 0, currency: 'USD', billing_period: 'month'});"
            + "\nconst limits = formatPlanLimits({max_api_keys: 5, api_keys: 5, max_seats: 5, seats: 5, max_operations_per_month: 50, operations_per_month: 50});"
            + "\nconsole.log(JSON.stringify({price, limits}));"
        )
        out = subprocess.check_output(["node", "-e", script], text=True)
        res = json.loads(out)
        self.assertEqual(res["price"], "$0 per month")
        self.assertEqual(res["limits"], "Limits: 5 API keys, 5 seats, 50 operations per month")
        self.assertNotIn("max_", res["limits"].lower())
        settings_js = _read(STATIC / "settingsView.js")
        self.assertIn("per ", settings_js)
        self.assertNotIn("USD / ", settings_js)

    # ---------- Defect 2: Plain billing wording ----------
    def test_defect2_billing_wording_has_no_test_mode_is_active(self):
        orgs_py = _read(ROOT / "src" / "chaosmind" / "collab" / "orgs.py")
        self.assertIn("Billing is not enabled", orgs_py)
        self.assertNotIn("Test mode is active.", orgs_py)
        settings_js = _read(STATIC / "settingsView.js")
        self.assertNotIn("Subscription: none (test mode)", settings_js)

    # ---------- Defect 3: Command palette scroll area and fade ----------
    def test_defect3_command_palette_has_scroll_area_and_fade(self):
        index = _read(STATIC / "index.html")
        self.assertIn('class="palette-results-wrap"', index)
        self.assertIn('class="palette-results-fade"', index)
        css = _read(STATIC / "styles.css")
        self.assertIn(".palette-results-fade", css)
        self.assertIn("scroll-padding-bottom", css)
        palette = _read(STATIC / "palette.js")
        self.assertIn("scroll !== false && entry._el.scrollIntoView", palette)

    # ---------- Defect 4: Plain JSON placeholder with monospace font ----------
    def test_defect4_json_textarea_has_plain_placeholder_and_mono(self):
        ops = _read(STATIC / "opsView.js")
        self.assertNotIn('placeholder: "{\\"summary\\": {}, \\"findings\\": []}"', ops)
        self.assertIn("Paste the diagnostics result from a finished run", ops)
        self.assertIn('class: "mono"', ops)

    # ---------- Cycle 6: Token sync and static site design ----------
    def test_site_tokens_are_in_sync_with_app_tokens(self):
        result = subprocess.run(
            ["python", str(ROOT / "scripts" / "sync_site_tokens.py"), "--check"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_site_stylesheet_uses_tokens_and_no_hardcoded_colors(self):
        css = _read(SITE / "assets" / "style.css")
        self.assertIn('@import url("tokens.css");', css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertIn("--color-focus-ring", css)
        no_ids = re.sub(r"#[a-zA-Z][\w-]*", "", css)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(", no_ids), [])

    def test_all_site_pages_structure_honesty_and_no_external_scripts(self):
        for name in SITE_PAGES:
            html = _read(SITE / name)
            self.assertNotIn("\u2014", html, f"em dash found in {name}")
            self.assertIn('href="assets/style.css"', html, name)
            self.assertIn('src="assets/theme.js"', html, name)
            self.assertIn('href="docs.html#limitations"', html, name)
            self.assertIn("Apache-2.0", html, name)
            self.assertIn("0.1.0rc9", html, name)
            parser = _PageAuditParser()
            parser.feed(html)
            self.assertEqual(parser.headings.count(1), 1, name)
            for i in range(1, len(parser.headings)):
                self.assertLessEqual(parser.headings[i], parser.headings[i - 1] + 1, name)
            self.assertEqual(parser.imgs_missing_alt, [], name)
            self.assertEqual(parser.external_resources, [], name)
            lowered = html.lower()
            for forbidden in ("trusted by", "google-analytics", "googletagmanager", "fonts.googleapis"):
                self.assertNotIn(forbidden, lowered, f"{forbidden} in {name}")
            # Allow explicit negation such as "no customers, testimonials, or..." only.
            for match in re.finditer(r"testimonial", lowered):
                prefix = lowered[max(0, match.start() - 40):match.start()]
                self.assertIn("no ", prefix, f"unnegated testimonial claim in {name}")
        download = _read(SITE / "download.html").lower()
        self.assertIn("local portable preview", download)
        self.assertIn("unsigned", download)
        self.assertIn("billing is not enabled in this release", download)
        index_html = _read(SITE / "index.html").lower()
        self.assertIn("billing is not enabled in this release", index_html)
        self.assertNotIn("workflow.execution", index_html)

    def test_cycle6_evidence_meta(self):
        meta_path = EVIDENCE / "CAPTURE_META.json"
        if not meta_path.is_file():
            self.skipTest("cycle6 CAPTURE_META.json not yet generated")
        meta = json.loads(_read(meta_path))
        self.assertTrue(meta["checks"]["unique_screenshots"])
        self.assertEqual(meta["checks"]["screenshot_count"], len(meta["screenshots"]))
        self.assertEqual(meta["checks"]["site_external_requests"], [])
        for page_name, ov in meta["checks"]["site_mobile_390_overflow"].items():
            self.assertEqual(ov, 0, f"mobile overflow on {page_name}: {ov}")
        for theme in ("light", "dark"):
            c = meta["checks"][f"site_contrast_{theme}"]
            for key, ratio in c.items():
                self.assertGreaterEqual(ratio, 4.5, f"{theme} {key} contrast {ratio} < 4.5")
        self.assertEqual(meta["checks"]["defect_plan"]["price"], "$0 per month")
        self.assertIn("5 API keys, 5 seats, 50 operations per month", meta["checks"]["defect_plan"]["limits"])
        self.assertNotIn("test mode is active", meta["checks"]["defect_plan"]["nextStep"].lower())
        self.assertTrue(meta["checks"]["defect_palette"]["hasFade"])
        self.assertNotIn("{", meta["checks"]["defect_json_placeholder"]["placeholder"])
        self.assertTrue(meta["checks"]["defect_json_placeholder"]["hasMonoClass"])


if __name__ == "__main__":
    unittest.main()
