"""Phase 10.4 tests: knowledge governance and review."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.service import PlatformService


class Phase104Governance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.reviewer = self.svc.register("reviewer", "reviewer@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.reviewer_id = self.reviewer["user"]["id"]
        self.project = self.svc.create_project(self.owner_id, "P1", visibility="public")
        self.asset = self.svc.publish_knowledge(
            self.owner_id, self.project["id"], "domain_knowledge", "Know",
            content_text="content", visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_submit_review(self):
        review = self.svc.submit_knowledge_review(
            self.reviewer_id, self.asset["id"], "challenge", "needs evidence")
        self.assertEqual(review["review_type"], "challenge")
        self.assertEqual(review["status"], "open")
        self.assertEqual(review["source_knowledge_version"], self.asset["source_version"])

    def test_review_version_preserved(self):
        review = self.svc.submit_knowledge_review(
            self.reviewer_id, self.asset["id"], "challenge", "needs evidence")
        # update source knowledge validation (owner)
        self.svc.update_knowledge(self.owner_id, self.asset["id"], validation_status="experimentally_evaluated")
        fetched = self.svc.get_knowledge_review(self.reviewer_id, review["id"])
        self.assertEqual(fetched["source_knowledge_version"], self.asset["source_version"])

    def test_add_evidence(self):
        review = self.svc.submit_knowledge_review(
            self.reviewer_id, self.asset["id"], "challenge", "needs evidence")
        ev = self.svc.add_review_evidence(
            self.reviewer_id, review["id"], "contradictory", "project", self.project["id"], "counter")
        self.assertEqual(ev["evidence_type"], "contradictory")
        detailed = self.svc.get_knowledge_review(self.reviewer_id, review["id"])
        self.assertEqual(len(detailed["evidence"]), 1)

    def test_response_and_events(self):
        review = self.svc.submit_knowledge_review(
            self.reviewer_id, self.asset["id"], "challenge", "needs evidence")
        updated = self.svc.add_review_response(
            self.owner_id, review["id"], "addressed", status="responded")
        self.assertEqual(updated["status"], "responded")
        events = self.svc.list_review_events(self.reviewer_id, review["id"])
        self.assertGreaterEqual(len(events["events"]), 2)

    def test_escalate_review(self):
        review = self.svc.submit_knowledge_review(
            self.reviewer_id, self.asset["id"], "challenge", "needs evidence")
        escalated = self.svc.escalate_review(self.reviewer_id, review["id"], "escalate")
        self.assertEqual(escalated["status"], "escalated")

    def test_resolve_requires_source_admin(self):
        review = self.svc.submit_knowledge_review(
            self.reviewer_id, self.asset["id"], "challenge", "needs evidence")
        with self.assertRaises(Exception):
            self.svc.resolve_review(self.reviewer_id, review["id"], "resolved")
        resolved = self.svc.resolve_review(self.owner_id, review["id"], "resolved")
        self.assertEqual(resolved["status"], "resolved")

    def test_governance_decision_authority(self):
        # reviewer cannot record governance decision
        with self.assertRaises(Exception):
            self.svc.record_governance_decision(
                self.reviewer_id, self.asset["id"], "confirm", "no")
        # owner can
        decision = self.svc.record_governance_decision(
            self.owner_id, self.asset["id"], decision_type="confirm", rationale="ok",
            new_validation_status="experimentally_evaluated")
        self.assertEqual(decision["decision_type"], "confirm")
        updated_asset = self.svc.get_knowledge(self.owner_id, self.asset["id"])
        self.assertEqual(updated_asset["validation_status"], "experimentally_evaluated")

    def test_reviewer_cannot_change_source_status(self):
        # via governance only owner; already covered. Also update_knowledge requires admin.
        with self.assertRaises(Exception):
            self.svc.update_knowledge(self.reviewer_id, self.asset["id"],
                                     validation_status="independently_validated")

    def test_list_reviews_permission(self):
        self.svc.submit_knowledge_review(
            self.reviewer_id, self.asset["id"], "challenge", "needs evidence")
        listed = self.svc.list_knowledge_reviews(self.reviewer_id, knowledge_id=self.asset["id"])
        self.assertEqual(listed["total"], 1)
        # another user cannot see private project knowledge; use public asset but new user
        outsider = self.svc.register("outsider", "outsider@example.com", "password123")
        oid = outsider["user"]["id"]
        # knowledge is public, so outsider can see review; but no leak of private receiving project? none
        listed2 = self.svc.list_knowledge_reviews(oid, knowledge_id=self.asset["id"])
        self.assertEqual(listed2["total"], 1)

    def test_governance_decision_history(self):
        self.svc.record_governance_decision(
            self.owner_id, self.asset["id"], decision_type="confirm", rationale="ok")
        decisions = self.svc.list_governance_decisions(self.owner_id, knowledge_id=self.asset["id"])
        self.assertEqual(decisions["total"], 1)

    def test_schema_version(self):
        self.assertEqual(self.svc.db.schema_version(), 24)


if __name__ == "__main__":
    unittest.main()
