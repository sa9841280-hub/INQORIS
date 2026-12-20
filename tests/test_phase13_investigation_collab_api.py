"""Tests for the Phase 13 investigation member and decision API routes."""

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


class Phase13InvestigationCollabAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wfinv13api")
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
            self.alice_id, "Collab API Project", org_id=self.org["id"])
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

    def _join_org(self, org_id, inviter_id, user_id, email, role):
        inv = self.svc.invite_org_member(inviter_id, org_id, email, role)
        self.svc.accept_invitation(user_id, inv["token"])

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

    def _add_bob_to_org(self):
        bob_id, bob_token = self._register("bob")
        self._join_org(self.org["id"], self.alice_id, bob_id,
                       "bob@example.com", "viewer")
        return bob_id, bob_token

    def test_add_member_then_list(self):
        bob_id, _ = self._add_bob_to_org()
        st, _, raw = self._post(
            f"/api/investigation-records/{self.rec['id']}/members",
            {"user_id": bob_id, "role": "contributor"},
            token=self.alice_token)
        self.assertEqual(st, 201)
        member = json.loads(raw.decode("utf-8"))
        self.assertEqual(member["user_id"], bob_id)
        self.assertEqual(member["role"], "contributor")
        st, _, raw = self._get(
            f"/api/investigation-records/{self.rec['id']}/members",
            token=self.alice_token)
        self.assertEqual(st, 200)
        listed = json.loads(raw.decode("utf-8"))
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["user_id"], bob_id)
        self.assertEqual(listed["items"][0]["role"], "contributor")

    def test_remove_member_then_member_get_refused(self):
        bob_id, bob_token = self._add_bob_to_org()
        self.svc.add_investigation_member(
            self.alice_id, self.rec["id"], bob_id, role="contributor")
        st, _, raw = self._delete(
            f"/api/investigation-records/{self.rec['id']}/members/{bob_id}",
            token=self.alice_token)
        self.assertEqual(st, 200)
        removed = json.loads(raw.decode("utf-8"))
        self.assertTrue(removed["removed"])
        st_after, _, _ = self._get(
            f"/api/investigation-records/{self.rec['id']}",
            token=bob_token)
        st_unknown, _, _ = self._get(
            "/api/investigation-records/unknown-record-id",
            token=bob_token)
        self.assertEqual(st_after, st_unknown)

    def test_record_decision_then_get(self):
        st, _, raw = self._post(
            f"/api/investigation-records/{self.rec['id']}/decisions",
            {"summary": "Proceed with the test plan",
             "rationale": "Measured data supports it"},
            token=self.alice_token)
        self.assertEqual(st, 201)
        decision = json.loads(raw.decode("utf-8"))
        self.assertEqual(decision["decided_by"], self.alice_id)
        self.assertEqual(decision["summary"], "Proceed with the test plan")
        self.assertEqual(decision["status"], "recorded")
        st, _, raw = self._get(
            f"/api/investigation-records/{self.rec['id']}/decisions/"
            f"{decision['id']}",
            token=self.alice_token)
        self.assertEqual(st, 200)
        got = json.loads(raw.decode("utf-8"))
        self.assertEqual(got["id"], decision["id"])
        self.assertEqual(got["summary"], "Proceed with the test plan")

    def test_empty_decision_summary_refused_and_list_stays_zero(self):
        st, _, _ = self._post(
            f"/api/investigation-records/{self.rec['id']}/decisions",
            {"summary": ""}, token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._get(
            f"/api/investigation-records/{self.rec['id']}/decisions",
            token=self.alice_token)
        self.assertEqual(st, 200)
        listed = json.loads(raw.decode("utf-8"))
        self.assertEqual(listed["total"], 0)
        self.assertEqual(listed["items"], [])


if __name__ == "__main__":
    unittest.main()
