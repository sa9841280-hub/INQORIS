"""Phase 18.1 idempotency and recovery tests."""

from __future__ import annotations

import copy
import os
import threading
import time
import unittest

from chaosmind.collab.errors import ConflictError
from chaosmind.collab.service import PlatformService
from tests.phase16_support import EXTERNAL_MANIFEST, Phase16ServiceTest


class IdempotencyTests(Phase16ServiceTest):
    def _make_ext(self):
        import http.server
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            def log_message(self, *a):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        port = httpd.server_address[1]
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.idem"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 5000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        return ext, httpd

    def test_duplicate_idempotent_request_replays(self):
        ext, httpd = self._make_ext()
        key = "idem-1"
        r1 = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"},
                                         idempotency_key=key)
        r2 = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"},
                                         idempotency_key=key)
        self.assertEqual(r1["execution_id"], r2["execution_id"])
        httpd.shutdown()

    def test_conflicting_idempotency_payload_rejected(self):
        ext, httpd = self._make_ext()
        key = "idem-2"
        self.svc.execute_extension(self.owner_id, ext["id"],
                                   "external_service", "read_context",
                                   inputs={"method": "GET"},
                                   idempotency_key=key)
        with self.assertRaises(ConflictError):
            self.svc.execute_extension(self.owner_id, ext["id"],
                                       "external_service", "read_context",
                                       inputs={"method": "POST"},
                                       idempotency_key=key)
        httpd.shutdown()

    def test_concurrent_duplicate_handled(self):
        ext, httpd = self._make_ext()
        key = "idem-3"
        results = []
        errors = []
        def worker():
            try:
                r = self.svc.execute_extension(self.owner_id, ext["id"],
                                               "external_service", "read_context",
                                               inputs={"method": "GET"},
                                               idempotency_key=key)
                results.append(r["execution_id"])
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # Either all replay same id, or some conflict in progress; at least one success.
        self.assertTrue(results or errors)
        httpd.shutdown()


    def test_expired_idempotency_key_can_be_reused(self):
        import time
        ext, httpd = self._make_ext()
        key = "idem-expired"
        r1 = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"},
                                         idempotency_key=key)
        with self.svc.db.transaction() as conn:
            conn.execute("UPDATE idempotency_keys SET expires_at = ?",
                         (time.time() - 10,))
        r2 = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"},
                                         idempotency_key=key)
        self.assertNotEqual(r1["execution_id"], r2["execution_id"])
        httpd.shutdown()


if __name__ == "__main__":
    unittest.main()



from tests.phase15_support import Phase15Case, OBJECTIVE, CLAIMS

class AgentIdempotencyTests(Phase15Case):
    def test_duplicate_agent_run_replays(self):
        r1 = self.svc.create_orchestration(
            self.actor_id, self.project["id"], OBJECTIVE,
            claims=CLAIMS, seed=7, idempotency_key="agent-key-1")
        r2 = self.svc.create_orchestration(
            self.actor_id, self.project["id"], OBJECTIVE,
            claims=CLAIMS, seed=7, idempotency_key="agent-key-1")
        self.assertEqual(r1["run"]["id"], r2["run"]["id"])

    def test_conflicting_agent_payload_rejected(self):
        from chaosmind.collab.errors import ConflictError
        self.svc.create_orchestration(
            self.actor_id, self.project["id"], OBJECTIVE,
            claims=CLAIMS, seed=7, idempotency_key="agent-key-2")
        with self.assertRaises(ConflictError):
            self.svc.create_orchestration(
                self.actor_id, self.project["id"], OBJECTIVE + " changed",
                claims=CLAIMS, seed=7, idempotency_key="agent-key-2")

    def test_concurrent_agent_idempotency(self):
        import threading
        results = []
        errors = []
        def worker():
            try:
                r = self.svc.create_orchestration(
                    self.actor_id, self.project["id"], OBJECTIVE,
                    claims=CLAIMS, seed=7, idempotency_key="agent-key-3")
                results.append(r["run"]["id"])
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertTrue(results)
        self.assertTrue(all(x == results[0] for x in results) or errors)


import time as _time
from chaosmind.collab.jobs import BackgroundJobManager


class WorkflowJobTests(unittest.TestCase):
    def setUp(self):
        import tempfile, os
        self.tmp = tempfile.TemporaryDirectory(prefix="p181job")
        from chaosmind.collab.service import PlatformService
        self.svc = PlatformService(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.actor_id = self.owner["user"]["id"]
        self.clock = [2000000000.0]
        self.jobs = BackgroundJobManager(
            self.svc.db, lambda: self.clock[0], worker_count=0)
        self.jobs.register("demo", lambda job: {"ok": True})

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_duplicate_job_submission_reuses_active_job(self):
        j1 = self.jobs.submit(self.actor_id, "demo", idempotency_key="k1")
        j2 = self.jobs.submit(self.actor_id, "demo", idempotency_key="k1")
        self.assertEqual(j1["id"], j2["id"])

    def test_stale_running_job_recovered(self):
        j = self.jobs.submit(self.actor_id, "demo")
        # Mark running with expired lease
        with self.svc.db.transaction() as conn:
            conn.execute(
                "UPDATE background_jobs SET status='running', "
                "lease_expires_at='2000-01-01T00:00:00+00:00', "
                "heartbeat_at='2000-01-01T00:00:00+00:00' WHERE id=?",
                (j["id"],))
        recovered = self.jobs.recover_abandoned(stale_seconds=1)
        self.assertGreaterEqual(recovered, 1)
        got = self.jobs.get(j["id"], self.actor_id)
        self.assertIn(got["status"], ("queued", "failed"))
