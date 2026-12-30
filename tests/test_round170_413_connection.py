"""Round 170 regression tests for clean HTTP 413 handling and bounded drain."""

from __future__ import annotations

import http.client
import os
import socket
import tempfile
import threading
import time
import unittest

from chaosmind.collab.server import create_server

EXPECTED_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "permissions-policy": "geolocation=(), microphone=(), camera=()",
    "content-security-policy": (
        "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
        "form-action 'self'"
    ),
}


class Round170PayloadTooLargeConnectionTests(unittest.TestCase):
    def setUp(self):
        self.old_max = os.environ.get("CHAOSMIND_MAX_REQUEST_BYTES")
        os.environ["CHAOSMIND_MAX_REQUEST_BYTES"] = "16"
        self.addCleanup(self._restore_env)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="r170-413-", ignore_cleanup_errors=True
        )
        self.addCleanup(self.tmp.cleanup)
        db_path = os.path.join(self.tmp.name, "r170.db")
        self.httpd, self.service = create_server(
            db_path=db_path, host="127.0.0.1", port=0, access_log=False
        )
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, daemon=True
        )
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.service.close()

    def _restore_env(self):
        if self.old_max is None:
            os.environ.pop("CHAOSMIND_MAX_REQUEST_BYTES", None)
        else:
            os.environ["CHAOSMIND_MAX_REQUEST_BYTES"] = self.old_max

    def _assert_security_headers(self, headers: dict):
        for name, value in EXPECTED_HEADERS.items():
            self.assertEqual(headers.get(name), value, msg=name)
        self.assertEqual(headers.get("connection", "").lower(), "close")

    def test_01_thirty_consecutive_over_limit_requests_return_readable_413(self):
        body = b"x" * 32
        for i in range(30):
            with self.subTest(iteration=i):
                conn = http.client.HTTPConnection(
                    "127.0.0.1", self.port, timeout=5
                )
                try:
                    conn.request(
                        "POST",
                        "/api/auth/login",
                        body=body,
                        headers={
                            "Content-Type": "application/json",
                            "Content-Length": str(len(body)),
                        },
                    )
                    resp = conn.getresponse()
                    data = resp.read()
                    headers = {k.lower(): v for k, v in resp.getheaders()}
                finally:
                    conn.close()
                self.assertEqual(resp.status, 413)
                self._assert_security_headers(headers)
                self.assertIn(b"payload_too_large", data)

    def test_02_over_limit_body_within_drain_bound_closes_cleanly(self):
        body = b"y" * (32 * 1024)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(
                "POST",
                "/api/auth/login",
                body=body,
                headers={
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body)),
                },
            )
            resp = conn.getresponse()
            data = resp.read()
            headers = {k.lower(): v for k, v in resp.getheaders()}
        finally:
            conn.close()
        self.assertEqual(resp.status, 413)
        self._assert_security_headers(headers)
        self.assertIn(b"payload_too_large", data)

    def test_03_declared_huge_body_without_sending_bytes_returns_413_promptly(self):
        started = time.perf_counter()
        raw_req = (
            b"POST /api/auth/login HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: 500000\r\n"
            b"\r\n"
        )
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(raw_req)
            chunks = []
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                chunks.append(chunk)
        elapsed = time.perf_counter() - started
        response = b"".join(chunks)
        self.assertIn(b" 413 ", response)
        self.assertIn(b"payload_too_large", response)
        self.assertIn(b"connection: close", response.lower())
        self.assertLess(elapsed, 3.0)


if __name__ == "__main__":
    unittest.main()
