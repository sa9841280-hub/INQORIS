"""Tests for the Phase 13 investigation model service."""

import unittest

from chaosmind.collab.errors import (
    ForbiddenError,
    NotFoundError,
    ValidationError,
)

from tests.test_phase12_workspaces import WorkspaceTestCase


class Phase13InvestigationModelTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.project = self._create_project(
            self.alice, "Model Project", org_id=self.org["id"])

    def _create(self, **kwargs):
        payload = {"title": "Thermal study",
                   "question": "Why does cell 3 overheat?"}
        payload.update(kwargs)
        return self.svc.create_investigation_record(
            self.alice["id"], self.project["id"], **payload)

    def test_create_returns_all_fields(self):
        rec = self._create(
            domain="engineering", description="Battery thermal study",
            objectives=["measure temperature", "check separator"],
            lifecycle_state="active")
        self.assertEqual(rec["title"], "Thermal study")
        self.assertEqual(rec["question"], "Why does cell 3 overheat?")
        self.assertEqual(rec["domain"], "engineering")
        self.assertEqual(rec["description"], "Battery thermal study")
        self.assertEqual(
            rec["objectives"], ["measure temperature", "check separator"])
        self.assertEqual(rec["lifecycle_state"], "active")
        self.assertIsNone(rec["archived_at"])
        self.assertEqual(rec["initiator_id"], self.alice["id"])
        self.assertEqual(rec["project_id"], self.project["id"])
        self.assertTrue(rec["created_at"])
        self.assertTrue(rec["updated_at"])
        defaults = self._create()
        self.assertEqual(defaults["domain"], "")
        self.assertIsNone(defaults["description"])
        self.assertEqual(defaults["objectives"], [])
        self.assertEqual(defaults["lifecycle_state"], "draft")

    def test_missing_or_empty_title_and_question_raise_validation_error(self):
        cases = (
            {"title": "", "question": "Q"},
            {"title": "   ", "question": "Q"},
            {"title": None, "question": "Q"},
            {"title": "T", "question": ""},
            {"title": "T", "question": "   "},
            {"title": "T", "question": None},
        )
        for case in cases:
            with self.assertRaises(ValidationError):
                self._create(**case)
        with self.assertRaises(ValidationError):
            self._create(lifecycle_state="archived")
        with self.assertRaises(ValidationError):
            self._create(lifecycle_state="bogus")

    def test_get_refuses_non_member_with_existing_error(self):
        rec = self._create()
        outsider = self._reg("outsider")
        with self.assertRaises(NotFoundError):
            self.svc.get_investigation_record(outsider["id"], rec["id"])
        got = self.svc.get_investigation_record(self.alice["id"], rec["id"])
        self.assertEqual(got["id"], rec["id"])

    def test_update_non_owner_admin_refused_and_owner_works(self):
        rec = self._create()
        inv = self.svc.invite_project_member(
            self.alice["id"], self.project["id"], self.bob["email"], "viewer")
        self.svc.accept_invitation(self.bob["id"], inv["token"])
        with self.assertRaises(ForbiddenError):
            self.svc.update_investigation_record(
                self.bob["id"], rec["id"], title="Changed by viewer")
        with self.assertRaises(ValidationError):
            self.svc.update_investigation_record(
                self.alice["id"], rec["id"], title="  ")
        with self.assertRaises(ValidationError):
            self.svc.update_investigation_record(
                self.alice["id"], rec["id"], lifecycle_state="active")
        updated = self.svc.update_investigation_record(
            self.alice["id"], rec["id"], title="New title",
            description="New description", objectives=["one"])
        self.assertEqual(updated["title"], "New title")
        self.assertEqual(updated["description"], "New description")
        self.assertEqual(updated["objectives"], ["one"])
        self.assertEqual(updated["lifecycle_state"], "draft")
        updated = self.svc.transition_investigation_record(
            rec["id"], self.project["id"], self.alice["id"], "active")
        self.assertEqual(updated["lifecycle_state"], "active")
        self.assertEqual(updated["status"], "active")
        self.assertEqual(updated["question"], rec["question"])
        self.assertEqual(updated["created_at"], rec["created_at"])

    def test_list_filters_and_hides_archived_by_default(self):
        draft = self._create(title="Draft one")
        active1 = self._create(title="Active one", lifecycle_state="active")
        active2 = self._create(title="Active two", lifecycle_state="active")
        archived = self._create(title="Archived one",
                                lifecycle_state="active")
        self.svc.archive_investigation_record(
            self.alice["id"], archived["id"], reason="no longer needed")
        default = self.svc.list_investigation_records(
            self.alice["id"], self.project["id"])
        self.assertEqual(default["total"], 3)
        self.assertEqual(
            {item["id"] for item in default["items"]},
            {draft["id"], active1["id"], active2["id"]})
        active = self.svc.list_investigation_records(
            self.alice["id"], self.project["id"], lifecycle_state="active")
        self.assertEqual(active["total"], 2)
        self.assertEqual(
            {item["id"] for item in active["items"]},
            {active1["id"], active2["id"]})
        only_archived = self.svc.list_investigation_records(
            self.alice["id"], self.project["id"], lifecycle_state="archived")
        self.assertEqual(only_archived["total"], 1)
        self.assertEqual(only_archived["items"][0]["id"], archived["id"])

    def test_archive_is_idempotent_and_blocks_later_update(self):
        rec = self._create()
        first = self.svc.archive_investigation_record(
            self.alice["id"], rec["id"], reason="no longer needed")
        self.assertEqual(first["lifecycle_state"], "archived")
        self.assertIsNotNone(first["archived_at"])
        second = self.svc.archive_investigation_record(
            self.alice["id"], rec["id"], reason="no longer needed")
        self.assertEqual(second, first)
        with self.assertRaises(NotFoundError):
            self.svc.update_investigation_record(
                self.alice["id"], rec["id"], title="After archive")


if __name__ == "__main__":
    unittest.main()
