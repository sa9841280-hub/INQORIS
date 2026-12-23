"""Phase 16 extension contract tests.

The tests prove four things: a malformed manifest is rejected, a capability
buys only its declared permissions, one tenant cannot see another tenant's
extensions, and no extension code is imported by registering or activating an
extension.
"""

from __future__ import annotations

import copy
import json
import sys
import unittest

from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from chaosmind.collab.extensions import (
    CAPABILITY_PERMISSIONS,
    validate_manifest,
)
from tests.phase16_support import (
    EXTERNAL_MANIFEST,
    IN_PROCESS_MANIFEST,
    Phase16HTTPTest,
    Phase16ServiceTest,
)


class ManifestValidationTests(unittest.TestCase):
    def _rejects(self, manifest, fragment):
        with self.assertRaises(ValidationError) as caught:
            validate_manifest(manifest)
        self.assertIn(fragment, str(caught.exception))

    def test_the_good_manifests_are_accepted(self):
        external = validate_manifest(EXTERNAL_MANIFEST)
        self.assertEqual("acme.latency-check", external["name"])
        self.assertEqual(["external_service"], external["capabilities"])
        in_process = validate_manifest(IN_PROCESS_MANIFEST)
        self.assertEqual("in_process", in_process["kind"])
        self.assertEqual("acme_ext_never_imported",
                         in_process["integration"]["module"])

    def test_unknown_top_level_key_is_rejected(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["grants"] = ["admin"]
        self._rejects(manifest, "unknown keys")

    def test_wrong_manifest_version_is_rejected(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["manifest_version"] = "2"
        self._rejects(manifest, "manifest_version")

    def test_bad_name_version_and_kind_are_rejected(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "Acme Latency"
        self._rejects(manifest, "name must be")
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["version"] = "1.0"
        self._rejects(manifest, "MAJOR.MINOR.PATCH")
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["kind"] = "remote_code"
        self._rejects(manifest, "kind must be one of")

    def test_undeclared_capability_is_rejected(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["capabilities"] = ["external_service", "root_access"]
        self._rejects(manifest, "undeclared capability")

    def test_permission_outside_the_capability_budget_is_rejected(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["permissions"] = ["create_findings"]
        self._rejects(manifest, "do not grant")
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["permissions"] = ["run_experiments"]
        self._rejects(manifest, "do not grant")

    def test_capability_budget_is_exact(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["capabilities"] = ["agent_adapter"]
        manifest["permissions"] = list(CAPABILITY_PERMISSIONS["agent_adapter"])
        normalised = validate_manifest(manifest)
        self.assertEqual(sorted(CAPABILITY_PERMISSIONS["agent_adapter"]),
                         normalised["permissions"])

    def test_config_must_match_the_declared_schema(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["config"] = {"endpoint": "https://example.test", "extra": 1}
        self._rejects(manifest, "undeclared keys")
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["config"] = {}
        self._rejects(manifest, "missing required key")
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["config"] = {"endpoint": 12}
        self._rejects(manifest, "must be of type string")

    def test_config_schema_itself_is_validated(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["config_schema"]["endpoint"]["type"] = "password"
        self._rejects(manifest, "supported type")
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["config_schema"]["endpoint"]["pattern"] = "^x$"
        self._rejects(manifest, "unknown keys")

    def test_in_process_needs_a_module_and_factory(self):
        manifest = copy.deepcopy(IN_PROCESS_MANIFEST)
        manifest["integration"] = {"module": "acme.ok"}
        self._rejects(manifest, "factory")
        manifest = copy.deepcopy(IN_PROCESS_MANIFEST)
        manifest["integration"] = {"module": "../../etc/passwd", "factory": "build"}
        self._rejects(manifest, "valid module name")

    def test_external_needs_https_or_loopback(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["integration"] = {"base_url": "http://example.test"}
        self._rejects(manifest, "must use https")
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["integration"] = {"base_url": "http://127.0.0.1:9000"}
        self.assertEqual("http://127.0.0.1:9000",
                         validate_manifest(manifest)["integration"]["base_url"])

    def test_oversized_manifest_is_rejected(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["description"] = "x" * 500
        manifest["metadata"] = {"blob": "y" * 20000}
        self._rejects(manifest, "too large")


class RegistryTests(Phase16ServiceTest):
    def test_owner_registers_and_reads_an_extension(self):
        result = self.svc.register_extension(
            self.owner_id, self.org_id, EXTERNAL_MANIFEST)
        extension = result["extension"]
        self.assertEqual("registered", extension["status"])
        self.assertFalse(result["executed"])
        self.assertEqual("not_performed", extension["execution"]["code_execution"])
        fetched = self.svc.get_extension(self.owner_id, extension["id"])
        self.assertEqual(extension["manifest_digest"],
                         fetched["extension"]["manifest_digest"])

    def test_duplicate_registration_is_a_conflict(self):
        self.svc.register_extension(self.owner_id, self.org_id, EXTERNAL_MANIFEST)
        with self.assertRaises(ConflictError):
            self.svc.register_extension(self.owner_id, self.org_id,
                                        EXTERNAL_MANIFEST)

    def test_only_org_admins_register_extensions(self):
        self.join_org(self.outsider, "outsider1@example.com", "contributor")
        with self.assertRaises(ForbiddenError):
            self.svc.register_extension(self.outsider_id, self.org_id,
                                        EXTERNAL_MANIFEST)

    def test_another_tenant_cannot_read_or_list_the_extension(self):
        extension = self.svc.register_extension(
            self.owner_id, self.org_id, EXTERNAL_MANIFEST)["extension"]
        with self.assertRaises(NotFoundError):
            self.svc.get_extension(self.outsider_id, extension["id"])
        other_org = self.svc.create_organization(self.outsider_id, "Other Labs")
        listed = self.svc.list_extensions(self.outsider_id, other_org["id"])
        self.assertEqual(0, listed["count"])

    def test_capability_filter_and_status_filter(self):
        self.svc.register_extension(self.owner_id, self.org_id, EXTERNAL_MANIFEST)
        self.svc.register_extension(self.owner_id, self.org_id,
                                    IN_PROCESS_MANIFEST)
        by_capability = self.svc.list_extensions(
            self.owner_id, self.org_id, capability="domain_module")
        self.assertEqual(1, by_capability["count"])
        by_status = self.svc.list_extensions(
            self.owner_id, self.org_id, status="active")
        self.assertEqual(0, by_status["count"])
        with self.assertRaises(ValidationError):
            self.svc.list_extensions(self.owner_id, self.org_id,
                                     capability="root_access")

    def test_activation_records_state_and_audit(self):
        extension = self.svc.register_extension(
            self.owner_id, self.org_id, EXTERNAL_MANIFEST)["extension"]
        activated = self.svc.activate_extension(self.owner_id, extension["id"])
        self.assertEqual("active", activated["extension"]["status"])
        self.assertTrue(activated["changed"])
        again = self.svc.activate_extension(self.owner_id, extension["id"])
        self.assertFalse(again["changed"])
        with self.svc.db.transaction() as conn:
            rows = conn.execute(
                "SELECT action FROM activity_events WHERE target_id = ? "
                "ORDER BY created_at", (extension["id"],)).fetchall()
        actions = [row["action"] for row in rows]
        self.assertIn("extension.registered", actions)
        self.assertIn("extension.activated", actions)

    def test_registration_imports_no_extension_module(self):
        self.assertNotIn("acme_ext_never_imported", sys.modules)
        extension = self.svc.register_extension(
            self.owner_id, self.org_id, IN_PROCESS_MANIFEST)["extension"]
        self.svc.activate_extension(self.owner_id, extension["id"])
        self.assertNotIn("acme_ext_never_imported", sys.modules)
        self.assertEqual("not_performed",
                         extension["execution"]["code_execution"])

    def test_authorize_requires_declared_capability_permission_and_active(self):
        extension = self.svc.register_extension(
            self.owner_id, self.org_id, EXTERNAL_MANIFEST)["extension"]
        with self.assertRaises(ConflictError):
            self.svc.authorize_extension_operation(
                self.owner_id, extension["id"], "external_service",
                "read_context")
        self.svc.activate_extension(self.owner_id, extension["id"])
        decision = self.svc.authorize_extension_operation(
            self.owner_id, extension["id"], "external_service", "read_context")
        self.assertTrue(decision["allowed"])
        self.assertEqual("not_performed", decision["code_execution"])
        with self.assertRaises(ForbiddenError):
            self.svc.authorize_extension_operation(
                self.owner_id, extension["id"], "agent_adapter", "read_context")
        with self.assertRaises(ForbiddenError):
            self.svc.authorize_extension_operation(
                self.owner_id, extension["id"], "external_service",
                "create_findings")
        with self.assertRaises(NotFoundError):
            self.svc.authorize_extension_operation(
                self.outsider_id, extension["id"], "external_service",
                "read_context")

    def test_extension_cannot_claim_an_unavailable_adapter(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["capabilities"] = ["agent_adapter"]
        manifest["permissions"] = ["read_context"]
        manifest["integration"] = {"base_url": "https://example.test",
                                   "adapter_id": "llm_interface"}
        with self.assertRaises(ValidationError) as caught:
            self.svc.register_extension(self.owner_id, self.org_id, manifest)
        self.assertIn("not available", str(caught.exception))
        manifest["integration"] = {"base_url": "https://example.test",
                                   "adapter_id": "deterministic_specialist"}
        extension = self.svc.register_extension(
            self.owner_id, self.org_id, manifest)["extension"]
        self.assertEqual("deterministic_specialist",
                         extension["integration"]["adapter_id"])

    def test_extension_schema_is_version_one_and_idempotent(self):
        self.svc.register_extension(self.owner_id, self.org_id, EXTERNAL_MANIFEST)
        self.assertEqual(4, self.svc.extension_schema_version())
        self.assertEqual(4, self.svc.extension_schema_version())
        self.assertEqual(24, self.svc.db.schema_version())


class ExtensionApiTests(Phase16HTTPTest):
    def test_extension_round_trip_over_the_versioned_api(self):
        status, headers, payload = self.call(
            "POST", "/api/v1/organizations/%s/extensions" % self.org_slug,
            token=self.owner_token, data=EXTERNAL_MANIFEST)
        self.assertEqual(201, status)
        extension = json.loads(payload)["extension"]
        self.assertEqual("acme.latency-check", extension["name"])
        self.assertEqual("v1", headers["X-Inqoris-API-Version"])
        status, _headers, payload = self.call(
            "GET", "/api/v1/organizations/%s/extensions" % self.org_slug,
            token=self.owner_token)
        self.assertEqual(200, status)
        self.assertGreaterEqual(json.loads(payload)["count"], 1)
        status, _headers, payload = self.call(
            "POST", "/api/v1/extensions/%s/activate" % extension["id"],
            token=self.owner_token, data={})
        self.assertEqual(200, status)
        self.assertEqual("active", json.loads(payload)["extension"]["status"])

    def test_extension_endpoints_require_authentication(self):
        status, _headers, payload = self.call(
            "GET", "/api/v1/organizations/%s/extensions" % self.org_slug)
        self.assertEqual(401, status)
        self.assertEqual("unauthorized", json.loads(payload)["error"]["code"])

    def test_invalid_manifest_returns_a_validation_error(self):
        bad = copy.deepcopy(EXTERNAL_MANIFEST)
        bad["permissions"] = ["create_findings"]
        status, _headers, payload = self.call(
            "POST", "/api/v1/organizations/%s/extensions" % self.org_slug,
            token=self.owner_token, data=bad)
        self.assertEqual(400, status)
        self.assertEqual("validation_error", json.loads(payload)["error"]["code"])


if __name__ == "__main__":
    unittest.main()
