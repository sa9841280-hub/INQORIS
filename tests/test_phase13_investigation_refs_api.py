"""Tests for the Phase 13 investigation refs API routes."""

import json
import os
import tempfile
import unittest
from urllib.parse import urlencode

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


class Phase13InvestigationRefsAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wfinv13refs")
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
            self.alice_id, "Refs API Project", org_id=self.org["id"])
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

    def _delete(self, path, token=None):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        return self._dispatch("DELETE", path, headers=headers)

    def test_add_evidence_ref_then_list(self):
        st, _, raw = self._post(
            f"/api/investigation-records/{self.rec['id']}/refs",
            {"target_type": "evidence", "target_id": "ev-123",
             "label": "Sensor log", "note": "Raw data"},
            token=self.alice_token)
        self.assertEqual(st, 201)
        ref = json.loads(raw.decode("utf-8"))
        self.assertEqual(ref["target_type"], "evidence")
        self.assertEqual(ref["target_id"], "ev-123")
        self.assertEqual(ref["label"], "Sensor log")
        st, _, raw = self._get(
            f"/api/investigation-records/{self.rec['id']}/refs",
            token=self.alice_token)
        self.assertEqual(st, 200)
        listed = json.loads(raw.decode("utf-8"))
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["target_id"], "ev-123")
        self.assertEqual(listed["items"][0]["id"], ref["id"])

    def test_list_filter_by_target_type(self):
        st, _, _ = self._post(
            f"/api/investigation-records/{self.rec['id']}/refs",
            {"target_type": "hypothesis", "target_id": "h-1"},
            token=self.alice_token)
        self.assertEqual(st, 201)
        path = f"/api/investigation-records/{self.rec['id']}/refs?"
        st, _, raw = self._get(
            path + urlencode({"target_type": "experiment"}),
            token=self.alice_token)
        self.assertEqual(st, 200)
        empty = json.loads(raw.decode("utf-8"))
        self.assertEqual(empty["total"], 0)
        self.assertEqual(empty["items"], [])
        st, _, raw = self._get(
            path + urlencode({"target_type": "hypothesis"}),
            token=self.alice_token)
        self.assertEqual(st, 200)
        filtered = json.loads(raw.decode("utf-8"))
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["target_id"], "h-1")

    def test_delete_ref_then_delete_again(self):
        st, _, raw = self._post(
            f"/api/investigation-records/{self.rec['id']}/refs",
            {"target_type": "external", "target_id": "ext-1"},
            token=self.alice_token)
        self.assertEqual(st, 201)
        ref = json.loads(raw.decode("utf-8"))
        path = (f"/api/investigation-records/{self.rec['id']}/refs/"
                f"{ref['id']}")
        st, _, raw = self._delete(path, token=self.alice_token)
        self.assertEqual(st, 200)
        removed = json.loads(raw.decode("utf-8"))
        self.assertTrue(removed["removed"])
        self.assertEqual(removed["id"], ref["id"])
        st, _, raw = self._get(
            f"/api/investigation-records/{self.rec['id']}/refs",
            token=self.alice_token)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw.decode("utf-8"))["total"], 0)
        st_again, _, _ = self._delete(path, token=self.alice_token)
        self.assertEqual(st_again, 404)

    def test_outsider_cannot_add_or_list(self):
        _, dave_token = self._register("dave")
        st_add, _, _ = self._post(
            f"/api/investigation-records/{self.rec['id']}/refs",
            {"target_type": "evidence", "target_id": "ev-outsider"},
            token=dave_token)
        self.assertIn(st_add, (403, 404))
        st_list, _, _ = self._get(
            f"/api/investigation-records/{self.rec['id']}/refs",
            token=dave_token)
        self.assertIn(st_list, (403, 404))
        st, _, raw = self._get(
            f"/api/investigation-records/{self.rec['id']}/refs",
            token=self.alice_token)
        self.assertEqual(st, 200)
        listed = json.loads(raw.decode("utf-8"))
        self.assertEqual(listed["total"], 0)
        self.assertEqual(listed["items"], [])


if __name__ == "__main__":
    unittest.main()
