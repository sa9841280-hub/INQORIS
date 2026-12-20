"""Tests for the Phase 13 investigation knowledge API routes."""

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


class Phase13KnowledgeAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wfinv13knowledge")
        self.svc = PlatformService(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        reg = self.svc.register("alice", "alice@example.com", "password123")
        self.alice_id = reg["user"]["id"]
        self.alice_token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.org = self.svc.create_organization(self.alice_id, "Acme")
        self.project = self.svc.create_project(
            self.alice_id, "Knowledge API Project", org_id=self.org["id"])
        self.rec = self.svc.create_investigation_record(
            self.alice_id, self.project["id"],
            "Thermal study", "Why does cell 3 overheat?")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _register(self, username):
        email = username + "@example.com"
        reg = self.svc.register(username, email, "password123")
        return reg["user"]["id"], reg["token"]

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

    def _promote_path(self):
        return f"/api/investigation-records/{self.rec['id']}/promote"

    def _knowledge_path(self):
        return f"/api/investigation-records/{self.rec['id']}/knowledge"

    def test_promote_then_promote_same_title_returns_same_id(self):
        st, _, raw = self._post(
            self._promote_path(), {"title": "Finding one"},
            token=self.alice_token)
        self.assertEqual(st, 201)
        asset = json.loads(raw.decode("utf-8"))
        self.assertEqual(asset["validation_status"], "human_authored")
        self.assertTrue(asset["created"])
        st, _, raw = self._post(
            self._promote_path(), {"title": "Finding one"},
            token=self.alice_token)
        self.assertEqual(st, 201)
        again = json.loads(raw.decode("utf-8"))
        self.assertEqual(again["id"], asset["id"])
        self.assertFalse(again["created"])

    def test_knowledge_list_after_one_promotion(self):
        st, _, raw = self._post(
            self._promote_path(), {"title": "Listed finding"},
            token=self.alice_token)
        self.assertEqual(st, 201)
        asset = json.loads(raw.decode("utf-8"))
        st, _, raw = self._get(
            self._knowledge_path(), token=self.alice_token)
        self.assertEqual(st, 200)
        listed = json.loads(raw.decode("utf-8"))
        self.assertEqual(listed["total"], 1)
        self.assertEqual(len(listed["items"]), 1)
        self.assertEqual(listed["items"][0]["id"], asset["id"])
        self.assertEqual(listed["items"][0]["title"], "Listed finding")
        self.assertEqual(listed["items"][0]["validation_status"],
                         "human_authored")

    def test_outsider_cannot_promote(self):
        _, dave_token = self._register("dave")
        st, _, _ = self._post(
            self._promote_path(), {"title": "Outsider finding"},
            token=dave_token)
        self.assertIn(st, (403, 404))
        with self.svc.db.transaction() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM knowledge_assets "
                "WHERE source_investigation_id = ?",
                (self.rec["id"],)).fetchone()[0]
        self.assertEqual(count, 0)

    def test_empty_title_is_refused(self):
        st, _, _ = self._post(
            self._promote_path(), {"title": ""}, token=self.alice_token)
        self.assertEqual(st, 400)
        with self.svc.db.transaction() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM knowledge_assets "
                "WHERE source_investigation_id = ?",
                (self.rec["id"],)).fetchone()[0]
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
