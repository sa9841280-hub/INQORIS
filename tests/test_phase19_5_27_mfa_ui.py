"""Phase 19.5.27 two-factor authentication workspace UI tests (Round 39).

Checks the new Security panel ids, the two-step sign-in switch on the MFA
challenge response, and that recovery-code entry posts to /mfa/verify.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_27_mfa_ui -v
"""
from __future__ import annotations

import os
import tempfile
import threading
import unittest
import urllib.request

from chaosmind.collab.server import create_server


class MfaUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-27mfa-ui-")
        self.addCleanup(self.tmp.cleanup)
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))

    def _stop_server(self):
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        try:
            self.httpd.server_close()
        except Exception:
            pass
        self.thread.join(timeout=5)
        try:
            self.svc.close()
        except Exception:
            pass

    def _get(self, path):
        with self.opener.open(self.base + path) as resp:
            return resp.status, resp.read().decode("utf-8")

    def test_01_security_panel_ids_and_mfa_controls_exist(self):
        status, html = self._get("/")
        self.assertEqual(status, 200)
        for fragment in (
            'data-view="security"',
            'id="view-security"',
            'id="mfa-security-panel"',
            'id="mfa-enable-btn"',
            "Enable two-factor",
            'id="mfa-enroll-panel"',
            'id="mfa-enroll-secret"',
            'id="mfa-enroll-uri"',
            'id="mfa-confirm-form"',
            'id="mfa-confirm-code"',
            "Confirm two-factor",
            'id="mfa-recovery-panel"',
            'id="mfa-recovery-warning"',
            "Save these recovery codes now. They are shown once and will not be shown again.",
            'id="mfa-recovery-codes"',
            'id="mfa-disable-form"',
            'id="mfa-disable-password"',
            'id="mfa-disable-code"',
            'id="mfa-disable-message"',
            "Disable two-factor",
            'id="mfa-login-form"',
            'id="mfa-login-code"',
            'id="mfa-login-error"',
            'id="mfa-use-recovery"',
            "Use a recovery code instead",
        ):
            self.assertIn(fragment, html)

    def test_02_login_switches_to_code_form_on_challenge_and_recovers(self):
        status, source = self._get("/static/app.js")
        self.assertEqual(status, 200)
        for fragment in (
            '$("login-form").addEventListener("submit"',
            "data.mfa_required && data.challenge",
            "showMfaLogin(data.challenge)",
            "function showMfaLogin(challenge)",
            '$("login-form").classList.add("hidden")',
            '$("mfa-login-form").classList.remove("hidden")',
            '$("mfa-login-form").addEventListener("submit"',
            'api("/api/v1/auth/mfa/verify"',
            "challenge: state.mfaChallenge",
            'var code = ($("mfa-login-code").value || "").trim();',
            "body: {challenge: state.mfaChallenge, code: code}",
            '$("mfa-use-recovery").addEventListener("change"',
            "Enter one recovery code from your saved list.",
            "setSession(data)",
        ):
            self.assertIn(fragment, source)
        self.assertNotIn(".innerHTML", source)
        self.assertNotIn("insertAdjacentHTML", source)
        self.assertNotIn("outerHTML", source)

    def test_03_enroll_and_disable_handlers_use_versioned_mfa_routes_as_text(self):
        status, source = self._get("/static/app.js")
        self.assertEqual(status, 200)
        for fragment in (
            'api("/api/v1/auth/mfa/enroll"',
            'api("/api/v1/auth/mfa/enroll/confirm"',
            'api("/api/v1/auth/mfa/disable"',
            '$("mfa-enroll-secret").textContent = data.secret || ""',
            '$("mfa-enroll-uri").textContent = data.otpauth_uri || ""',
            '$("mfa-recovery-codes")',
            'class: "token-box mfa-recovery-code", text: recoveryCode',
            '$("mfa-disable-form").addEventListener("submit"',
            "password: fd.get(\"password\") || \"\", code: (fd.get(\"code\") || \"\").trim()",
            "Two-factor disabled.",
        ):
            self.assertIn(fragment, source)
        self.assertNotIn("console.log", source)
        self.assertNotIn(".innerHTML", source)


if __name__ == "__main__":
    unittest.main()
