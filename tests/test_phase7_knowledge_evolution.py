"""Phase 7 tests: knowledge evolution engine."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from chaosmind.collab.service import PlatformService


class Phase7KnowledgeEvolutionTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.now = [1_700_000_000.0]
        self.svc = PlatformService(
            db_path=self.db_path,
            storage_dir=self.storage_dir,
            clock=lambda: self.now[0],
            session_ttl_seconds=3600,
            invitation_ttl_seconds=600,
            max_upload_bytes=2048,
        )

    def tearDown(self):
        try:
            self.svc.close()
        finally:
            self.tmp.cleanup()

    def reg(self, username, password="password123"):
        email = username + "@example.com"
        data = self.svc.register(username, email, password)
        return {"id": data["user"]["id"], "username": username,
                "email": email, "token": data["token"]}

    def make_project(self, owner, name="proj", visibility="private"):
        return self.svc.create_project(owner["id"], name, visibility=visibility)

    def publish(self, owner, project, title="Finding", ai_generated=False,
                validation_status="human_authored", visibility=None,
                content_text="content"):
        return self.svc.publish_knowledge(
            owner["id"], source_project_reference=project["id"],
            asset_type="research_finding", title=title,
            description="desc", content_text=content_text,
            validation_status=validation_status, ai_generated=ai_generated,
            visibility=visibility)

    def test_schema_version_6(self):
        self.assertEqual(self.svc.db.schema_version(), 15)
        db2 = Database(self.db_path)
        self.assertEqual(db2.migrate(), [])
        self.assertEqual(db2.schema_version(), 15)
        db2.close()

    def test_validation_lifecycle_transitions(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        k = self.publish(alice, proj, title="K1")
        self.assertEqual(k["evolution_status"], "proposed")
        # proposed -> under_review
        k = self.svc.submit_knowledge_for_review(alice["id"], k["id"], comment="review")
        self.assertEqual(k["evolution_status"], "under_review")
        # under_review -> evidence_supported requires evidence
        with self.assertRaises(ValidationError):
            self.svc.mark_knowledge_evidence_supported(alice["id"], k["id"])
        k = self.svc.mark_knowledge_evidence_supported(alice["id"], k["id"],
                                                      evidence_refs=["ev1"])
        self.assertEqual(k["evolution_status"], "evidence_supported")
        # evidence_supported -> independently_validated requires evidence
        k = self.svc.validate_knowledge_independently(alice["id"], k["id"],
                                                     evidence_refs=["ev2"])
        self.assertEqual(k["evolution_status"], "independently_validated")
        # version recorded
        versions = self.svc.list_knowledge_versions(alice["id"], k["id"])
        self.assertGreaterEqual(len(versions["versions"]), 1)

    def test_ai_generated_cannot_be_independently_validated(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        k = self.publish(alice, proj, title="AIK", ai_generated=True)
        self.svc.submit_knowledge_for_review(alice["id"], k["id"])
        self.svc.mark_knowledge_evidence_supported(alice["id"], k["id"],
                                                  evidence_refs=["ev1"])
        with self.assertRaises(ForbiddenError):
            self.svc.validate_knowledge_independently(alice["id"], k["id"],
                                                     evidence_refs=["ev2"])

    def test_invalid_transition_rejected(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        k = self.publish(alice, proj, title="K2")
        # proposed -> evidence_supported invalid
        with self.assertRaises(ConflictError):
            self.svc.mark_knowledge_evidence_supported(alice["id"], k["id"],
                                                      evidence_refs=["ev1"])

    def test_contradicted_and_withdrawn_retain_history(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        k = self.publish(alice, proj, title="K3")
        self.svc.submit_knowledge_for_review(alice["id"], k["id"])
        self.svc.mark_knowledge_evidence_supported(alice["id"], k["id"],
                                                  evidence_refs=["ev1"])
        k = self.svc.mark_knowledge_contradicted(alice["id"], k["id"],
                                                evidence_refs=["ev2"], comment="conflict")
        self.assertEqual(k["evolution_status"], "contradicted")
        k = self.svc.withdraw_knowledge(alice["id"], k["id"], comment="withdrawn")
        self.assertEqual(k["evolution_status"], "withdrawn")
        # withdrawn is terminal
        with self.assertRaises(ConflictError):
            self.svc.submit_knowledge_for_review(alice["id"], k["id"])

    def test_outdated_transition(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        k = self.publish(alice, proj, title="K4")
        self.svc.submit_knowledge_for_review(alice["id"], k["id"])
        self.svc.mark_knowledge_evidence_supported(alice["id"], k["id"],
                                                  evidence_refs=["ev1"])
        self.svc.validate_knowledge_independently(alice["id"], k["id"],
                                                 evidence_refs=["ev2"])
        k = self.svc.mark_knowledge_outdated(alice["id"], k["id"], comment="stale")
        self.assertEqual(k["evolution_status"], "outdated")

    def test_relationships_and_cycle_prevention(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        a = self.publish(alice, proj, title="A")
        b = self.publish(alice, proj, title="B")
        c = self.publish(alice, proj, title="C")
        rel = self.svc.add_knowledge_relationship(
            alice["id"], a["id"], b["id"], "depends_on", reason="a needs b")
        self.assertEqual(rel["relation_type"], "depends_on")
        # cycle: b -> a would cycle
        with self.assertRaises(ConflictError):
            self.svc.add_knowledge_relationship(
                alice["id"], b["id"], a["id"], "depends_on")
        # self relation invalid
        with self.assertRaises(ValidationError):
            self.svc.add_knowledge_relationship(
                alice["id"], a["id"], a["id"], "related_to")
        # list
        listed = self.svc.list_knowledge_relationships(alice["id"], a["id"])
        self.assertEqual(len(listed["relationships"]), 1)
        # remove
        self.svc.remove_knowledge_relationship(alice["id"], rel["id"])
        listed = self.svc.list_knowledge_relationships(alice["id"], a["id"])
        self.assertEqual(len(listed["relationships"]), 0)

    def test_ai_generated_relationship_flag(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        a = self.publish(alice, proj, title="A")
        b = self.publish(alice, proj, title="B")
        rel = self.svc.add_knowledge_relationship(
            alice["id"], a["id"], b["id"], "related_to", reason="ai guess",
            ai_generated=True)
        self.assertTrue(rel["ai_generated"])

    def test_cross_project_permission_isolation(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        proj_a = self.make_project(alice, name="pa")
        proj_b = self.make_project(bob, name="pb")
        k = self.publish(alice, proj_a, title="Secret", visibility="project")
        # bob cannot see
        with self.assertRaises(NotFoundError):
            self.svc.get_knowledge(bob["id"], k["id"])
        # search as bob excludes private
        res = self.svc.search_knowledge_evolution(actor_id=bob["id"], q="Secret")
        self.assertEqual(res["total"], 0)
        # public knowledge discoverable
        pub_proj = self.make_project(alice, name="pub", visibility="public")
        k2 = self.publish(alice, pub_proj, title="PublicFind", visibility="public")
        res2 = self.svc.search_knowledge_evolution(actor_id=bob["id"], q="PublicFind")
        self.assertEqual(res2["total"], 1)

    def test_retrieve_relevant_knowledge(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        self.publish(alice, proj, title="throughput issue", content_text="throughput dropped assembly")
        ret = self.svc.retrieve_relevant_knowledge(alice["id"], "throughput dropped assembly", "engineering")
        self.assertGreaterEqual(ret["count"], 1)

    def test_investigation_knowledge_links(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        k = self.publish(alice, proj, title="K")
        # autonomous investigation
        inv = self.svc.create_autonomous_investigation(
            alice["id"], title="inv", problem_statement="diagnose why throughput dropped",
            project_reference=proj["id"])
        link = self.svc.link_knowledge_to_investigation(
            alice["id"], inv["id"], k["id"], influence_type="retrieved", note="test")
        self.assertEqual(link["influence_type"], "retrieved")
        listed = self.svc.list_investigation_knowledge(alice["id"], inv["id"])
        self.assertEqual(len(listed["links"]), 1)

    def test_enrich_autonomous_plan_with_knowledge(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        self.publish(alice, proj, title="throughput", content_text="throughput dropped")
        inv = self.svc.create_autonomous_investigation(
            alice["id"], title="inv2", problem_statement="diagnose why throughput dropped",
            project_reference=proj["id"])
        res = self.svc.enrich_autonomous_plan_with_knowledge(alice["id"], inv["id"])
        self.assertIn("retrieved", res)
        self.assertIn("knowledge", res)

    def test_pattern_detection(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        inv1 = self.svc.create_autonomous_investigation(
            alice["id"], title="i1", problem_statement="throughput dropped in assembly line",
            project_reference=proj["id"])
        inv2 = self.svc.create_autonomous_investigation(
            alice["id"], title="i2", problem_statement="throughput dropped in assembly line again",
            project_reference=proj["id"])
        res = self.svc.detect_knowledge_patterns(alice["id"], domain="engineering")
        self.assertIn("patterns", res)

    def test_validation_event_actor_preserved(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        k = self.publish(alice, proj, title="K5")
        self.svc.submit_knowledge_for_review(alice["id"], k["id"])
        with self.svc.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM knowledge_validation_events WHERE knowledge_id = ?",
                (k["id"],)).fetchall()
            self.assertTrue(rows)
            self.assertEqual(rows[0]["actor_id"], alice["id"])

    def test_version_history_preserves_previous(self):
        alice = self.reg("alice")
        proj = self.make_project(alice)
        k = self.publish(alice, proj, title="KV")
        self.svc.submit_knowledge_for_review(alice["id"], k["id"])
        v = self.svc.list_knowledge_versions(alice["id"], k["id"])
        self.assertGreaterEqual(len(v["versions"]), 1)


if __name__ == "__main__":
    unittest.main()
