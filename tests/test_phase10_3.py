"""Phase 10.3 tests: cross-project knowledge reuse and evidence network."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.service import PlatformService


class Phase103CrossProject(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.other = self.svc.register("other", "other@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.other_id = self.other["user"]["id"]
        self.p1 = self.svc.create_project(self.owner_id, "P1", visibility="public")
        self.p2 = self.svc.create_project(self.owner_id, "P2", visibility="public")
        self.asset = self.svc.publish_knowledge(
            self.owner_id, self.p1["id"], "domain_knowledge", "Shared know",
            content_text="content", visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_authorized_reuse_and_provenance(self):
        ref = self.svc.reference_knowledge(self.owner_id, self.asset["id"], self.p2["id"], note="reuse")
        self.assertEqual(ref["source_knowledge"]["id"], self.asset["id"])
        self.assertEqual(ref["source_knowledge"]["source_version"], self.asset["source_version"])
        prov = self.svc.get_knowledge_provenance(self.owner_id, self.asset["id"])
        self.assertEqual(prov["validation_status"], self.asset["validation_status"])
        self.assertTrue(any(r["id"] == ref["id"] for r in prov["reuse_references"]))

    def test_private_reuse_requires_access(self):
        private_asset = self.svc.publish_knowledge(
            self.owner_id, self.p1["id"], "domain_knowledge", "Private know",
            content_text="secret", visibility="project")
        with self.assertRaises(Exception):
            self.svc.reference_knowledge(self.other_id, private_asset["id"], self.p2["id"])

    def test_duplicate_reference_handled(self):
        r1 = self.svc.reference_knowledge(self.owner_id, self.asset["id"], self.p2["id"])
        r2 = self.svc.reference_knowledge(self.owner_id, self.asset["id"], self.p2["id"])
        self.assertEqual(r1["id"], r2["id"])

    def test_remove_reference_preserves_source(self):
        ref = self.svc.reference_knowledge(self.owner_id, self.asset["id"], self.p2["id"])
        self.svc.remove_knowledge_reference(self.owner_id, ref["id"])
        still = self.svc.get_knowledge(self.owner_id, self.asset["id"])
        self.assertEqual(still["id"], self.asset["id"])

    def test_entity_relationship_valid(self):
        rel = self.svc.create_entity_relationship(
            self.owner_id, "project", self.p1["id"], "project", self.p2["id"], "related")
        self.assertEqual(rel["relation_type"], "related")
        listed = self.svc.list_entity_relationships(self.owner_id, "project", self.p1["id"])
        self.assertTrue(any(r["id"] == rel["id"] for r in listed["relationships"]))

    def test_entity_relationship_invalid_type(self):
        with self.assertRaises(Exception):
            self.svc.create_entity_relationship(
                self.owner_id, "project", self.p1["id"], "project", self.p2["id"], "invalid")

    def test_entity_relationship_self_link(self):
        with self.assertRaises(Exception):
            self.svc.create_entity_relationship(
                self.owner_id, "project", self.p1["id"], "project", self.p1["id"], "related")

    def test_entity_relationship_unauthorized(self):
        with self.assertRaises(Exception):
            self.svc.create_entity_relationship(
                self.other_id, "project", self.p1["id"], "project", self.p2["id"], "related")

    def test_graph_bounded(self):
        self.svc.create_entity_relationship(
            self.owner_id, "project", self.p1["id"], "project", self.p2["id"], "related")
        graph = self.svc.get_relationship_graph(self.owner_id, "project", self.p1["id"], depth=2, limit=10)
        self.assertLessEqual(len(graph["edges"]), 10)
        self.assertGreaterEqual(len(graph["nodes"]), 1)

    def test_discover_no_leak(self):
        private_project = self.svc.create_project(self.owner_id, "PrivateProj", visibility="private")
        private_asset = self.svc.publish_knowledge(
            self.owner_id, private_project["id"], "domain_knowledge", "Secret know",
            content_text="secret", visibility="project")
        result = self.svc.discover_knowledge(self.other_id, q="Secret")
        self.assertFalse(any(a["id"] == private_asset["id"] for a in result["assets"]))

    def test_cycle_prevention(self):
        self.svc.create_entity_relationship(
            self.owner_id, "project", self.p1["id"], "project", self.p2["id"], "depends_on")
        with self.assertRaises(Exception):
            self.svc.create_entity_relationship(
                self.owner_id, "project", self.p2["id"], "project", self.p1["id"], "depends_on")

    def test_schema_version(self):
        self.assertEqual(self.svc.db.schema_version(), 24)


if __name__ == "__main__":
    unittest.main()
