"""Phase 19.5.19 HTTP server access logging tests.

Real HTTP server on port 0, real urllib requests, real logging handler. No mocks.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_19_server_access_log -v
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from chaosmind.collab.server import ACCESS_LOGGER, create_server


class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages: list[str] = []
        self.logged = threading.Event()

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())
        self.logged.set()


class _RaisingHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        raise RuntimeError("simulated log sink failure")


class ServerAccessLogTests(unittest.TestCase):
    def _start_server(self, *, access_log=None):
        tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-19-log-", ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        httpd, svc = create_server(
            db_path=os.path.join(tmp.name, "platform.db"),
            storage_dir=os.path.join(tmp.name, "uploads"),
            host="127.0.0.1",
            port=0,
            access_log=access_log,
        )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()

        def _stop():
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)
            svc.close()

        self.addCleanup(_stop)
        base = "http://127.0.0.1:%d" % httpd.server_address[1]
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return base, opener

    def _attach_handler(self, handler: logging.Handler) -> None:
        old_level = ACCESS_LOGGER.level
        old_propagate = ACCESS_LOGGER.propagate
        ACCESS_LOGGER.setLevel(logging.INFO)
        ACCESS_LOGGER.propagate = False
        ACCESS_LOGGER.addHandler(handler)

        def _detach():
            ACCESS_LOGGER.removeHandler(handler)
            ACCESS_LOGGER.setLevel(old_level)
            ACCESS_LOGGER.propagate = old_propagate

        self.addCleanup(_detach)

    def _get(self, opener, url: str, headers=None) -> tuple[int, bytes]:
        req = urllib.request.Request(url, headers=headers or {}, method="GET")
        try:
            with opener.open(req, timeout=10) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def test_01_logs_one_structured_line_with_expected_fields(self):
        base, opener = self._start_server(access_log=True)
        handler = _ListHandler()
        self._attach_handler(handler)

        status, body = self._get(opener, base + "/api/v1/health")
        self.assertEqual(status, 200)
        self.assertTrue(handler.logged.wait(timeout=2.0), "access log not emitted")
        self.assertEqual(len(handler.messages), 1)

        entry = json.loads(handler.messages[0])
        for field in ("timestamp", "client_ip", "method", "path",
                      "status", "bytes", "duration_ms"):
            self.assertIn(field, entry)
        self.assertEqual(entry["client_ip"], "127.0.0.1")
        self.assertEqual(entry["method"], "GET")
        self.assertEqual(entry["path"], "/api/v1/health")
        self.assertEqual(entry["status"], 200)
        self.assertEqual(entry["bytes"], len(body))
        self.assertGreaterEqual(entry["duration_ms"], 0.0)

    def test_02_never_logs_query_string_tokens_passwords_or_headers(self):
        base, opener = self._start_server(access_log=True)
        handler = _ListHandler()
        self._attach_handler(handler)

        status, _body = self._get(
            opener,
            base + "/api/v1/health?token=secret-query-tok&password=pw-12345",
            headers={
                "Authorization": "Bearer secret-header-tok",
                "Cookie": "sid=secret-cookie-val",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(handler.logged.wait(timeout=2.0), "access log not emitted")
        self.assertEqual(len(handler.messages), 1)
        raw = handler.messages[0]
        for forbidden in (
            "secret-query-tok",
            "pw-12345",
            "secret-header-tok",
            "secret-cookie-val",
            "Authorization",
            "Cookie",
            "?",
        ):
            self.assertNotIn(forbidden, raw)
        entry = json.loads(raw)
        self.assertEqual(entry["path"], "/api/v1/health")

    def test_03_logs_4xx_request_with_status(self):
        base, opener = self._start_server(access_log=True)
        handler = _ListHandler()
        self._attach_handler(handler)

        status, body = self._get(opener, base + "/api/v1/projects")
        self.assertEqual(status, 401)
        self.assertTrue(handler.logged.wait(timeout=2.0), "access log not emitted")
        self.assertEqual(len(handler.messages), 1)
        entry = json.loads(handler.messages[0])
        self.assertEqual(entry["status"], 401)
        self.assertEqual(entry["path"], "/api/v1/projects")
        self.assertEqual(entry["bytes"], len(body))

    def test_04_log_failure_never_breaks_request(self):
        base, opener = self._start_server(access_log=True)
        self._attach_handler(_RaisingHandler())

        status, body = self._get(opener, base + "/api/v1/health")
        self.assertEqual(status, 200)
        self.assertGreater(len(body), 0)

    def test_05_access_log_off_by_default_in_create_server(self):
        base, opener = self._start_server()
        handler = _ListHandler()
        self._attach_handler(handler)

        status, _body = self._get(opener, base + "/api/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(handler.messages, [])


if __name__ == "__main__":
    unittest.main()
