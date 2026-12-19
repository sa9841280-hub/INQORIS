"""Tests for the Phase 12 workspace overview route."""

import json
import unittest

from tests.test_phase12_workspace_api import WorkspaceAPITests


class WorkspaceOverviewTests(WorkspaceAPITests):
    def _create_named_project(self, name):
        return self.svc.create_project(
            self.alice_id, name, org_id=self.org["id"])

    def _add_project_to_workspace(self, ws, project):
        st, _, body = self._post(
            f"/api/workspaces/{ws['id']}/projects",
            {"project_id": project["id"]}, token=self.alice_token)
        self.assertEqual(st, 201)

    def _insert_workflow(self, project_id, actor_id, wf_id, problem_name,
                         visibility="project"):
        conn = self.svc.db.connect()
        conn.execute(
            "INSERT INTO problem_workflows "
            "(id, project_id, actor_id, domain, problem_name, status, "
            "validation_status, created_at, updated_at, visibility) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (wf_id, project_id, actor_id, "test", problem_name,
             "completed", "unvalidated", "2026-01-01T00:00:00Z",
             "2026-01-01T00:00:00Z", visibility))
        conn.commit()

    def _insert_investigation(self, project_id, inv_id, initiator_id,
                              execution_id):
        conn = self.svc.db.connect()
        conn.execute(
            "INSERT INTO investigations "
            "(id, project_id, initiator_id, execution_id, domain, "
            "result_json, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (inv_id, project_id, initiator_id, execution_id, "engineering",
             "{}", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))
        conn.commit()

    def _overview(self, ws, token=None):
        return self._get(f"/api/workspaces/{ws['id']}/overview", token=token)

    def test_overview_lists_two_projects_with_workflows_and_investigations(self):
        ws = self._create_workspace()
        p1 = self._create_named_project("Project One")
        p2 = self._create_named_project("Project Two")
        self._add_project_to_workspace(ws, p1)
        self._add_project_to_workspace(ws, p2)
        self._insert_workflow(p1["id"], self.alice_id, "wf-p1", "Problem One")
        self._insert_investigation(p1["id"], "inv-p1", self.alice_id, "exec-p1")
        self._insert_workflow(p2["id"], self.alice_id, "wf-p2", "Problem Two")
        self._insert_investigation(p2["id"], "inv-p2", self.alice_id, "exec-p2")
        st, _, body = self._overview(ws, token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["workspace"]["id"], ws["id"])
        self.assertEqual(data["workspace"]["name"], ws["name"])
        self.assertEqual(data["workspace"]["slug"], ws["slug"])
        self.assertEqual(data["workspace"]["organization_id"], self.org["id"])
        self.assertEqual(data["workspace"]["project_count"], 2)
        self.assertEqual(len(data["projects"]), 2)
        by_project = {e["project_id"]: e for e in data["projects"]}
        for pid in (p1["id"], p2["id"]):
            entry = by_project[pid]
            self.assertTrue(entry["accessible"])
            self.assertEqual(len(entry["workflows"]), 1)
            self.assertEqual(len(entry["investigations"]), 1)
        p1_entry = by_project[p1["id"]]
        self.assertEqual(p1_entry["project_name"], "Project One")
        wf = p1_entry["workflows"][0]
        self.assertEqual(wf["id"], "wf-p1")
        self.assertEqual(wf["title"], "Problem One")
        self.assertEqual(wf["domain"], "test")
        self.assertEqual(wf["validation_status"], "unvalidated")
        self.assertEqual(wf["visibility"], "project")
        inv = p1_entry["investigations"][0]
        self.assertEqual(inv["id"], "inv-p1")
        self.assertEqual(inv["status"], "completed")

    def test_workflow_the_actor_cannot_read_does_not_appear(self):
        ws = self._create_workspace()
        p1 = self._create_named_project("Project One")
        self._add_project_to_workspace(ws, p1)
        self._insert_workflow(p1["id"], self.alice_id, "wf-pub", "Public Problem")
        bob_id, _ = self._register("bob")
        self._insert_workflow(
            p1["id"], bob_id, "wf-priv", "Private Problem", visibility="private")
        st, _, body = self._overview(ws, token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        entry = data["projects"][0]
        self.assertTrue(entry["accessible"])
        self.assertEqual(len(entry["workflows"]), 1)
        self.assertEqual(entry["workflows"][0]["id"], "wf-pub")

    def test_project_the_actor_cannot_view_shows_accessible_false(self):
        ws = self._create_workspace()
        p1 = self._create_named_project("Project One")
        p2 = self._create_named_project("Project Two")
        self._add_project_to_workspace(ws, p1)
        self._add_project_to_workspace(ws, p2)
        bob_id, bob_token = self._register("bob")
        bob_user = {"id": bob_id, "email": "bob@example.com"}
        self._join_org(self.org["id"], self.alice_id, bob_user, "viewer")
        st, _, body = self._overview(ws, token=bob_token)
        self.assertEqual(st, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(len(data["projects"]), 2)
        for entry in data["projects"]:
            self.assertFalse(entry["accessible"])
            self.assertEqual(entry["workflows"], [])
            self.assertEqual(entry["investigations"], [])
        self.assertEqual(
            {e["project_name"] for e in data["projects"]},
            {"Project One", "Project Two"})

    def test_archived_workspace_overview_returns_404(self):
        ws = self._create_workspace()
        st, _, body = self._post(
            f"/api/workspaces/{ws['id']}/archive", {}, token=self.alice_token)
        self.assertEqual(st, 200)
        st, _, body = self._overview(ws, token=self.alice_token)
        self.assertEqual(st, 404)


if __name__ == "__main__":
    unittest.main()
