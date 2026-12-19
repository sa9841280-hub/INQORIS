"""Tests for the Phase 11 workflow API routes (copied setup from tests/test_phase10_7c.py)."""

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


class WorkflowAPITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wfapi")
        self.tmp = tmp
        self.svc = PlatformService(
            db_path=os.path.join(tmp.name, "platform.db"),
            storage_dir=os.path.join(tmp.name, "uploads"),
        )
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        reg2 = self.svc.register("user2", "user2@example.com", "password123")
        self.token_other = reg2["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "WF API Project", "desc", visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _dispatch(self, method, path, headers=None, body=None):
        return self.api.dispatch(method, path, headers=headers, body=body)

    def _post(self, path, payload, token=None):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        body = json.dumps(payload).encode("utf-8")
        return self._dispatch("POST", path, headers=headers, body=body)

    def _get(self, path, token=None):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        return self._dispatch("GET", path, headers=headers)

    def _count_rows(self):
        conn = self.svc.db.connect()
        try:
            return conn.execute(
                "SELECT COUNT(*) FROM problem_workflows").fetchone()[0]
        finally:
            conn.close()

    def test_post_workflow_returns_201(self):
        path = f"/api/projects/{self.project['id']}/workflows"
        st, _, body = self._post(path, {"domain": "software_debugging"},
                                 token=self.token)
        self.assertEqual(st, 201)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("id", data)
        self.assertIn("workflow_id", data)
        self.assertIn("validation", data)
        self.assertEqual(len(data["stages"]), 1)
        self.assertTrue(data["validation"]["status"])
        self.assertEqual(data["problem_name"], "software-debugging")
        row = self.svc.get_problem_workflow(self.actor_id, data["id"])
        self.assertEqual(row["id"], data["id"])
        self.assertEqual(row["result"]["workflow_id"], data["workflow_id"])

    def test_get_workflow_returns_200(self):
        path = f"/api/projects/{self.project['id']}/workflows"
        st, _, body = self._post(path, {"domain": "software_debugging"},
                                 token=self.token)
        data = json.loads(body.decode("utf-8"))
        st2, _, body2 = self._get(f"/api/workflows/{data['workflow_id']}",
                                  token=self.token)
        self.assertEqual(st2, 200)
        data2 = json.loads(body2.decode("utf-8"))
        self.assertEqual(data2["problem_name"], data["problem_name"])
        self.assertEqual(len(data2["stages"]), len(data["stages"]))

    def test_unknown_domain_returns_400(self):
        path = f"/api/projects/{self.project['id']}/workflows"
        st, _, body = self._post(path, {"domain": "bogus"},
                                 token=self.token)
        self.assertEqual(st, 400)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("error", data)
        self.assertEqual(self._count_rows(), 0)

    def test_post_without_auth_returns_401(self):
        path = f"/api/projects/{self.project['id']}/workflows"
        st, _, body = self._post(path, {"domain": "software_debugging"})
        self.assertEqual(st, 401)

    def test_post_by_outsider_returns_403(self):
        path = f"/api/projects/{self.project['id']}/workflows"
        st, _, body = self._post(path, {"domain": "software_debugging"},
                                 token=self.token_other)
        self.assertEqual(st, 403)
        self.assertEqual(self._count_rows(), 0)


if __name__ == "__main__":
    unittest.main()
