from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"


class TestRound181Cycle9(unittest.TestCase):
    def test_auth_kept_ids_and_new_shell_markup(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        for token in (
            'id="auth-screen"',
            'id="first-run-panel"',
            'id="auth-panel"',
            'id="auth-mode-tabs"',
            'data-auth-tab="login"',
            'data-auth-tab="register"',
            'data-auth-tab="reset"',
            'id="login-form"',
            'name="identifier"',
            'id="register-form"',
            'name="username"',
            'name="email"',
            'name="display_name"',
            'id="reset-password-form"',
            'name="new_password"',
            'id="mfa-login-form"',
            'id="mfa-login-code"',
            'id="mfa-use-recovery"',
            'id="mfa-login-cancel"',
            'id="verify-email-form"',
            'id="verify-email-notice"',
            'id="verify-email-token"',
            'name="token"',
            'id="verify-email-continue"',
            'id="verify-email-cancel"',
            'id="open-verify-email-link"',
            'href="#verify-email-form"',
            # Design-02 Cycle 4 (Round 185) removed /pricing links from auth in favor of /status.
            'href="/status"',
            'class="btn btn-secondary btn-sm auth-theme-toggle"',
        ):
            self.assertIn(token, html, f"missing auth markup: {token}")
        # Every <input line carries aria-label or <label on the same line
        for line in html.splitlines():
            if "<input" in line:
                self.assertTrue(
                    ("aria-label=" in line) or ("<label" in line),
                    f"unlabelled input line: {line.strip()}",
                )

    def test_auth_js_mode_switching_and_busy_states(self):
        js = (STATIC / "app.js").read_text(encoding="utf-8")
        for token in (
            "function setAuthBusy(",
            "function setAuthMode(",
            "function hidePrimaryAuthForms(",
            'setAuthMode("login", false)',
            'setAuthBusy(submitBtn, true, "Signing in',
            'setAuthBusy(submitBtn, true, "Creating account',
            'setAuthBusy(submitBtn, true, "Resetting',
            'setAuthBusy(submitBtn, true, "Verifying',
        ):
            self.assertIn(token, js, f"missing auth JS helper: {token}")
        self.assertNotIn(".innerHTML", js)
        self.assertNotIn("insertAdjacentHTML", js)
        self.assertNotIn("outerHTML", js)
        self.assertNotIn("console.log", js)

    def test_styles_hidden_override_and_tokens_only(self):
        css = (STATIC / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".hidden, [hidden] { display: none !important; }", css)
        # No hardcoded hex or rgb colours in styles.css
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b", css))
        self.assertIsNone(re.search(r"\brgba?\s*\(", css))

    def test_opsview_renders_created_row_immediately(self):
        ops = (STATIC / "opsView.js").read_text(encoding="utf-8")
        block = ops[ops.index("function submitOperation(event)"):ops.index("/* ---------- results ---------- */")]
        self.assertIn("renderLive(created, []);", block)
        # Design-02 Cycle 4 (Round 185) removed redundant parallel GET /steps during POST /run;
        # steps are fetched once POST /run reaches a terminal status.
        self.assertIn('"/steps"', block)

    def test_auth_capture_meta_valid(self):
        meta_path = ROOT / "docs" / "evidence" / "design01" / "cycle9" / "auth" / "CAPTURE_META.json"
        self.assertTrue(meta_path.is_file(), "missing cycle9/auth/CAPTURE_META.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(meta["count"], 21)
        self.assertEqual(meta["count"], meta["unique_hashes"])
        for cap in meta["captures"]:
            self.assertEqual(cap["horizontal_overflow_px"], 0)
            self.assertTrue((meta_path.parent / cap["file"]).is_file())

    def test_cycle9_docs_exist(self):
        for name in (
            "DESKTOP_PREVIEW_0.1.0.md",
            "FINAL_DESIGN_REPORT_0.1.0.md",
            "DESIGN_DELTA_0.1.0.md",
            "REVIEW_PACKAGE_DESIGN_0.1.0.md",
        ):
            self.assertTrue((ROOT / "docs" / name).is_file(), f"missing docs/{name}")


if __name__ == "__main__":
    unittest.main()
