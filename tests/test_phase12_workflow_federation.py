"""Tests for federation transfer of a published problem workflow result."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.service import PlatformService

from tests.test_phase12_workflow_publish import build_workflow


def make_installation():
    tmp = tempfile.TemporaryDirectory()
    db_path = os.path.join(tmp.name, "platform.db")
    storage_dir = os.path.join(tmp.name, "uploads")
    svc = PlatformService(db_path=db_path, storage_dir=storage_dir)
    reg = svc.register("admin", "admin@example.com", "password123")
    actor_id = reg["user"]["id"]
    svc.get_federation_identity(actor_id)
    return svc, actor_id, tmp


def setup_peers(a_svc, a_actor, a_id, b_svc, b_actor, b_id):
    a_svc.register_federation_peer(a_actor, b_id, b_svc.get_federation_identity(b_actor)["public_key"])
    b_svc.register_federation_peer(b_actor, a_id, a_svc.get_federation_identity(a_actor)["public_key"])
    a_peer = [p for p in a_svc.list_federation_peers(a_actor)["peers"] if p["installation_id"] == b_id][0]
    b_peer = [p for p in b_svc.list_federation_peers(b_actor)["peers"] if p["installation_id"] == a_id][0]
    a_svc.approve_federation_peer(a_actor, a_peer["id"], verified_fingerprint=b_svc.get_federation_identity(b_actor)["key_fingerprint"])
    b_svc.approve_federation_peer(b_actor, b_peer["id"], verified_fingerprint=a_svc.get_federation_identity(a_actor)["key_fingerprint"])


class Phase12WorkflowFederationTests(unittest.TestCase):
    def setUp(self):
        self.a_svc, self.a_actor, self.a_tmp = make_installation()
        self.b_svc, self.b_actor, self.b_tmp = make_installation()
        self.a_id = self.a_svc.get_federation_identity(self.a_actor)["installation_id"]
        self.b_id = self.b_svc.get_federation_identity(self.b_actor)["installation_id"]
        setup_peers(self.a_svc, self.a_actor, self.a_id, self.b_svc, self.b_actor, self.b_id)
        project = self.a_svc.create_project(self.a_actor, "WF Proj A", "d", visibility="private")
        result = build_workflow()
        self.workflow = self.a_svc.save_problem_workflow(
            self.a_actor, project["id"], result, domain="test")
        asset = self.a_svc.publish_problem_workflow(
            self.a_actor, self.workflow["id"])
        self.asset_id = asset["id"]
        self.asset_content_text = asset.get("content_text")
        confirmed = self.a_svc.get_knowledge(self.a_actor, self.asset_id)
        if not isinstance(confirmed, dict):
            raise AssertionError("published workflow knowledge asset missing")
        self.proj_b = self.b_svc.create_project(
            self.b_actor, "Target B", "d", visibility="public")

    def tearDown(self):
        self.a_svc.close()
        self.b_svc.close()
        self.a_tmp.cleanup()
        self.b_tmp.cleanup()

    def test_published_workflow_crosses_installations(self):
        pkg = self.a_svc.export_federation_knowledge(
            self.a_actor, self.asset_id, self.b_id)
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertIn(report["status"], ("accepted_quarantine", "valid_with_warnings"))
        imps = self.b_svc.list_federation_imports(self.b_actor)["imports"]
        self.assertEqual(len(imps), 1)
        self.assertEqual(imps[0]["source_knowledge_id"], self.asset_id)
        iid = imps[0]["id"]
        result = self.b_svc.approve_federation_import(
            self.b_actor, iid, target_project_reference=self.proj_b["id"])
        self.assertEqual(result["status"], "approved")
        got = self.b_svc.get_knowledge(self.b_actor, result["local_knowledge_id"])
        self.assertIsInstance(got, dict)
        self.assertEqual(got["title"], self.workflow["problem_name"])
        self.assertEqual(got["metadata"]["problem_workflow_id"], self.workflow["id"])
        self.assertIsInstance(got["content_text"], str)
        self.assertTrue(got["content_text"])
        self.assertEqual(got["content_text"], self.asset_content_text)
        events = self.b_svc.list_federation_import_audit_events(
            self.b_actor, import_id=iid)["events"]
        self.assertTrue(
            any(e["event_type"] == "federation_import_approved" for e in events), events)


if __name__ == "__main__":
    unittest.main()
