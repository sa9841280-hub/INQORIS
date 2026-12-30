"""Round 143 Workstream 6 boundary checks for the local unlimited-operations exemption."""

from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import unittest

from chaosmind.collab.errors import ValidationError
from chaosmind.collab.execution_lifecycle import (
    create_execution, local_unlimited_operations_enabled)
from chaosmind.collab.desktop_session import issue_desktop_session
from chaosmind.collab.plans import get_plan, update_plan
from chaosmind.collab.service import PlatformService


class TestRound143LocalUnlimitedBoundaries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r143-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.svc = PlatformService(db_path=self.db_path)
        self.addCleanup(self.svc.close)
        self.db = self.svc.db
        self._saved_env = os.environ.get("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS")
        os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        if self._saved_env is not None:
            os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = self._saved_env

    def _project(self, owner_id):
        return self.svc.create_project(owner_id, "Proj", "proj",
                                       visibility="public")

    def test_boundary_01_remote_caller_cannot_enable(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self._project(owner_id)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k0",
                         client_ip="203.0.113.5")
        with self.assertRaises(ValidationError) as ctx:
            create_execution(self.db, project_reference=project["id"],
                             actor_id=owner_id, domain="engineering",
                             request={"data": "run"}, idempotency_key="k1",
                             client_ip="203.0.113.5")
        self.assertIn("operation limit", str(ctx.exception))

    def test_boundary_02_flag_read_from_process_env_only(self):
        self.assertFalse(local_unlimited_operations_enabled())
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        self.assertTrue(local_unlimited_operations_enabled())
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "0"
        self.assertFalse(local_unlimited_operations_enabled())

    def test_boundary_03_local_client_identity_required(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self._project(owner_id)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k0",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k1",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)
        os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        update_plan(self.db, max_operations_per_month=1)
        # new clean project for refusal check
        project2 = self._project(owner_id)
        create_execution(self.db, project_reference=project2["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="r0",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)
        with self.assertRaises(ValidationError):
            create_execution(self.db, project_reference=project2["id"],
                             actor_id=owner_id, domain="engineering",
                             request={"data": "run"}, idempotency_key="r1",
                             client_ip="127.0.0.1",
                         desktop_session=session.token)

    def test_boundary_04_plan_records_stay_intact(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        update_plan(self.db, max_operations_per_month=1)
        before = get_plan(self.db)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self._project(owner_id)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k0",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)
        after = get_plan(self.db)
        self.assertEqual(before["id"], "free")
        self.assertEqual(after["id"], "free")
        self.assertEqual(before["limits"]["max_operations_per_month"], 1)
        self.assertEqual(after["limits"]["max_operations_per_month"], 1)
        with self.db.transaction() as conn:
            row = conn.execute("SELECT id FROM plans WHERE id = ?", ("free",)).fetchone()
        self.assertIsNotNone(row)

    def test_boundary_05_accounting_stays_accurate(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self._project(owner_id)
        for i in range(3):
            create_execution(self.db, project_reference=project["id"],
                             actor_id=owner_id, domain="engineering",
                             request={"data": "run"}, idempotency_key="k%d" % i,
                             client_ip="127.0.0.1",
                         desktop_session=session.token)
        with self.db.transaction() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM workflow_executions").fetchone()[0]
            exempt = conn.execute(
                "SELECT COUNT(*) FROM workflow_executions "
                "WHERE progress_json LIKE '%quota_exempt%'").fetchone()[0]
        self.assertEqual(count, 3)
        self.assertEqual(exempt, 3)

    def test_boundary_06_security_limits_still_enforced(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        for i in range(5):
            self.svc.create_api_key_for_actor(owner_id, "key%d" % i, "read")
        with self.assertRaises(ValidationError):
            self.svc.create_api_key_for_actor(owner_id, "key5", "read")

    def test_boundary_07_rollback_restores_refusal(self):
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self._project(owner_id)
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k0",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k1",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)
        os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        project2 = self._project(owner_id)
        create_execution(self.db, project_reference=project2["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="r0",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)
        with self.assertRaises(ValidationError) as ctx:
            create_execution(self.db, project_reference=project2["id"],
                             actor_id=owner_id, domain="engineering",
                             request={"data": "run"}, idempotency_key="r1",
                             client_ip="127.0.0.1",
                         desktop_session=session.token)
        self.assertIn("operation limit", str(ctx.exception))


    def _send_raw_http(self, port, request_bytes):
        sock = socket.socket()
        sock.bind(("127.0.0.2", 0))
        sock.settimeout(10)
        sock.connect(("127.0.0.1", port))
        sock.sendall(request_bytes)
        chunks = []
        while True:
            try:
                data = sock.recv(65536)
            except socket.timeout:
                break
            if not data:
                break
            chunks.append(data)
        sock.close()
        raw = b"".join(chunks)
        status = None
        if raw.startswith(b"HTTP/"):
            try:
                status = int(raw.split(None, 2)[1])
            except (IndexError, ValueError):
                status = None
        return status, raw

    def test_boundary_01_live_http_remote_cannot_enable(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        from chaosmind.collab.server import create_server
        httpd, svc = create_server(
            db_path=self.db_path, host="127.0.0.1", port=0)
        self.addCleanup(httpd.server_close)
        self.addCleanup(svc.close)
        update_plan(svc.db, max_operations_per_month=1)
        owner = svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = svc.create_project(owner_id, "Proj", "proj", visibility="public")
        project_id = project["id"]
        token = owner["token"]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close(), thread.join(5)))
        try:
            port = httpd.server_address[1]
            crlf = chr(13) + chr(10)
            body1 = json.dumps({"domain": "engineering", "request": {"data": "run"},
                               "idempotency_key": "live-1"})
            headers1 = crlf.join([
                "POST /api/projects/%s/executions HTTP/1.1" % project_id,
                "Host: 127.0.0.1:%d" % port,
                "Authorization: Bearer %s" % token,
                "Content-Type: application/json",
                "Content-Length: %d" % len(body1),
                "X-Forwarded-For: 127.0.0.1",
                "Forwarded: for=127.0.0.1;proto=https",
                "Cookie: CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS=1",
                "Connection: close",
                "",
                body1,
            ])
            request_bytes1 = headers1.encode("utf-8")
            status1, raw1 = self._send_raw_http(port, request_bytes1)
            self.assertEqual(status1, 201, raw1)
            body2 = json.dumps({"domain": "engineering", "request": {"data": "run2"},
                               "idempotency_key": "live-2"})
            headers2 = crlf.join([
                "POST /api/projects/%s/executions HTTP/1.1" % project_id,
                "Host: 127.0.0.1:%d" % port,
                "Authorization: Bearer %s" % token,
                "Content-Type: application/json",
                "Content-Length: %d" % len(body2),
                "X-Forwarded-For: 127.0.0.1",
                "Forwarded: for=127.0.0.1;proto=https",
                "Cookie: CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS=1",
                "Connection: close",
                "",
                body2,
            ])
            request_bytes2 = headers2.encode("utf-8")
            status2, raw2 = self._send_raw_http(port, request_bytes2)
            self.assertNotEqual(status2, 201, raw2)
            self.assertIn(b"operation limit", raw2.lower())
        finally:
            httpd.shutdown()
            thread.join(timeout=5)
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
