"""Regression tests for the single total monotonic deadline on HTTP 413 drain."""

from __future__ import annotations

import http.client
import json
import os
import socket
import tempfile
import threading
import time
import unittest

from chaosmind.collab.server import PlatformRequestHandler, create_server


class _FakeConn:
    def __init__(self):
        self.timeouts: list[float | None] = []
        self._timeout: float | None = 5.0

    def gettimeout(self):
        return self._timeout

    def settimeout(self, value):
        self._timeout = value
        self.timeouts.append(value)


class _TrickleReader:
    """Returns 1 byte per call after a short sleep to defeat per-read timeouts."""

    def __init__(self, delay: float, max_calls: int = 100):
        self.delay = delay
        self.max_calls = max_calls
        self.calls = 0

    def read1(self, _n: int) -> bytes:
        self.calls += 1
        if self.calls > self.max_calls:
            return b""
        time.sleep(self.delay)
        return b"x"


class Http413TotalDeadlineTests(unittest.TestCase):
    def setUp(self):
        self.old_max = os.environ.get("CHAOSMIND_MAX_REQUEST_BYTES")
        os.environ["CHAOSMIND_MAX_REQUEST_BYTES"] = "64"
        self.addCleanup(self._restore_env)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="r413-deadline-", ignore_cleanup_errors=True
        )
        self.addCleanup(self.tmp.cleanup)
        db_path = os.path.join(self.tmp.name, "deadline.db")
        self.httpd, self.service = create_server(
            db_path=db_path, host="127.0.0.1", port=0, access_log=False
        )
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, daemon=True
        )
        self.thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.service.close()

    def _restore_env(self):
        if self.old_max is None:
            os.environ.pop("CHAOSMIND_MAX_REQUEST_BYTES", None)
        else:
            os.environ["CHAOSMIND_MAX_REQUEST_BYTES"] = self.old_max

    def test_fast_oversized_body_returns_413_with_existing_byte_limit(self):
        body = b"a" * 128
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
        self.assertEqual(headers.get("connection", "").lower(), "close")
        payload = json.loads(data.decode("utf-8"))
        self.assertEqual(payload["error"]["code"], "payload_too_large")

    def test_trickling_reader_respects_single_total_monotonic_deadline(self):
        handler = object.__new__(PlatformRequestHandler)
        handler.connection = _FakeConn()
        handler.rfile = _TrickleReader(delay=0.15, max_calls=100)
        started = time.monotonic()
        timed_out = handler._drain_rejected_body(remaining=64 * 1024, timeout=0.5)
        elapsed = time.monotonic() - started
        self.assertTrue(timed_out)
        # Must cut off near 0.5 s total rather than running 100 * 0.15 s.
        self.assertLess(elapsed, 0.9)
        self.assertGreaterEqual(elapsed, 0.45)
        # Successive socket timeouts must shrink as the single deadline approaches.
        positive = [t for t in handler.connection.timeouts[:-1] if t is not None]
        self.assertGreaterEqual(len(positive), 2)
        self.assertLess(positive[-1], positive[0])
        self.assertEqual(handler.connection.timeouts[-1], 5.0)

    def test_slow_trickling_socket_client_is_cut_off_near_half_second(self):
        declared_length = 64 * 1024
        raw_head = (
            "POST /api/auth/login HTTP/1.1\r\n"
            "Host: 127.0.0.1\r\n"
            "Content-Type: application/json\r\n"
            f"Content-Length: {declared_length}\r\n"
            "\r\n"
        ).encode("ascii")
        started = time.monotonic()
        response_parts: list[bytes] = []
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(raw_head)
            stop_trickle = threading.Event()

            def _trickle():
                # Send 1 byte every 0.15 s: well below a 0.5 s per-read timeout.
                while not stop_trickle.is_set():
                    try:
                        sock.sendall(b"z")
                    except OSError:
                        return
                    time.sleep(0.15)

            writer = threading.Thread(target=_trickle, daemon=True)
            writer.start()
            try:
                while True:
                    try:
                        chunk = sock.recv(4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    response_parts.append(chunk)
            finally:
                stop_trickle.set()
                writer.join(timeout=2)
        elapsed = time.monotonic() - started
        response = b"".join(response_parts)
        self.assertIn(b" 413 ", response)
        self.assertIn(b"payload_too_large", response)
        self.assertIn(b"connection: close", response.lower())
        # Connection must close shortly after the 0.5 s total deadline.
        self.assertLess(elapsed, 1.5)

    def test_normal_request_within_limit_is_unchanged(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("GET", "/api/health")
            resp = conn.getresponse()
            data = json.loads(resp.read().decode("utf-8"))
        finally:
            conn.close()
        self.assertEqual(resp.status, 200)
        self.assertEqual(data.get("status"), "ok")

        # Exactly at the 64-byte Content-Length limit must still be accepted
        # by the server body check (dispatched to the API handler, not 413).
        exact = b" " * 64
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(
                "POST",
                "/api/auth/login",
                body=exact,
                headers={
                    "Content-Type": "application/json",
                    "Content-Length": str(len(exact)),
                },
            )
            resp = conn.getresponse()
            _ = resp.read()
        finally:
            conn.close()
        self.assertNotEqual(resp.status, 413)


if __name__ == "__main__":
    unittest.main()
