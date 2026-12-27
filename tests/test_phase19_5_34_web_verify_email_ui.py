"""Phase 19.5.34 static/router guard tests for the web email verification UI (Round 74)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.server import STATIC_DIR, STATIC_FILES
from chaosmind.collab.service import PlatformService


def _read_static(url_path: str) -> str:
    filename = STATIC_FILES[url_path][0]
    with open(STATIC_DIR / filename, "r", encoding="utf-8") as fh:
        return fh.read()


class WebVerifyEmailUIGuardTests(unittest.TestCase):
    def test_01_index_html_contains_notice_form_token_input_and_signin_link(self):
        html = _read_static("/")
        self.assertIn('id="open-verify-email-link"', html)
        self.assertIn('href="#verify-email-form"', html)
        self.assertIn('id="verify-email-form"', html)
        self.assertIn('id="verify-email-notice"', html)
        self.assertIn('id="verify-email-token"', html)
        self.assertIn('name="token"', html)
        self.assertIn('id="verify-email-cancel"', html)
        self.assertIn('id="verify-email-error"', html)

    def test_02_app_js_wires_real_register_and_confirm_routes_and_handlers(self):
        js = _read_static("/static/app.js")
        self.assertIn('api("/api/auth/register"', js)
        self.assertIn('api("/api/auth/email/verification/confirm"', js)
        self.assertIn('body: {token: token}', js)
        self.assertIn('showVerifyEmail(notice, data);', js)
        self.assertIn('showView("organizations");', js)
        self.assertIn('loadOrganizations();', js)
        self.assertIn('$("open-verify-email-link")', js)
        self.assertIn('$("verify-email-form")', js)

    def test_03_confirm_route_returns_400_on_empty_body_and_request_route_is_wired(self):
        with tempfile.TemporaryDirectory(
            prefix="p19-5-34-verify-ui-", ignore_cleanup_errors=True
        ) as tmp:
            svc = PlatformService(
                db_path=os.path.join(tmp, "platform.db"),
                storage_dir=os.path.join(tmp, "uploads"),
            )
            try:
                api = PlatformAPI(svc)
                status, _headers, body = api.dispatch(
                    "POST", "/api/auth/email/verification/confirm", body=b"{}"
                )
                self.assertEqual(status, 400)
                payload = json.loads(body)
                self.assertIn("error", payload)

                req_status, _req_headers, _req_body = api.dispatch(
                    "POST", "/api/auth/email/verification/request", body=b"{}"
                )
                self.assertEqual(req_status, 401)
            finally:
                svc.close()


if __name__ == "__main__":
    unittest.main()
