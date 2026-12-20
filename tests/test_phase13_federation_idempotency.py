"""Tests for Phase 13 federation import idempotency and payload retention."""

from __future__ import annotations

import unittest

from chaosmind.collab.errors import ValidationError

from tests.test_phase12_workflow_federation import (
    make_installation,
    setup_peers,
)
from tests.test_phase12_workflow_publish import build_workflow


class Phase13FederationIdempotencyTests(unittest.TestCase):
    def setUp(self):
        self.a_svc, self.a_actor, self.a_tmp = make_installation()
        self.b_svc, self.b_actor, self.b_tmp = make_installation()
        self.a_id = self.a_svc.get_federation_identity(
            self.a_actor)["installation_id"]
        self.b_id = self.b_svc.get_federation_identity(
            self.b_actor)["installation_id"]
        setup_peers(self.a_svc, self.a_actor, self.a_id,
                    self.b_svc, self.b_actor, self.b_id)
        project = self.a_svc.create_project(
            self.a_actor, "WF Proj A", "d", visibility="private")
        result = build_workflow()
        self.workflow = self.a_svc.save_problem_workflow(
            self.a_actor, project["id"], result, domain="test")
        asset = self.a_svc.publish_problem_workflow(
            self.a_actor, self.workflow["id"])
        self.asset_id = asset["id"]
        self.proj_b = self.b_svc.create_project(
            self.b_actor, "Target B", "d", visibility="public")

    def tearDown(self):
        self.a_svc.close()
        self.b_svc.close()
        self.a_tmp.cleanup()
        self.b_tmp.cleanup()

    def _export(self):
        return self.a_svc.export_federation_knowledge(
            self.a_actor, self.asset_id, self.b_id)

    def _b_knowledge_total(self):
        listed = self.b_svc.list_knowledge(
            self.b_actor, source_project=self.proj_b["id"])
        return listed["total"]

    def test_duplicate_import_creates_no_second_record(self):
        pkg = self._export()
        self.b_svc.submit_federation_import(self.b_actor, pkg)
        imports = self.b_svc.list_federation_imports(
            self.b_actor)["imports"]
        self.assertEqual(len(imports), 1)
        first_id = imports[0]["id"]
        result = self.b_svc.approve_federation_import(
            self.b_actor, first_id,
            target_project_reference=self.proj_b["id"])
        self.assertEqual(result["status"], "approved")
        self.assertEqual(self._b_knowledge_total(), 1)
        second = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(second["id"], first_id)
        self.assertEqual(second["package_id"], pkg["package_id"])
        self.assertEqual(second["status"], "approved")
        self.assertEqual(
            second["local_knowledge_id"], result["local_knowledge_id"])
        imports = self.b_svc.list_federation_imports(
            self.b_actor)["imports"]
        self.assertEqual(len(imports), 1)
        self.assertEqual(self._b_knowledge_total(), 1)

    def test_approved_import_keeps_payload(self):
        pkg = self._export()
        self.b_svc.submit_federation_import(self.b_actor, pkg)
        imports = self.b_svc.list_federation_imports(
            self.b_actor)["imports"]
        self.assertEqual(len(imports), 1)
        iid = imports[0]["id"]
        result = self.b_svc.approve_federation_import(
            self.b_actor, iid, target_project_reference=self.proj_b["id"])
        got = self.b_svc.get_knowledge(
            self.b_actor, result["local_knowledge_id"])
        self.assertEqual(got["asset_type"], "problem_spec")
        metadata = got["metadata"]
        self.assertTrue(metadata)
        self.assertEqual(
            metadata["problem_workflow_id"], self.workflow["id"])
        self.assertEqual(metadata["domain"], "test")
        self.assertEqual(metadata["source_knowledge_id"], self.asset_id)
        self.assertEqual(
            metadata["imported_from_installation"], self.a_id)
        self.assertEqual(metadata["import_record_id"], iid)

    def test_import_without_approval_is_refused(self):
        pkg = self._export()
        pkg["knowledge"]["title"] = "Tampered Title"
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        self.assertEqual(report["status"], "rejected")
        imports = self.b_svc.list_federation_imports(
            self.b_actor)["imports"]
        self.assertEqual(len(imports), 1)
        self.assertEqual(imports[0]["status"], "rejected")
        self.assertEqual(self._b_knowledge_total(), 0)
        with self.assertRaises(ValidationError):
            self.b_svc.approve_federation_import(
                self.b_actor, imports[0]["id"],
                target_project_reference=self.proj_b["id"])
        self.assertEqual(self._b_knowledge_total(), 0)


if __name__ == "__main__":
    unittest.main()
