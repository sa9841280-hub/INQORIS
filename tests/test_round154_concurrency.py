from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService
from chaosmind.collab.execution_worker import _read_worker_concurrency


def _service(tmp):
    return PlatformService(
        db_path=os.path.join(tmp, "platform.db"),
        storage_dir=os.path.join(tmp, "uploads"),
    )


class TestRound154Concurrency(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r154-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svc = _service(self.tmp.name)
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.api = PlatformAPI(self.svc)

    def _ctx(self, body=None):
        return {"actor_id": self.owner_id, "query": {}, "params": {}, "body": body or {}, "data": {}}

    def test_concurrency_validation_range(self):
        status, body = self.api._h_settings_concurrency(self._ctx(body={"value": 0, "current_password": "password123"}))
        self.assertEqual(status, 400)
        status, body = self.api._h_settings_concurrency(self._ctx(body={"value": 5, "current_password": "password123"}))
        self.assertEqual(status, 400)
        status, body = self.api._h_settings_concurrency(self._ctx(body={"value": 2, "current_password": "password123"}))
        self.assertEqual(status, 200)
        self.assertEqual(body["worker_concurrency"], 2)

    def test_concurrency_wrong_password_refused(self):
        status, body = self.api._h_settings_concurrency(self._ctx(body={"value": 3, "current_password": "wrong"}))
        self.assertEqual(status, 403)

    def test_concurrency_persists_across_restart(self):
        self.api._h_settings_concurrency(self._ctx(body={"value": 4, "current_password": "password123"}))
        # reopen
        svc2 = _service(self.tmp.name)
        self.assertEqual(_read_worker_concurrency(svc2.db), 4)

    def test_no_result_mixing(self):
        # two projects, two executions, different payloads
        _, p1 = self.api._h_create_project({"actor_id": self.owner_id, "query": {}, "params": {}, "body": {}, "data": {"name": "P1", "slug": "p1"}})
        _, p2 = self.api._h_create_project({"actor_id": self.owner_id, "query": {}, "params": {}, "body": {}, "data": {"name": "P2", "slug": "p2"}})
        from chaosmind.collab.execution_lifecycle import create_execution, run_execution, get_execution
        e1 = create_execution(self.svc.db, project_reference=p1["id"], actor_id=self.owner_id, domain="engineering", request={"seed": 1}, idempotency_key="k1")
        e2 = create_execution(self.svc.db, project_reference=p2["id"], actor_id=self.owner_id, domain="engineering", request={"seed": 2}, idempotency_key="k2")
        r1 = run_execution(self.svc.db, e1["id"])
        r2 = run_execution(self.svc.db, e2["id"])
        self.assertEqual(r1["status"], "succeeded")
        self.assertEqual(r2["status"], "succeeded")
        g1 = get_execution(self.svc.db, execution_id=e1["id"])
        g2 = get_execution(self.svc.db, execution_id=e2["id"])
        self.assertNotEqual(g1["id"], g2["id"])
        self.assertIsNotNone(g1["result_json"])
        self.assertIsNotNone(g2["result_json"])
        # each result stored under its own id
        self.assertIn(e1["id"], g1["id"])
        self.assertIn(e2["id"], g2["id"])
