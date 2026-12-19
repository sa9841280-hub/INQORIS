"""Tests for Phase 12 shared workspaces."""

import os
import tempfile
import unittest

from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from chaosmind.collab.service import PlatformService


class WorkspaceTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.svc = PlatformService(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        self.alice = self._reg("alice")
        self.bob = self._reg("bob")
        self.carol = self._reg("carol")
        self.org = self.svc.create_organization(self.alice["id"], "Acme")
        self._join_org(self.org["id"], self.alice["id"], self.bob, "viewer")
        self._join_org(self.org["id"], self.alice["id"], self.carol, "admin")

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

    def _create_project(self, actor, name, org_id=None):
        return self.svc.create_project(actor["id"], name, org_id=org_id)


class WorkspaceLifecycleTests(WorkspaceTestCase):
    def test_create_list_get_update_and_archive(self):
        ws = self.svc.create_workspace(
            self.alice["id"], self.org["id"], "Team Space", "A shared space")
        self.assertEqual(ws["name"], "Team Space")
        self.assertEqual(ws["slug"], "team-space")
        self.assertEqual(ws["project_count"], 0)
        listed = self.svc.list_workspaces(self.alice["id"], self.org["id"])
        self.assertEqual(len(listed["workspaces"]), 1)
        self.assertEqual(listed["workspaces"][0]["id"], ws["id"])
        got = self.svc.get_workspace(self.alice["id"], ws["id"])
        self.assertEqual(got["id"], ws["id"])
        self.assertEqual(got["projects"], [])
        self.assertEqual(got["project_count"], 0)
        updated = self.svc.update_workspace(
            self.alice["id"], ws["id"], name="Team Space v2")
        self.assertEqual(updated["name"], "Team Space v2")
        archived = self.svc.archive_workspace(
            self.alice["id"], ws["id"])
        self.assertIsNotNone(archived["archived_at"])
        listed = self.svc.list_workspaces(self.alice["id"], self.org["id"])
        self.assertEqual(listed["workspaces"], [])
        with self.assertRaises(NotFoundError):
            self.svc.get_workspace(self.alice["id"], ws["id"])


class WorkspacePermissionTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.ws = self.svc.create_workspace(
            self.alice["id"], self.org["id"], "Team Space")
        self.project = self._create_project(
            self.alice, "Project One", org_id=self.org["id"])

    def test_ordinary_member_cannot_create_update_archive(self):
        with self.assertRaises(ForbiddenError):
            self.svc.create_workspace(
                self.bob["id"], self.org["id"], "Bob Workspace")
        with self.assertRaises(ForbiddenError):
            self.svc.update_workspace(
                self.bob["id"], self.ws["id"], name="Nope")
        with self.assertRaises(ForbiddenError):
            self.svc.archive_workspace(self.bob["id"], self.ws["id"])

    def test_ordinary_member_cannot_add_or_remove_projects(self):
        with self.assertRaises(ForbiddenError):
            self.svc.add_workspace_project(
                self.bob["id"], self.ws["id"], self.project["id"])
        with self.assertRaises(ForbiddenError):
            self.svc.remove_workspace_project(
                self.bob["id"], self.ws["id"], self.project["id"])

    def test_admin_can_update_and_archive(self):
        updated = self.svc.update_workspace(
            self.carol["id"], self.ws["id"], name="Team Space v3")
        self.assertEqual(updated["name"], "Team Space v3")
        archived = self.svc.archive_workspace(
            self.carol["id"], self.ws["id"])
        self.assertIsNotNone(archived["archived_at"])


class WorkspaceSlugTests(WorkspaceTestCase):
    def test_duplicate_slug_raises_conflict(self):
        self.svc.create_workspace(
            self.alice["id"], self.org["id"], "Shared Space")
        with self.assertRaises(ConflictError):
            self.svc.create_workspace(
                self.alice["id"], self.org["id"], "Shared Space")
        with self.assertRaises(ConflictError):
            self.svc.create_workspace(
                self.alice["id"], self.org["id"], "Other", slug="shared-space")


class WorkspaceProjectLinkTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.ws = self.svc.create_workspace(
            self.alice["id"], self.org["id"], "Team Space")
        self.p1 = self._create_project(
            self.alice, "Project One", org_id=self.org["id"])
        self.p2 = self._create_project(
            self.alice, "Project Two", org_id=self.org["id"])

    def test_add_list_remove_project(self):
        self.svc.add_workspace_project(
            self.alice["id"], self.ws["id"], self.p1["id"])
        self.svc.add_workspace_project(
            self.alice["id"], self.ws["id"], self.p2["id"])
        links = self.svc.list_workspace_projects(
            self.alice["id"], self.ws["id"])["projects"]
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0]["project_id"], self.p1["id"])
        self.assertEqual(links[0]["name"], "Project One")
        self.assertEqual(links[0]["added_by"], self.alice["id"])
        listed = self.svc.list_workspaces(self.alice["id"], self.org["id"])
        self.assertEqual(listed["workspaces"][0]["project_count"], 2)
        got = self.svc.get_workspace(self.alice["id"], self.ws["id"])
        self.assertEqual(got["project_count"], 2)
        self.assertEqual(len(got["projects"]), 2)
        with self.assertRaises(ConflictError):
            self.svc.add_workspace_project(
                self.alice["id"], self.ws["id"], self.p1["id"])
        self.svc.remove_workspace_project(
            self.alice["id"], self.ws["id"], self.p1["id"])
        links = self.svc.list_workspace_projects(
            self.alice["id"], self.ws["id"])["projects"]
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["project_id"], self.p2["id"])
        with self.assertRaises(NotFoundError):
            self.svc.remove_workspace_project(
                self.alice["id"], self.ws["id"], self.p1["id"])

    def test_add_project_requires_project_view(self):
        bob_project = self._create_project(self.bob, "Bob Private Project")
        with self.assertRaises(NotFoundError):
            self.svc.add_workspace_project(
                self.alice["id"], self.ws["id"], bob_project["id"])

    def test_project_from_other_organization_is_rejected(self):
        other_org = self.svc.create_organization(self.bob["id"], "Other Org")
        other_project = self.svc.create_project(
            self.bob["id"], "Other Project",
            org_id=other_org["id"], visibility="public")
        with self.assertRaises(ValidationError):
            self.svc.add_workspace_project(
                self.alice["id"], self.ws["id"], other_project["id"])
