"""Tests for Phase 13 workspace isolation."""

import json
import os
import tempfile
import unittest

from chaosmind.collab.errors import ForbiddenError, NotFoundError, ValidationError
from chaosmind.collab.service import PlatformService


class Phase13WorkspaceIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wsiso13")
        self.svc = PlatformService(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        self.alice = self._reg("alice")
        self.org = self.svc.create_organization(self.alice["id"], "Acme")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _reg(self, username):
        email = username + "@example.com"
        data = self.svc.register(username, email, "password123")
        return {"id": data["user"]["id"], "email": email}

    def _join_org(self, org_id, inviter_id, user, role):
        inv = self.svc.invite_org_member(
            inviter_id, org_id, user["email"], role)
        self.svc.accept_invitation(user["id"], inv["token"])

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

    def test_non_member_cannot_read_workspace_or_overview(self):
        ws = self.svc.create_workspace(
            self.alice["id"], self.org["id"], "Team Space")
        outsider = self._reg("outsider")
        # not-found is intended, it hides the workspace from non-members
        with self.assertRaises(NotFoundError):
            self.svc.get_workspace(outsider["id"], ws["id"])
        with self.assertRaises(NotFoundError):
            self.svc.workspace_overview(outsider["id"], ws["id"])

    def test_add_project_from_other_org_rejected(self):
        bob = self._reg("bob")
        ws = self.svc.create_workspace(
            self.alice["id"], self.org["id"], "Team Space")
        other_org = self.svc.create_organization(bob["id"], "Other Org")
        other_project = self.svc.create_project(
            bob["id"], "Other Project", org_id=other_org["id"],
            visibility="public")
        with self.assertRaises(ValidationError):
            self.svc.add_workspace_project(
                self.alice["id"], ws["id"], other_project["id"])

    def test_archived_workspace_refuses_changes(self):
        ws = self.svc.create_workspace(
            self.alice["id"], self.org["id"], "Team Space")
        project = self.svc.create_project(
            self.alice["id"], "Project One", org_id=self.org["id"])
        archived = self.svc.archive_workspace(self.alice["id"], ws["id"])
        self.assertIsNotNone(archived["archived_at"])
        with self.assertRaises(NotFoundError):
            self.svc.update_workspace(
                self.alice["id"], ws["id"], name="Renamed Space")
        with self.assertRaises(NotFoundError):
            self.svc.add_workspace_project(
                self.alice["id"], ws["id"], project["id"])

    def test_overview_does_not_leak_unshared_workflow(self):
        ws = self.svc.create_workspace(
            self.alice["id"], self.org["id"], "Team Space")
        p1 = self.svc.create_project(
            self.alice["id"], "Visible Project", org_id=self.org["id"])
        p2 = self.svc.create_project(
            self.alice["id"], "Hidden Project", org_id=self.org["id"])
        self.svc.add_workspace_project(
            self.alice["id"], ws["id"], p1["id"])
        self.svc.add_workspace_project(
            self.alice["id"], ws["id"], p2["id"])
        self._insert_workflow(p1["id"], self.alice["id"], "wf-visible",
                              "Visible Problem")
        self._insert_workflow(p2["id"], self.alice["id"], "wf-hidden",
                              "Hidden Problem")
        caller = self._reg("caller")
        self._join_org(self.org["id"], self.alice["id"], caller, "viewer")
        inv = self.svc.invite_project_member(
            self.alice["id"], p1["id"], caller["email"], "viewer")
        self.svc.accept_invitation(caller["id"], inv["token"])
        overview = self.svc.workspace_overview(caller["id"], ws["id"])
        by_project = {e["project_id"]: e for e in overview["projects"]}
        visible_entry = by_project[p1["id"]]
        self.assertTrue(visible_entry["accessible"])
        visible_ids = [w["id"] for w in visible_entry["workflows"]]
        self.assertIn("wf-visible", visible_ids)
        self.assertNotIn("wf-hidden", visible_ids)
        blob = json.dumps(overview)
        self.assertNotIn("wf-hidden", blob)
        self.assertNotIn("Hidden Problem", blob)
        self.assertIn("wf-visible", blob)
        self.assertIn("Visible Problem", blob)


if __name__ == "__main__":
    unittest.main()
