"""Tests for Phase 13 investigation-level members."""

import unittest

from chaosmind.collab.errors import (
    ForbiddenError,
    NotFoundError,
    ValidationError,
)

from tests.test_phase12_workspaces import WorkspaceTestCase


class Phase13InvestigationMemberTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.project = self._create_project(
            self.alice, "Member Project", org_id=self.org["id"])
        self.rec = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"],
            "Thermal study", "Why does cell 3 overheat?")

    def test_owner_adds_member_and_member_can_read(self):
        with self.assertRaises(NotFoundError):
            self.svc.get_investigation_record(self.bob["id"], self.rec["id"])
        member = self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"])
        self.assertEqual(member["investigation_id"], self.rec["id"])
        self.assertEqual(member["user_id"], self.bob["id"])
        self.assertEqual(member["role"], "contributor")
        self.assertEqual(member["added_by"], self.alice["id"])
        self.assertTrue(member["joined_at"])
        got = self.svc.get_investigation_record(self.bob["id"], self.rec["id"])
        self.assertEqual(got["id"], self.rec["id"])
        self.assertEqual(got["title"], "Thermal study")

    def test_member_of_other_organization_is_refused(self):
        dave = self._reg("dave")
        self.svc.create_organization(dave["id"], "Other Org")
        with self.assertRaises(ValidationError):
            self.svc.add_investigation_member(
                self.alice["id"], self.rec["id"], dave["id"])
        self.assertEqual(
            self.svc.list_investigation_members(
                self.alice["id"], self.rec["id"])["total"], 0)

    def test_non_owner_non_admin_cannot_add(self):
        inv = self.svc.invite_project_member(
            self.alice["id"], self.project["id"], self.bob["email"], "viewer")
        self.svc.accept_invitation(self.bob["id"], inv["token"])
        with self.assertRaises(ForbiddenError):
            self.svc.add_investigation_member(
                self.bob["id"], self.rec["id"], self.carol["id"])
        self.assertEqual(
            self.svc.list_investigation_members(
                self.alice["id"], self.rec["id"])["total"], 0)

    def test_add_twice_updates_role_and_leaves_one_row(self):
        first = self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"], role="viewer")
        second = self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"], role="admin")
        self.assertEqual(first["role"], "viewer")
        self.assertEqual(second["role"], "admin")
        self.assertEqual(second["joined_at"], first["joined_at"])
        listed = self.svc.list_investigation_members(
            self.alice["id"], self.rec["id"])
        self.assertEqual(listed["total"], 1)
        self.assertEqual(len(listed["items"]), 1)
        self.assertEqual(listed["items"][0]["user_id"], self.bob["id"])
        self.assertEqual(listed["items"][0]["role"], "admin")
        self.assertEqual(listed["items"][0]["added_by"], self.alice["id"])

    def test_removing_initiator_is_refused(self):
        with self.assertRaises(ValidationError) as ctx:
            self.svc.remove_investigation_member(
                self.alice["id"], self.rec["id"], self.alice["id"])
        self.assertIn("initiator", str(ctx.exception))

    def test_after_removal_member_can_no_longer_read(self):
        self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"])
        result = self.svc.remove_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"])
        self.assertTrue(result["removed"])
        self.assertEqual(result["user_id"], self.bob["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_investigation_record(self.bob["id"], self.rec["id"])
        with self.assertRaises(NotFoundError):
            self.svc.remove_investigation_member(
                self.alice["id"], self.rec["id"], self.bob["id"])


if __name__ == "__main__":
    unittest.main()
