"""Phase 10.6C tests: controlled knowledge export and import."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.service import PlatformService
from chaosmind.collab.federation_transfer import FederationTransferManager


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
    # approve
    a_peer = [p for p in a_svc.list_federation_peers(a_actor)["peers"] if p["installation_id"] == b_id][0]
    b_peer = [p for p in b_svc.list_federation_peers(b_actor)["peers"] if p["installation_id"] == a_id][0]
    a_svc.approve_federation_peer(a_actor, a_peer["id"], verified_fingerprint=b_svc.get_federation_identity(b_actor)["key_fingerprint"])
    b_svc.approve_federation_peer(b_actor, b_peer["id"], verified_fingerprint=a_svc.get_federation_identity(a_actor)["key_fingerprint"])


class Phase106CExportImport(unittest.TestCase):
    def setUp(self):
        self.a_svc, self.a_actor, self.a_tmp = make_installation()
        self.b_svc, self.b_actor, self.b_tmp = make_installation()
        self.a_id = self.a_svc.get_federation_identity(self.a_actor)["installation_id"]
        self.b_id = self.b_svc.get_federation_identity(self.b_actor)["installation_id"]
        setup_peers(self.a_svc, self.a_actor, self.a_id, self.b_svc, self.b_actor, self.b_id)
        # project + knowledge on A
        project = self.a_svc.create_project(self.a_actor, "P1", visibility="public")
        self.project_id = project["id"]
        knowledge = self.a_svc.publish_knowledge(self.a_actor, self.project_id, "domain_knowledge", "Shared", content_text="content", visibility="public")
        self.knowledge_id = knowledge["id"]
        self.mgr_a = FederationTransferManager(self.a_svc)
        self.mgr_b = FederationTransferManager(self.b_svc)

    def tearDown(self):
        self.a_svc.close()
        self.b_svc.close()
        self.a_tmp.cleanup()
        self.b_tmp.cleanup()

    def _sign_modified(self, package, svc):
        from chaosmind.trust.ed25519 import sign
        from chaosmind.collab.federation_transfer import _canonical_json
        seed = self.mgr_a._read_seed() if svc is self.a_svc else self.mgr_b._read_seed()
        # use correct seed
        if svc is self.a_svc:
            seed = self.mgr_a._read_seed()
        else:
            seed = self.mgr_b._read_seed()
        hash_fields = {"signature", "package_hash", "integrity"}
        pkg = {k: v for k, v in package.items() if k not in hash_fields}
        canonical = _canonical_json(pkg)
        pkg["package_hash"] = __import__("hashlib").sha256(canonical).hexdigest()
        pkg["integrity"] = {"content_hash": package.get("content_hash"), "package_hash": pkg["package_hash"], "algorithm": "sha256"}
        sig = sign(seed, canonical).hex()
        pkg["signature"] = sig
        return pkg

    def test_valid_export(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        self.assertEqual(package["format"], "chaosmind-knowledge-transfer/1")
        self.assertEqual(package["source"]["validation_status"], "human_authored")
        self.assertIn("signature", package)

    def test_valid_import_quarantine(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.mgr_b.import_package(self.b_actor, package)
        self.assertIn(report["status"], ("accepted_quarantine", "valid_with_warnings"))
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["source_validation_status"], "human_authored")

    def test_tampered_package_rejected(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        package["knowledge"]["title"] = "Tampered"
        report = self.mgr_b.import_package(self.b_actor, package)
        self.assertEqual(report["status"], "rejected")
        self.assertTrue(any("hash" in e for e in report["errors"]))

    def test_invalid_signature_rejected(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        package["signature"] = "0" * 128
        report = self.mgr_b.import_package(self.b_actor, package)
        self.assertEqual(report["status"], "rejected")
        self.assertTrue(any("signature" in e for e in report["errors"]))

    def test_unapproved_peer_rejected(self):
        # revoke approval on B
        peer = [p for p in self.b_svc.list_federation_peers(self.b_actor)["peers"] if p["installation_id"] == self.a_id][0]
        self.b_svc.revoke_federation_peer(self.b_actor, peer["id"], reason="test")
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.mgr_b.import_package(self.b_actor, package)
        self.assertEqual(report["status"], "rejected")
        self.assertTrue(any("approved" in e or "revoked" in e for e in report["errors"]))

    def test_revoked_peer_rejected(self):
        self.test_unapproved_peer_rejected()

    def test_duplicate_package_detection(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        self.mgr_b.import_package(self.b_actor, package)
        report = self.mgr_b.import_package(self.b_actor, package)
        self.assertTrue(report["duplicate_package"])

    def test_duplicate_source_detection(self):
        package1 = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        self.mgr_b.import_package(self.b_actor, package1)
        package2 = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.mgr_b.import_package(self.b_actor, package2)
        self.assertTrue(report["duplicate_source"])

    def test_version_conflict_detection(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        self.mgr_b.import_package(self.b_actor, package)
        # modify source version and re-sign
        modified = json.loads(json.dumps(package))
        modified["package_id"] = "b" * 32
        modified["source"]["source_version"] = 999
        modified = self._sign_modified(modified, self.a_svc)
        report = self.mgr_b.import_package(self.b_actor, modified)
        self.assertTrue(report["version_conflict"])

    def test_provenance_preserved(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        provenance = self.a_svc.get_knowledge_provenance(self.a_actor, self.knowledge_id)
        self.assertEqual(package["provenance"], provenance)

    def test_source_authority_preserved(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        report = self.mgr_b.import_package(self.b_actor, package)
        self.assertEqual(report["source_validation_status"], "human_authored")
        # no local trusted knowledge created; quarantine only
        self.assertTrue(os.path.isfile(os.path.join(self.mgr_b.quarantine_root, report["package_id"] + ".json")))

    def test_unsafe_package_id_rejected(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        package["package_id"] = "../evil"
        report = self.mgr_b.import_package(self.b_actor, package)
        self.assertEqual(report["status"], "rejected")

    def test_oversized_package_rejected(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        package["junk"] = "x" * 1_100_000
        modified = self._sign_modified(package, self.a_svc)
        report = self.mgr_b.import_package(self.b_actor, modified)
        self.assertEqual(report["status"], "rejected")
        self.assertTrue(any("size" in e for e in report["errors"]))

    def test_malformed_package_rejected(self):
        report = self.mgr_b.import_package(self.b_actor, {"format": "wrong"})
        self.assertEqual(report["status"], "rejected")

    def test_repeated_import_idempotency(self):
        package = self.mgr_a.export_knowledge(self.a_actor, self.knowledge_id, self.b_id)
        r1 = self.mgr_b.import_package(self.b_actor, package)
        r2 = self.mgr_b.import_package(self.b_actor, package)
        self.assertEqual(r1["package_id"], r2["package_id"])
        self.assertTrue(r2["duplicate_package"])


if __name__ == "__main__":
    unittest.main()
