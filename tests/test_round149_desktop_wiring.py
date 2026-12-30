"""Round 149 Part A: desktop session wiring and redaction."""

from __future__ import annotations

import io
import json
import logging
import os
import tempfile
import threading
import unittest
import urllib.error

from chaosmind.collab.desktop_session import (
    issue_desktop_session, validate_desktop_session,
    DESKTOP_SESSION_TTL_SECONDS, DESKTOP_SESSION_ABSOLUTE_CAP_SECONDS)
from chaosmind.collab.errors import ValidationError
from chaosmind.collab.execution_lifecycle import create_execution
from chaosmind.collab.plans import update_plan
from chaosmind.collab.server import create_server
from chaosmind.collab.service import PlatformService


def _raw_http(port, payload):
    import socket
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(payload)
        data = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
    return data


class TestRound149DesktopWiring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r149-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self._saved_env = os.environ.get("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS")

    def tearDown(self):
        if self._saved_env is None:
            os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        else:
            os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = self._saved_env

    def _server(self, switch_on):
        if switch_on:
            os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        else:
            os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        httpd, svc = create_server(
            db_path=self.db_path, storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0, access_log=True)
        self.addCleanup(httpd.server_close)
        self.addCleanup(svc.close)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (httpd.shutdown(), thread.join(5)))
        update_plan(svc.db, max_operations_per_month=1)
        owner = svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = svc.create_project(owner_id, "Proj", "proj", visibility="public")
        session = issue_desktop_session(launcher_pid=os.getpid(), ttl_seconds=300)
        return httpd, svc, owner, owner_id, project, session

    def test_live_loopback_http_with_session_gets_exemption_when_switch_on(self):
        httpd, svc, owner, owner_id, project, session = self._server(True)
        port = httpd.server_address[1]
        token = owner["token"]
        pid = project["id"]
        for key in ("live-1", "live-2"):
            body = json.dumps({"domain": "engineering", "request": {"data": "run"},
                              "idempotency_key": key})
            headers = (
                "POST /api/projects/%s/executions HTTP/1.1\r\n"
                "Host: 127.0.0.1:%d\r\n"
                "Authorization: Bearer %s\r\n"
                "Content-Type: application/json\r\n"
                "Content-Length: %d\r\n"
                "X-Inqoris-Desktop-Session: %s\r\n"
                "Connection: close\r\n\r\n%s" % (pid, port, token, len(body), session.token, body))
            data = _raw_http(port, headers.encode("utf-8"))
            self.assertIn(b"201", data.split(b"\r\n", 1)[0], data)

    def test_live_loopback_http_refused_when_switch_off(self):
        httpd, svc, owner, owner_id, project, session = self._server(False)
        port = httpd.server_address[1]
        token = owner["token"]
        pid = project["id"]
        body1 = json.dumps({"domain": "engineering", "request": {"data": "run"},
                           "idempotency_key": "off-1"})
        headers1 = (
            "POST /api/projects/%s/executions HTTP/1.1\r\n"
            "Host: 127.0.0.1:%d\r\n"
            "Authorization: Bearer %s\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: %d\r\n"
            "X-Inqoris-Desktop-Session: %s\r\n"
            "Connection: close\r\n\r\n%s" % (pid, port, token, len(body1), session.token, body1))
        _raw_http(port, headers1.encode("utf-8"))
        body2 = json.dumps({"domain": "engineering", "request": {"data": "run2"},
                           "idempotency_key": "off-2"})
        headers2 = (
            "POST /api/projects/%s/executions HTTP/1.1\r\n"
            "Host: 127.0.0.1:%d\r\n"
            "Authorization: Bearer %s\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: %d\r\n"
            "X-Inqoris-Desktop-Session: %s\r\n"
            "Connection: close\r\n\r\n%s" % (pid, port, token, len(body2), session.token, body2))
        data2 = _raw_http(port, headers2.encode("utf-8"))
        self.assertNotIn(b"201", data2.split(b"\r\n", 1)[0], data2)

    def test_live_loopback_http_without_header_fail_closed(self):
        httpd, svc, owner, owner_id, project, session = self._server(True)
        port = httpd.server_address[1]
        token = owner["token"]
        pid = project["id"]
        # first normal operation counts against the limit of 1
        body1 = json.dumps({"domain": "engineering", "request": {"data": "run"},
                           "idempotency_key": "nohdr-1"})
        headers1 = (
            "POST /api/projects/%s/executions HTTP/1.1\r\n"
            "Host: 127.0.0.1:%d\r\n"
            "Authorization: Bearer %s\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: %d\r\n"
            "Connection: close\r\n\r\n%s" % (pid, port, token, len(body1), body1))
        _raw_http(port, headers1.encode("utf-8"))
        body2 = json.dumps({"domain": "engineering", "request": {"data": "run2"},
                           "idempotency_key": "nohdr-2"})
        headers2 = (
            "POST /api/projects/%s/executions HTTP/1.1\r\n"
            "Host: 127.0.0.1:%d\r\n"
            "Authorization: Bearer %s\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: %d\r\n"
            "Connection: close\r\n\r\n%s" % (pid, port, token, len(body2), body2))
        data2 = _raw_http(port, headers2.encode("utf-8"))
        self.assertNotIn(b"201", data2.split(b"\r\n", 1)[0], data2)

    def test_token_in_url_query_never_accepted(self):
        httpd, svc, owner, owner_id, project, session = self._server(True)
        port = httpd.server_address[1]
        token = owner["token"]
        pid = project["id"]
        # normal operation first to consume the limit
        body = json.dumps({"domain": "engineering", "request": {"data": "run"},
                          "idempotency_key": "url-1"})
        headers = (
            "POST /api/projects/%s/executions?desktop_session=%s HTTP/1.1\r\n"
            "Host: 127.0.0.1:%d\r\n"
            "Authorization: Bearer %s\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: %d\r\n"
            "Connection: close\r\n\r\n%s" % (pid, session.token, port, token, len(body), body))
        _raw_http(port, headers.encode("utf-8"))
        body2 = json.dumps({"domain": "engineering", "request": {"data": "run2"},
                           "idempotency_key": "url-2"})
        headers2 = (
            "POST /api/projects/%s/executions?desktop_session=%s HTTP/1.1\r\n"
            "Host: 127.0.0.1:%d\r\n"
            "Authorization: Bearer %s\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: %d\r\n"
            "Connection: close\r\n\r\n%s" % (pid, session.token, port, token, len(body2), body2))
        data2 = _raw_http(port, headers2.encode("utf-8"))
        self.assertNotIn(b"201", data2.split(b"\r\n", 1)[0], data2)

    def test_ui_source_check(self):
        path = os.path.join(os.path.dirname(__file__), "..", "src", "chaosmind",
                            "collab", "static", "app.js")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("X-Inqoris-Desktop-Session", text)
        self.assertIn("var desktopSessionToken", text)

    def test_rolling_refresh_and_absolute_cap(self):
        session = issue_desktop_session(launcher_pid=os.getpid(), ttl_seconds=300)
        now1 = session.issued_at + 100
        self.assertTrue(validate_desktop_session(session.token, now=now1))
        now2 = session.issued_at + 350
        self.assertTrue(validate_desktop_session(session.token, now=now2))
        now3 = session.issued_at + 8 * 60 * 60 + 1
        self.assertFalse(validate_desktop_session(session.token, now=now3))

    def test_redaction(self):
        httpd, svc, owner, owner_id, project, session = self._server(True)
        port = httpd.server_address[1]
        token = owner["token"]
        pid = project["id"]
        logger = logging.getLogger("chaosmind.access")
        buf = io.StringIO()
        handler = logging.StreamHandler(buf)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        try:
            body = json.dumps({"domain": "engineering", "request": {"data": "run"},
                              "idempotency_key": "redact-1"})
            headers = (
                "POST /api/projects/%s/executions HTTP/1.1\r\n"
                "Host: 127.0.0.1:%d\r\n"
                "Authorization: Bearer %s\r\n"
                "Content-Type: application/json\r\n"
                "Content-Length: %d\r\n"
                "X-Inqoris-Desktop-Session: %s\r\n"
                "Connection: close\r\n\r\n%s" % (pid, port, token, len(body), session.token, body))
            _raw_http(port, headers.encode("utf-8"))
        finally:
            logger.removeHandler(handler)
        log_text = buf.getvalue()
        self.assertNotIn(session.token, log_text)
        with svc.db.transaction() as conn:
            rows = conn.execute(
                "SELECT progress_json FROM workflow_executions").fetchall()
            for row in rows:
                self.assertNotIn(session.token, row["progress_json"] or "")
            try:
                audit_rows = conn.execute(
                    "SELECT * FROM activity_events").fetchall()
            except Exception:
                audit_rows = []
        for row in audit_rows:
            self.assertNotIn(session.token, str(dict(row) if hasattr(row, "keys") else row))
        import pathlib
        desktop_log = pathlib.Path(os.path.expandvars("%LOCALAPPDATA%")) / "INQORIS" / "logs" / "desktop.log"
        if desktop_log.is_file():
            self.assertNotIn(session.token, desktop_log.read_text(errors="replace"))


if __name__ == "__main__":
    unittest.main()
