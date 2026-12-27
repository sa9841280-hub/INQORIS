"""Phase 19.5.43 status page tests (Round 89)."""
from __future__ import annotations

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


class StatusPageTests(unittest.TestCase):
    def test_01_signed_out_status_page_redirects_and_leaks_no_numbers(self):
        html = _read_static("/status")
        # The redirect lives in the external script, not inline.
        js = _read_static("/static/status.js")
        self.assertIn('window.location.replace("/")', js)
        self.assertNotIn("package_version", html)
        self.assertNotIn("schema_version", html)

    def test_02_signed_in_status_page_contains_field_ids(self):
        html = _read_static("/status")
        for fid in (
            "status-package-version",
            "status-schema-version",
            "status-uptime",
            "status-users",
            "status-organizations",
            "status-projects",
            "status-workspaces",
            "status-pending-tokens",
            "status-executions",
            "status-rate-backend",
            "status-rate-buckets",
            "status-sandbox",
            "status-email-transport",
            "status-loading",
            "status-retry",
        ):
            self.assertIn('id="%s"' % fid, html)
        js = _read_static("/static/status.js")
        self.assertIn("/api/metrics", js)
        self.assertIn("not available", js)

    def test_03_status_page_registered_as_static_with_headers(self):
        self.assertIn("/status", STATIC_FILES)
        self.assertIn("/static/status.js", STATIC_FILES)
        self.assertEqual(STATIC_FILES["/status"][1], "text/html; charset=utf-8")

    def test_04_metrics_endpoint_returns_numbers_for_signed_in_session(self):
        with tempfile.TemporaryDirectory(prefix="p19-5-43-status-", ignore_cleanup_errors=True) as tmp:
            svc = PlatformService(
                db_path=os.path.join(tmp, "platform.db"),
                storage_dir=os.path.join(tmp, "uploads"),
            )
            try:
                api = PlatformAPI(svc)
                # register + verify not required for metrics? metrics requires auth
                status, _h, body = api.dispatch(
                    "POST", "/api/auth/register",
                    body=__import__("json").dumps({
                        "username": "alice", "email": "alice@example.com",
                        "password": "password123",
                    }).encode(),
                )
                # login
                status, _h, body = api.dispatch(
                    "POST", "/api/auth/login",
                    body=__import__("json").dumps({
                        "identifier": "alice", "password": "password123",
                    }).encode(),
                )
                token = __import__("json").loads(body)["token"]
                m_status, m_headers, m_body = api.dispatch(
                    "GET", "/api/metrics",
                    headers={"Authorization": "Bearer " + token},
                )
                self.assertEqual(m_status, 200)
                payload = __import__("json").loads(m_body)
                self.assertIn("package_version", payload)
                self.assertIn("schema_version", payload)
                self.assertIn("uptime_seconds", payload)
                self.assertIn("database", payload)
                self.assertIn("rate_limiter", payload)
                self.assertIn("sandbox", payload)
                self.assertIn("email", payload)
                self.assertNotIn("secret", str(payload).lower())
            finally:
                svc.close()


if __name__ == "__main__":
    unittest.main()
