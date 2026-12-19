"""Tests for the Phase 12 problem workflow sharing API routes."""

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


class ProblemWorkflowShareAPITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wfapi12")
        self.tmp = tmp
        self.svc = PlatformService(
            db_path=os.path.join(tmp.name, "platform.db"),
            storage_dir=os.path.join(tmp.name, "uploads"),
        )
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "WF Share API Project", "desc", visibility="private")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _register(self, username):
        email = username + "@example.com"
        reg = self.svc.register(username, email, "password123")
        return reg["user"]["id"], reg["token"]

    def _add_project_member(self, user_id, email, role="viewer"):
        inv = self.svc.invite_project_member(
            self.actor_id, self.project["id"], email, role)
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

    def _patch(self, path, payload, token=None):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        body = json.dumps(payload).encode("utf-8")
        return self._dispatch("PATCH", path, headers=headers, body=body)

    def _delete(self, path, token=None):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        return self._dispatch("DELETE", path, headers=headers)

    def _create_workflow(self):
        path = f"/api/projects/{self.project['id']}/workflows"
        st, _, body = self._post(
            path, {"domain": "software_debugging"}, token=self.token)
        self.assertEqual(st, 201)
        data = json.loads(body.decode("utf-8"))
        return data["workflow_id"]

    def test_share_with_project_member(self):
        wf_id = self._create_workflow()
        user_id, token2 = self._register("member1")
        self._add_project_member(user_id, "member1@example.com")
        st, _, body = self._post(
            f"/api/workflows/{wf_id}/shares",
            {"user_id": user_id}, token=self.token)
        self.assertEqual(st, 201)
        share = json.loads(body.decode("utf-8"))
        self.assertEqual(share["workflow_id"], wf_id)
        self.assertEqual(share["user_id"], user_id)
        self.assertEqual(share["permission"], "view")
        st, _, body = self._get(f"/api/workflows/{wf_id}/shares", token=self.token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(len(data["shares"]), 1)
        self.assertEqual(data["shares"][0]["user_id"], user_id)
        st, _, body = self._get(f"/api/workflows/{wf_id}", token=token2)
        self.assertEqual(st, 200)

    def test_non_member_without_share_is_404_then_share_grants_access_then_revoke(self):
        wf_id = self._create_workflow()
        outsider_id, outsider_token = self._register("outsider1")
        st, _, body = self._get(f"/api/workflows/{wf_id}", token=outsider_token)
        self.assertEqual(st, 404)
        st, _, body = self._post(
            f"/api/workflows/{wf_id}/shares",
            {"user_id": outsider_id}, token=self.token)
        self.assertEqual(st, 201)
        st, _, body = self._get(f"/api/workflows/{wf_id}", token=outsider_token)
        self.assertEqual(st, 200)
        path = f"/api/workflows/{wf_id}/shares/{outsider_id}"
        st, _, body = self._delete(path, token=self.token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["user_id"], outsider_id)
        self.assertTrue(data["revoked"])
        st, _, body = self._get(f"/api/workflows/{wf_id}", token=outsider_token)
        self.assertEqual(st, 404)

    def test_patch_visibility_private_hides_from_project_viewer(self):
        wf_id = self._create_workflow()
        user_id, token2 = self._register("member2")
        self._add_project_member(user_id, "member2@example.com")
        st, _, body = self._patch(
            f"/api/workflows/{wf_id}", {"visibility": "private"}, token=self.token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["visibility"], "private")
        st, _, body = self._get(f"/api/workflows/{wf_id}", token=token2)
        self.assertEqual(st, 404)
        st, _, body = self._get(f"/api/workflows/{wf_id}", token=self.token)
        self.assertEqual(st, 200)

    def test_non_creator_non_admin_cannot_share(self):
        wf_id = self._create_workflow()
        user_id, token2 = self._register("member3")
        self._add_project_member(user_id, "member3@example.com")
        outsider_id, _ = self._register("outsider2")
        st, _, body = self._post(
            f"/api/workflows/{wf_id}/shares",
            {"user_id": outsider_id}, token=token2)
        self.assertEqual(st, 403)

    def test_invalid_visibility_gets_400(self):
        wf_id = self._create_workflow()
        st, _, body = self._patch(
            f"/api/workflows/{wf_id}", {"visibility": "bogus"}, token=self.token)
        self.assertEqual(st, 400)


if __name__ == "__main__":
    unittest.main()
