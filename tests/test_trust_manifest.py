"""Manifest validation, canonical hashing and approval binding."""

import json
import tempfile
import unittest

from chaosmind.trust.manifest import (
    ManifestError,
    approval_state,
    canonical_json,
    load_manifest,
    parse_manifest,
)
from tests.trust_fixtures import make_approval, make_manifest, manifest_dict


class TestManifestValidation(unittest.TestCase):
    def test_valid_manifest_parses_and_hash_matches(self):
        manifest = make_manifest()
        self.assertTrue(manifest.hash_matches())
        self.assertEqual(manifest.baseline_id, "wsl-exec-test-1")

    def test_unknown_key_is_rejected(self):
        body = manifest_dict()
        body["unexpected"] = True
        body["manifest_sha256"] = "a" * 64
        with self.assertRaises(ManifestError):
            parse_manifest(body)

    def test_missing_field_is_rejected(self):
        body = manifest_dict()
        body["manifest_sha256"] = "a" * 64
        del body["identity"]
        with self.assertRaises(ManifestError):
            parse_manifest(body)

    def test_wrong_type_is_rejected(self):
        body = manifest_dict()
        body["identity"]["uid"] = True
        body["manifest_sha256"] = "a" * 64
        with self.assertRaises(ManifestError):
            parse_manifest(body)

    def test_root_group_is_rejected(self):
        body = manifest_dict()
        body["identity"]["groups"] = [0, 1000]
        body["manifest_sha256"] = "a" * 64
        with self.assertRaises(ManifestError):
            parse_manifest(body)

    def test_duplicate_check_id_is_rejected(self):
        body = manifest_dict()
        body["checks"].append(dict(body["checks"][0]))
        body["manifest_sha256"] = "a" * 64
        with self.assertRaises(ManifestError):
            parse_manifest(body)

    def test_host_only_manifest_is_rejected(self):
        body = manifest_dict()
        body["checks"] = [c for c in body["checks"] if c["category"] == "guest"]
        body["manifest_sha256"] = "a" * 64
        with self.assertRaises(ManifestError):
            parse_manifest(body)

    def test_duplicate_json_keys_are_rejected(self):
        text = '{"schema_version": 1, "schema_version": 1}'
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            f.write(text)
            path = f.name
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_canonical_form_is_order_independent(self):
        first = {"b": 2, "a": 1}
        second = {"a": 1, "b": 2}
        self.assertEqual(canonical_json(first), canonical_json(second))
        self.assertEqual(canonical_json(first), '{"a":1,"b":2}')

    def test_tree_hash_changes_when_any_field_changes(self):
        manifest = make_manifest()
        body = manifest.data
        body["platform"]["wsl_version"] = "9.9.9.9"
        changed = parse_manifest(body)
        self.assertFalse(changed.hash_matches())

    def test_interop_enabled_manifest_is_rejected(self):
        body = manifest_dict()
        body["wsl_config"]["interop_enabled"] = True
        body["manifest_sha256"] = "a" * 64
        with self.assertRaises(ManifestError):
            parse_manifest(body)

    def test_example_baseline_is_not_approved(self):
        manifest = load_manifest("security/baseline/v1/manifest.example.json")
        self.assertIsNone(manifest.data["approval"])
        self.assertTrue(manifest.hash_matches())


class TestApprovalBinding(unittest.TestCase):
    def test_matching_approval_is_valid(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        self.assertEqual(approval_state(approval, manifest), "valid")

    def test_manifest_change_invalidates_approval(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        body = manifest.data
        body["network"]["max_default_routes"] = 1
        body["manifest_sha256"] = "b" * 64
        changed = parse_manifest(body)
        self.assertIn(approval_state(approval, changed),
                      ("mismatch", "expired"))

    def test_approval_for_other_hash_is_mismatch(self):
        manifest = make_manifest()
        approval = make_approval(manifest, manifest_sha256="c" * 64)
        self.assertEqual(approval_state(approval, manifest), "mismatch")

    def test_expired_approval_is_expired(self):
        manifest = make_manifest()
        approval = make_approval(manifest, expires_at="2000-01-01T00:00:00Z")
        self.assertEqual(approval_state(approval, manifest), "expired")

    def test_missing_approval_is_missing(self):
        manifest = make_manifest()
        self.assertEqual(approval_state(None, manifest), "missing")


if __name__ == "__main__":
    unittest.main()
