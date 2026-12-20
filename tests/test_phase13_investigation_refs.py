"""Tests for Phase 13 investigation refs service."""

import unittest

from chaosmind.collab.errors import ForbiddenError, NotFoundError

from tests.test_phase12_workspaces import WorkspaceTestCase


class Phase13InvestigationRefTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.project = self._create_project(
            self.alice, "Ref Project", org_id=self.org["id"])
        self.rec = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"],
            "Thermal study", "Why does cell 3 overheat?")
        self.artifact = self.svc.create_artifact(
            self.alice["id"], self.project["id"], "report",
            "Report One", "Investigation report")

    def test_add_artifact_ref_and_read_back(self):
        ref = self.svc.add_investigation_ref(
            self.alice["id"], self.rec["id"], "artifact",
            self.artifact["id"], label="Report", note="Main report")
        self.assertTrue(ref["id"])
        self.assertEqual(ref["investigation_id"], self.rec["id"])
        self.assertEqual(ref["target_type"], "artifact")
        self.assertEqual(ref["target_id"], self.artifact["id"])
        self.assertEqual(ref["label"], "Report")
        self.assertEqual(ref["note"], "Main report")
        self.assertEqual(ref["linked_by"], self.alice["id"])
        self.assertTrue(ref["created_at"])
        listed = self.svc.list_investigation_refs(
            self.alice["id"], self.rec["id"])
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"], [ref])

    def test_same_triple_twice_gives_one_row(self):
        first = self.svc.add_investigation_ref(
            self.alice["id"], self.rec["id"], "artifact",
            self.artifact["id"], label="First", note="First note")
        second = self.svc.add_investigation_ref(
            self.alice["id"], self.rec["id"], "artifact",
            self.artifact["id"], label="Second")
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(second["label"], "Second")
        self.assertEqual(second["note"], "First note")
        self.assertEqual(second["created_at"], first["created_at"])
        listed = self.svc.list_investigation_refs(
            self.alice["id"], self.rec["id"])
        self.assertEqual(listed["total"], 1)
        self.assertEqual(len(listed["items"]), 1)
        self.assertEqual(listed["items"][0]["label"], "Second")

    def test_artifact_from_another_project_is_refused(self):
        other_project = self._create_project(
            self.alice, "Other Project", org_id=self.org["id"])
        other_artifact = self.svc.create_artifact(
            self.alice["id"], other_project["id"], "report",
            "Other Report", "From another project")
        with self.assertRaises(NotFoundError):
            self.svc.add_investigation_ref(
                self.alice["id"], self.rec["id"], "artifact",
                other_artifact["id"])
        self.assertEqual(
            self.svc.list_investigation_refs(
                self.alice["id"], self.rec["id"])["total"], 0)

    def test_decision_from_another_investigation_is_refused(self):
        other_rec = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"],
            "Second study", "Why does cell 4 overheat?")
        other_decision = self.svc.record_investigation_decision(
            self.alice["id"], other_rec["id"], "Other decision")
        with self.assertRaises(NotFoundError):
            self.svc.add_investigation_ref(
                self.alice["id"], self.rec["id"], "decision",
                other_decision["id"])
        own_decision = self.svc.record_investigation_decision(
            self.alice["id"], self.rec["id"], "Own decision")
        ref = self.svc.add_investigation_ref(
            self.alice["id"], self.rec["id"], "decision",
            own_decision["id"])
        self.assertEqual(ref["target_type"], "decision")
        self.assertEqual(ref["target_id"], own_decision["id"])

    def test_list_filter_and_viewer_cannot_add(self):
        shared_project = self.svc.create_project(
            self.alice["id"], "Shared Project", org_id=self.org["id"],
            visibility="organization")
        shared_rec = self.svc.create_investigation_record(
            self.alice["id"], shared_project["id"],
            "Shared study", "Why does cell 5 overheat?")
        shared_artifact = self.svc.create_artifact(
            self.alice["id"], shared_project["id"], "report",
            "Shared Report", "Visible to the organization")
        self.svc.add_investigation_ref(
            self.alice["id"], shared_rec["id"], "artifact",
            shared_artifact["id"])
        self.svc.add_investigation_ref(
            self.alice["id"], shared_rec["id"], "external",
            "https://example.com/dataset", label="Dataset")
        listed = self.svc.list_investigation_refs(
            self.alice["id"], shared_rec["id"])
        self.assertEqual(listed["total"], 2)
        filtered = self.svc.list_investigation_refs(
            self.alice["id"], shared_rec["id"], target_type="artifact")
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["target_type"], "artifact")
        self.assertEqual(filtered["items"][0]["target_id"],
                         shared_artifact["id"])
        empty = self.svc.list_investigation_refs(
            self.alice["id"], shared_rec["id"], target_type="evidence")
        self.assertEqual(empty["total"], 0)
        self.assertEqual(empty["items"], [])
        self.svc.add_investigation_member(
            self.alice["id"], shared_rec["id"], self.bob["id"],
            role="viewer")
        as_viewer = self.svc.list_investigation_refs(
            self.bob["id"], shared_rec["id"])
        self.assertEqual(as_viewer["total"], 2)
        with self.assertRaises(ForbiddenError):
            self.svc.add_investigation_ref(
                self.bob["id"], shared_rec["id"], "external",
                "https://example.com/other")


if __name__ == "__main__":
    unittest.main()
