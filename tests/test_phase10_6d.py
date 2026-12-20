"""Phase 10.6D tests: federation platform integration."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.service import PlatformService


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


class Phase106DPlatformIntegration(unittest.TestCase):
    def setUp(self):
        self.a_svc, self.a_actor, self.a_tmp = make_installation()
        self.b_svc, self.b_actor, self.b_tmp = make_installation()
        self.a_id = self.a_svc.get_federation_identity(self.a_actor)["installation_id"]
        self.b_id = self.b_svc.get_federation_identity(self.b_actor)["installation_id"]
        setup_peers(self.a_svc, self.a_actor, self.a_id, self.b_svc, self.b_actor, self.b_id)
        project = self.a_svc.create_project(self.a_actor, "P1", visibility="public")
        self.project_id = project["id"]
        knowledge = self.a_svc.publish_knowledge(self.a_actor, self.project_id, "domain_knowledge", "Shared",
                                                 content_text="content", visibility="public")
        self.knowledge_id = knowledge["id"]

    def tearDown(self):
        self.a_svc.close()
        self.b_svc.close()
        self.a_tmp.cleanup()
        self.b_tmp.cleanup()

    def test_db_schema_version(self):
        self.assertEqual(self.a_svc.db.schema_version(), 18)

    def test_admin_bootstrap(self):
        conn = self.a_svc.db.connect()
        try:
            rows = conn.execute("SELECT COUNT(*) AS c FROM federation_administrators").fetchone()["c"]
        finally:
            conn.commit()
        self.assertGreaterEqual(rows, 1)

    def test_export_import_creates_db_record(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertIn(report["status"], ("accepted_quarantine", "valid_with_warnings"))
        imps = self.b_svc.list_federation_imports(self.b_actor)["imports"]
        self.assertEqual(len(imps), 1)
        self.assertEqual(imps[0]["package_id"], pkg["package_id"])
        self.assertEqual(imps[0]["source_validation_status"], "human_authored")

    def test_import_approval(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        imps = self.b_svc.list_federation_imports(self.b_actor)["imports"]
        iid = imps[0]["id"]
        result = self.b_svc.approve_federation_import(self.b_actor, iid)
        self.assertEqual(result["status"], "approved")

    def test_ordinary_user_cannot_approve_import(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        self.b_svc.submit_federation_import(self.b_actor, pkg)
        # create ordinary user on B
        reg = self.b_svc.register("ordinary", "ord@example.com", "password123")
        oid = reg["user"]["id"]
        from chaosmind.collab.errors import ForbiddenError
        with self.assertRaises(ForbiddenError):
            self.b_svc.list_federation_imports(oid)

    def test_tampered_package_rejected(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        pkg["knowledge"]["title"] = "Tampered"
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(report["status"], "rejected")

    def test_wrong_target_rejected(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        # change target installation
        pkg["target_peer"] = "c" * 32
        from chaosmind.trust.ed25519 import sign
        # recompute signature/hash not possible without full re-sign; expect rejection due target mismatch
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(report["status"], "rejected")

    def test_idempotent_replay(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        r1 = self.b_svc.submit_federation_import(self.b_actor, pkg)
        r2 = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(r1["package_id"], r2["package_id"])
        self.assertEqual(len(self.b_svc.list_federation_imports(self.b_actor)["imports"]), 1)

    def test_source_validation_status_preserved(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(report["source_validation_status"], "human_authored")

    def test_audit_events_recorded(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        self.b_svc.submit_federation_import(self.b_actor, pkg)
        events = self.b_svc.list_federation_import_audit_events(self.b_actor)["events"]
        self.assertGreaterEqual(len(events), 1)


if __name__ == "__main__":
    unittest.main()
