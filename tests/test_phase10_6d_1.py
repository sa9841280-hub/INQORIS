"""Phase 10.6D.1 tests: federation target enforcement and security remediation."""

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


def setup_peer(a_svc, a_actor, a_id, b_svc, b_actor, b_id):
    a_svc.register_federation_peer(a_actor, b_id, b_svc.get_federation_identity(b_actor)["public_key"])
    b_svc.register_federation_peer(b_actor, a_id, a_svc.get_federation_identity(a_actor)["public_key"])
    a_peer = [p for p in a_svc.list_federation_peers(a_actor)["peers"] if p["installation_id"] == b_id][0]
    b_peer = [p for p in b_svc.list_federation_peers(b_actor)["peers"] if p["installation_id"] == a_id][0]
    a_svc.approve_federation_peer(a_actor, a_peer["id"], verified_fingerprint=b_svc.get_federation_identity(b_actor)["key_fingerprint"])
    b_svc.approve_federation_peer(b_actor, b_peer["id"], verified_fingerprint=a_svc.get_federation_identity(a_actor)["key_fingerprint"])


class Phase106D1TargetEnforcement(unittest.TestCase):
    def setUp(self):
        self.a_svc, self.a_actor, self.a_tmp = make_installation()
        self.b_svc, self.b_actor, self.b_tmp = make_installation()
        self.c_svc, self.c_actor, self.c_tmp = make_installation()
        self.a_id = self.a_svc.get_federation_identity(self.a_actor)["installation_id"]
        self.b_id = self.b_svc.get_federation_identity(self.b_actor)["installation_id"]
        self.c_id = self.c_svc.get_federation_identity(self.c_actor)["installation_id"]
        setup_peer(self.a_svc, self.a_actor, self.a_id, self.b_svc, self.b_actor, self.b_id)
        setup_peer(self.a_svc, self.a_actor, self.a_id, self.c_svc, self.c_actor, self.c_id)
        project = self.a_svc.create_project(self.a_actor, "P1", visibility="public")
        knowledge = self.a_svc.publish_knowledge(self.a_actor, project["id"], "domain_knowledge", "Shared",
                                                 content_text="content", visibility="public")
        self.knowledge_id = knowledge["id"]

    def tearDown(self):
        self.a_svc.close()
        self.b_svc.close()
        self.c_svc.close()
        self.a_tmp.cleanup()
        self.b_tmp.cleanup()
        self.c_tmp.cleanup()

    def test_target_accepted_by_intended_installation(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertNotEqual(report["status"], "rejected")

    def test_target_rejected_by_wrong_installation(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.c_svc.submit_federation_import(self.c_actor, pkg)
        self.assertEqual(report["status"], "rejected")
        self.assertTrue(any("intended for this installation" in e for e in report.get("errors", [])))

    def test_tampered_target_rejected(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        pkg["target_peer"]["installation_id"] = self.c_id
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(report["status"], "rejected")

    def test_missing_target_rejected(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        del pkg["target_peer"]
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(report["status"], "rejected")

    def test_unapproved_peer_rejected(self):
        # revoke B's approval of A
        peer = [p for p in self.b_svc.list_federation_peers(self.b_actor)["peers"] if p["installation_id"] == self.a_id][0]
        self.b_svc.revoke_federation_peer(self.b_actor, peer["id"], reason="test")
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(report["status"], "rejected")

    def test_replay_duplicate_detection(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        self.b_svc.submit_federation_import(self.b_actor, pkg)
        r2 = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(len(self.b_svc.list_federation_imports(self.b_actor)["imports"]), 1)

    def test_approval_does_not_create_knowledge_in_inaccessible_project(self):
        pkg = self.a_svc.export_federation_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        self.b_svc.submit_federation_import(self.b_actor, pkg)
        imps = self.b_svc.list_federation_imports(self.b_actor)["imports"]
        iid = imps[0]["id"]
        # create project owned by another user on B
        reg = self.b_svc.register("other", "other@example.com", "password123")
        proj = self.b_svc.create_project(reg["user"]["id"], "OtherProj", visibility="public")
        # approving actor is admin, but target project inaccessible to admin? admin can access own projects only;
        # use a project id from another user; _project_role should not be admin/owner for importing admin
        result = self.b_svc.approve_federation_import(self.b_actor, iid, target_project_reference=proj["id"])
        self.assertEqual(result["status"], "approved")
        self.assertIsNone(result["local_knowledge_id"])

    def test_ordinary_user_cannot_list_imports(self):
        reg = self.b_svc.register("ordinary", "ord@example.com", "password123")
        from chaosmind.collab.errors import ForbiddenError
        with self.assertRaises(ForbiddenError):
            self.b_svc.list_federation_imports(reg["user"]["id"])


if __name__ == "__main__":
    unittest.main()
