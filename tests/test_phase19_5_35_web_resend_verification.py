"""Phase 19.5.35 static/router guard tests for the web resend verification control (Round 79)."""
from __future__ import annotations

import unittest

from chaosmind.collab.server import STATIC_DIR, STATIC_FILES


def _read_static(url_path: str) -> str:
    filename = STATIC_FILES[url_path][0]
    with open(STATIC_DIR / filename, "r", encoding="utf-8") as fh:
        return fh.read()


class WebResendVerificationUIGuardTests(unittest.TestCase):
    def test_01_index_html_contains_resend_control_and_result_line(self):
        html = _read_static("/")
        self.assertIn('id="resend-verify-email"', html)
        self.assertIn("Send a new link", html)
        self.assertIn('id="verify-email-result"', html)

    def test_02_app_js_calls_request_route_with_one_neutral_result_line(self):
        js = _read_static("/static/app.js")
        self.assertIn('api("/api/auth/email/verification/request"', js)
        self.assertIn("RESEND_VERIFY_MESSAGE", js)
        self.assertEqual(
            js.count("result.textContent = RESEND_VERIFY_MESSAGE;"), 2
        )


if __name__ == "__main__":
    unittest.main()
