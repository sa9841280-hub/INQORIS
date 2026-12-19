"""Tests for the Phase 12 workspace API routes."""

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


class WorkspaceAPITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wsapi12")
        self.tmp = tmp
        self.svc = PlatformService(
            db_path=os.path.join(tmp.name, "platform.db"),
            storage_dir=os.path.join(tmp.name, "uploads"),
        )
        reg = self.svc.register("alice", "alice@example.com", "password123")
        self.alice_id = reg["user"]["id"]
        self.alice_token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.org = self.svc.create_organization(self.alice_id, "Acme")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _register(self, username):
        email = username + "@example.com"
        reg = self.svc.register(username, email, "password123")
        return reg["user"]["id"], reg["token"]

    def _join_org(self, org_id, inviter_id, user, role):
        inv = self.svc.invite_org_member(
            inviter_id, org_id, user["email"], role)
        self.svc.accept_invitation(user["id"], inv["token"])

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

    def _create_workspace(self, name="Team Space"):
        st, _, body = self._post(
            f"/api/organizations/{self.org['id']}/workspaces",
            {"name": name}, token=self.alice_token)
        self.assertEqual(st, 201)
        return json.loads(body.decode("utf-8"))

    def _create_project(self):
        return self.svc.create_project(
            self.alice_id, "Project One", org_id=self.org["id"])

    def test_create_and_list_workspaces(self):
        ws = self._create_workspace()
        self.assertEqual(ws["name"], "Team Space")
        st, _, body = self._get(
            f"/api/organizations/{self.org['id']}/workspaces",
            token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(len(data["workspaces"]), 1)
        self.assertEqual(data["workspaces"][0]["id"], ws["id"])

    def test_get_patch_and_archive_workspace(self):
        ws = self._create_workspace()
        st, _, body = self._get(
            f"/api/workspaces/{ws['id']}", token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["id"], ws["id"])
        st, _, body = self._patch(
            f"/api/workspaces/{ws['id']}", {"name": "Renamed"},
            token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["name"], "Renamed")
        st, _, body = self._post(
            f"/api/workspaces/{ws['id']}/archive", {}, token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data["archived"])
        st, _, body = self._get(
            f"/api/workspaces/{ws['id']}", token=self.alice_token)
        self.assertEqual(st, 404)

    def test_add_and_remove_workspace_project(self):
        ws = self._create_workspace()
        project = self._create_project()
        st, _, body = self._post(
            f"/api/workspaces/{ws['id']}/projects",
            {"project_id": project["id"]}, token=self.alice_token)
        self.assertEqual(st, 201)
        st, _, body = self._get(
            f"/api/workspaces/{ws['id']}/projects", token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(len(data["projects"]), 1)
        self.assertEqual(data["projects"][0]["project_id"], project["id"])
        path = f"/api/workspaces/{ws['id']}/projects/{project['id']}"
        st, _, body = self._delete(path, token=self.alice_token)
        self.assertEqual(st, 200)
        st, _, body = self._get(
            f"/api/workspaces/{ws['id']}/projects", token=self.alice_token)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(len(data["projects"]), 0)

    def test_ordinary_member_create_forbidden(self):
        bob_id, bob_token = self._register("bob")
        self._join_org(
            self.org["id"], self.alice_id,
            {"id": bob_id, "email": "bob@example.com"}, "viewer")
        st, _, body = self._post(
            f"/api/organizations/{self.org['id']}/workspaces",
            {"name": "Bob Space"}, token=bob_token)
        self.assertEqual(st, 403)

    def test_duplicate_slug_conflict(self):
        self._create_workspace("Team Space")
        st, _, body = self._post(
            f"/api/organizations/{self.org['id']}/workspaces",
            {"name": "Team Space"}, token=self.alice_token)
        self.assertEqual(st, 409)

    def test_missing_workspace_not_found(self):
        st, _, body = self._get(
            "/api/workspaces/does-not-exist", token=self.alice_token)
        self.assertEqual(st, 404)


if __name__ == "__main__":
    unittest.main()
