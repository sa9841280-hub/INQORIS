"""Tests for Phase 13 investigation decisions."""

import unittest

from chaosmind.collab.errors import (
    ForbiddenError,
    NotFoundError,
    ValidationError,
)

from tests.test_phase12_workspaces import WorkspaceTestCase


class Phase13InvestigationDecisionTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.project = self._create_project(
            self.alice, "Decision Project", org_id=self.org["id"])
        self.rec = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"],
            "Thermal study", "Why does cell 3 overheat?")

    def test_contributor_records_decision(self):
        self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"],
            role="contributor")
        decision = self.svc.record_investigation_decision(
            self.bob["id"], self.rec["id"], "Proceed with the test plan",
            rationale="Measured data supports it")
        self.assertTrue(decision["id"])
        self.assertEqual(decision["investigation_id"], self.rec["id"])
        self.assertEqual(decision["summary"], "Proceed with the test plan")
        self.assertEqual(decision["rationale"], "Measured data supports it")
        self.assertEqual(decision["status"], "recorded")
        self.assertEqual(decision["decided_by"], self.bob["id"])
        self.assertTrue(decision["created_at"])
        self.assertTrue(decision["updated_at"])
        listed = self.svc.list_investigation_decisions(
            self.alice["id"], self.rec["id"])
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["id"], decision["id"])
        got = self.svc.get_investigation_decision(
            self.alice["id"], self.rec["id"], decision["id"])
        self.assertEqual(got, decision)

    def test_empty_summary_raises_validation_error(self):
        for bad in ("", "   ", None):
            with self.assertRaises(ValidationError):
                self.svc.record_investigation_decision(
                    self.alice["id"], self.rec["id"], bad)

    def test_viewer_only_member_cannot_record_but_can_list(self):
        inv = self.svc.invite_project_member(
            self.alice["id"], self.project["id"], self.bob["email"], "viewer")
        self.svc.accept_invitation(self.bob["id"], inv["token"])
        self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"], role="viewer")
        with self.assertRaises(ForbiddenError):
            self.svc.record_investigation_decision(
                self.bob["id"], self.rec["id"], "Viewer tries to decide")
        listed = self.svc.list_investigation_decisions(
            self.bob["id"], self.rec["id"])
        self.assertEqual(listed["total"], 0)
        self.assertEqual(listed["items"], [])

    def test_decision_from_another_investigation_not_found(self):
        other = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"],
            "Second study", "Does the fan help?")
        decision = self.svc.record_investigation_decision(
            self.alice["id"], other["id"], "Keep the second study open")
        with self.assertRaises(NotFoundError):
            self.svc.get_investigation_decision(
                self.alice["id"], self.rec["id"], decision["id"])
        got = self.svc.get_investigation_decision(
            self.alice["id"], other["id"], decision["id"])
        self.assertEqual(got["id"], decision["id"])


if __name__ == "__main__":
    unittest.main()
