"""Phase 10.5 tests: knowledge network intelligence."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.service import PlatformService


class Phase105NetworkIntelligence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.other = self.svc.register("other", "other@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.other_id = self.other["user"]["id"]
        self.project = self.svc.create_project(self.owner_id, "P1", visibility="public")
        self.private_project = self.svc.create_project(self.owner_id, "PrivateP", visibility="private")
        self.asset = self.svc.publish_knowledge(
            self.owner_id, self.project["id"], "domain_knowledge", "Shared know",
            content_text="content", visibility="public")
        self.private_asset = self.svc.publish_knowledge(
            self.owner_id, self.private_project["id"], "domain_knowledge", "Secret know",
            content_text="secret", visibility="project")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_network_accessible_only(self):
        network = self.svc.analyze_knowledge_network(self.other_id)
        ids = [n["id"] for n in network["nodes"]]
        self.assertIn(self.asset["id"], ids)
        self.assertNotIn(self.private_asset["id"], ids)

    def test_trust_indicators(self):
        trust = self.svc.get_knowledge_trust_indicators(self.owner_id, self.asset["id"])
        self.assertEqual(trust["knowledge_id"], self.asset["id"])
        self.assertIn("provenance", trust)
        self.assertIn("evidence", trust)
        self.assertIn("limitations", trust)

    def test_gaps_detected(self):
        gaps = self.svc.detect_knowledge_gaps(self.owner_id)
        ids = [g["knowledge_id"] for g in gaps["knowledge_gaps"]]
        self.assertIn(self.asset["id"], ids)

    def test_private_gap_isolation(self):
        gaps = self.svc.detect_knowledge_gaps(self.other_id)
        ids = [g["knowledge_id"] for g in gaps["knowledge_gaps"]]
        self.assertNotIn(self.private_asset["id"], ids)

    def test_cross_project_insights(self):
        insights = self.svc.get_cross_project_insights(self.owner_id, problem_text="Shared")
        self.assertGreaterEqual(len(insights["relevant_knowledge"]), 1)

    def test_large_graph_bounded(self):
        network = self.svc.analyze_knowledge_network(self.owner_id, limit=1)
        self.assertLessEqual(len(network["nodes"]), 1)

    def test_trust_does_not_change_validation(self):
        before = self.svc.get_knowledge(self.owner_id, self.asset["id"])["validation_status"]
        self.svc.get_knowledge_trust_indicators(self.owner_id, self.asset["id"])
        after = self.svc.get_knowledge(self.owner_id, self.asset["id"])["validation_status"]
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
