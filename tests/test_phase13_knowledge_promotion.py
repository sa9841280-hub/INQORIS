"""Tests for Phase 13 investigation finding promotion."""

import unittest

from chaosmind.collab.errors import ForbiddenError, NotFoundError
from chaosmind.collab.knowledge import VALIDATION_STATUSES

from tests.test_phase12_workspaces import WorkspaceTestCase


class Phase13KnowledgePromotionTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.svc.create_project(
            self.alice["id"], "Promotion Project", org_id=self.org["id"],
            visibility="organization")
        self.rec = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"],
            "Thermal study", "Why does cell 3 overheat?")

    def _set_investigation(self, validation_status=None, ai_assisted=None):
        with self.svc.db.transaction() as conn:
            if validation_status is not None:
                conn.execute(
                    "UPDATE investigations SET validation_status = ? "
                    "WHERE id = ?", (validation_status, self.rec["id"]))
            if ai_assisted is not None:
                conn.execute(
                    "UPDATE investigations SET ai_assisted = ? "
                    "WHERE id = ?", (1 if ai_assisted else 0, self.rec["id"]))

    def _promote(self, title="Finding one", **kwargs):
        return self.svc.promote_investigation_finding(
            self.alice["id"], self.rec["id"], title, **kwargs)

    def test_unvalidated_investigation_yields_weakest_status(self):
        asset = self._promote()
        self.assertTrue(asset["created"])
        self.assertEqual(asset["validation_status"], "human_authored")
        self.assertIn(asset["validation_status"], VALIDATION_STATUSES)
        self.assertFalse(asset["ai_generated"])
        self.assertEqual(asset["asset_type"], "research_finding")
        self.assertEqual(asset["source_investigation_id"], self.rec["id"])
        self.assertEqual(asset["visibility"], "project")
        metadata = asset["metadata"]
        self.assertEqual(set(metadata.keys()), {
            "investigation_id", "execution_id", "project_id", "artifact_id",
            "finding_id", "investigation_validation_status",
            "derived_from_validation_status", "promoted_by"})
        self.assertEqual(metadata["investigation_id"], self.rec["id"])
        self.assertEqual(metadata["project_id"], self.project["id"])
        self.assertEqual(metadata["promoted_by"], self.alice["id"])
        self.assertEqual(metadata["investigation_validation_status"],
                         "unvalidated")
        self.assertEqual(metadata["derived_from_validation_status"],
                         "unvalidated")

    def test_evaluator_validated_investigation_stays_human_authored(self):
        self._set_investigation(validation_status="evaluator_validated")
        asset = self._promote(title="Validated finding")
        self.assertTrue(asset["created"])
        self.assertEqual(asset["validation_status"], "human_authored")
        self.assertFalse(asset["ai_generated"])
        self.assertEqual(
            asset["metadata"]["investigation_validation_status"],
            "evaluator_validated")
        self.assertEqual(
            asset["metadata"]["derived_from_validation_status"],
            "evaluator_validated")

    def test_ai_assisted_investigation_yields_weakest_status(self):
        self._set_investigation(validation_status="evaluator_validated",
                                ai_assisted=True)
        asset = self._promote(title="AI assisted finding")
        self.assertTrue(asset["created"])
        self.assertEqual(asset["validation_status"], "ai_generated")
        self.assertTrue(asset["ai_generated"])
        self.assertEqual(
            asset["metadata"]["derived_from_validation_status"],
            "evaluator_validated")

    def test_same_title_twice_returns_existing_asset(self):
        first = self._promote(title="Repeated finding")
        second = self._promote(title="Repeated finding")
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(second["id"], first["id"])
        with self.svc.db.transaction() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM knowledge_assets "
                "WHERE source_investigation_id = ? AND title = ?",
                (self.rec["id"], "Repeated finding")).fetchone()[0]
        self.assertEqual(count, 1)
        refs = self.svc.list_investigation_refs(
            self.alice["id"], self.rec["id"], target_type="knowledge")
        self.assertEqual(refs["total"], 1)
        self.assertEqual(refs["items"][0]["target_id"], first["id"])
        self.assertEqual(refs["items"][0]["label"], "promoted finding")

    def test_viewer_only_member_is_refused(self):
        self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"], role="viewer")
        with self.assertRaises(ForbiddenError):
            self.svc.promote_investigation_finding(
                self.bob["id"], self.rec["id"], "Viewer finding")
        with self.svc.db.transaction() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM knowledge_assets "
                "WHERE source_investigation_id = ?",
                (self.rec["id"],)).fetchone()[0]
        self.assertEqual(count, 0)

    def test_archived_investigation_is_refused(self):
        self.svc.archive_investigation_record(
            self.alice["id"], self.rec["id"], reason="no longer needed")
        with self.assertRaises(NotFoundError):
            self._promote(title="Archived finding")


if __name__ == "__main__":
    unittest.main()
