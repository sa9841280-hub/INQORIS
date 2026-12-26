"""Phase 19.5.25 workspace auth reset and AI Assist UI tests.

Round 37 browser pass found two real UI gaps:
- the auth panel had no password reset form for an operator-issued token;
- AI Assist printed raw JSON with ``ai_generated: true`` when the local
  adapter was unavailable instead of a clear no-live-provider message.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_25_workspace_auth_ai_ui -v
"""
from __future__ import annotations

import os
import tempfile
import threading
import unittest
import urllib.request

from chaosmind.collab.server import create_server


class WorkspaceAuthAiUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-25ui-")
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

    def test_01_auth_panel_has_password_reset_form_and_handler(self):
        status, html = self._get("/")
        self.assertEqual(status, 200)
        for fragment in (
            'id="reset-password-form"',
            'name="token"',
            'name="new_password"',
            'id="reset-message"',
            "Reset password",
        ):
            self.assertIn(fragment, html)
        status, source = self._get("/static/app.js")
        self.assertEqual(status, 200)
        for fragment in (
            '$("reset-password-form")',
            '"/api/auth/reset-password"',
            'token: (fd.get("token") || "").trim()',
            "new_password: fd.get(\"new_password\") || \"\"",
            "Password reset. Sign in with your new password.",
        ):
            self.assertIn(fragment, source)

    def test_02_ai_assist_shows_honest_no_live_provider_message(self):
        status, source = self._get("/static/app.js")
        self.assertEqual(status, 200)
        for fragment in (
            'assistance.status === "skipped"',
            'id: "ai-status-message"',
            "No live AI provider is configured. No AI answer was generated",
            "No live AI provider produced this output.",
            "advisory output from a non-live adapter, not a live AI answer.",
            "assistance.real_inference !== true",
        ):
            self.assertIn(fragment, source)
        self.assertNotIn(".innerHTML", source)
        self.assertNotIn("insertAdjacentHTML", source)


if __name__ == "__main__":
    unittest.main()
