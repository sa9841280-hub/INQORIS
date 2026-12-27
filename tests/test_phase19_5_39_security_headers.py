"""Phase 19.5.39 security response header tests (Round 84)."""
from __future__ import annotations

import http.client
import os
import tempfile
import threading
import unittest

from chaosmind.collab.server import create_server


EXPECTED = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "permissions-policy": "geolocation=(), microphone=(), camera=()",
    "content-security-policy": (
        "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
        "form-action 'self'"),
}


class SecurityHeadersTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-39-sec-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        db_path = os.path.join(self.tmp.name, "sec.db")
        self.httpd, self.service = create_server(
            db_path=db_path, host="127.0.0.1", port=0, access_log=False)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.service.close()

    def _request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        conn.close()
        return resp.status, hdrs, data

    def _assert_headers(self, headers):
        for name, value in EXPECTED.items():
            self.assertEqual(headers.get(name), value, msg=name)
        self.assertNotIn("unsafe-inline",
                         headers.get("content-security-policy", ""))

    def test_01_headers_on_health_response(self):
        status, headers, _body = self._request("GET", "/api/health")
        self.assertEqual(status, 200)
        self._assert_headers(headers)

    def test_02_headers_on_api_json_response(self):
        status, headers, _body = self._request("GET", "/api/v1/openapi.json")
        self.assertEqual(status, 200)
        self._assert_headers(headers)

    def test_03_headers_on_error_response(self):
        status, headers, _body = self._request("GET", "/api/no-such-route")
        self.assertEqual(status, 404)
        self._assert_headers(headers)

    def test_04_body_over_limit_returns_413(self):
        old = os.environ.get("CHAOSMIND_MAX_REQUEST_BYTES")
        os.environ["CHAOSMIND_MAX_REQUEST_BYTES"] = "16"
        self.addCleanup(self._restore_env, "CHAOSMIND_MAX_REQUEST_BYTES", old)
        body = b"x" * 32
        status, headers, data = self._request(
            "POST", "/api/auth/login", body=body,
            headers={"Content-Type": "application/json",
                     "Content-Length": str(len(body))})
        self.assertEqual(status, 413)
        self._assert_headers(headers)
        self.assertIn(b"payload_too_large", data)

    def test_05_body_under_limit_still_succeeds(self):
        status, headers, _body = self._request(
            "POST", "/api/auth/login", body=b'{"username":"x","password":"y"}',
            headers={"Content-Type": "application/json"})
        self.assertNotEqual(status, 413)
        self._assert_headers(headers)

    def _restore_env(self, name, old):
        if old is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = old


if __name__ == "__main__":
    unittest.main()
