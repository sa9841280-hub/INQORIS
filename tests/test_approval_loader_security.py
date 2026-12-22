"""Security tests for the bounded approval loader."""

import json
import os
import tempfile
import unittest

from chaosmind.analysis.safety import MAX_FILE_BYTES, MAX_JSON_DEPTH
from chaosmind.trust.approval import ApprovalError, load_signed_approval
from tests.trust_fixtures import make_manifest, make_approval


def _write(path, data):
    if isinstance(data, bytes):
        with open(path, "wb") as handle:
            handle.write(data)
    else:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(data)


class TestApprovalLoaderSecurity(unittest.TestCase):
    def test_valid_approval_loads(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = make_manifest()
            approval = make_approval(manifest)
            path = os.path.join(td, "approval.json")
            _write(path, json.dumps(approval.to_mapping()))
            loaded = load_signed_approval(path)
            self.assertEqual(loaded, approval)

    def test_oversized_approval_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "approval.json")
            _write(path, "x" * (MAX_FILE_BYTES + 1))
            with self.assertRaises(ApprovalError):
                load_signed_approval(path)

    def test_invalid_utf8_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "approval.json")
            _write(path, b"\xff\xfe")
            with self.assertRaises(ApprovalError):
                load_signed_approval(path)

    def test_raw_null_byte_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "approval.json")
            _write(path, "{}\x00")
            with self.assertRaises(ApprovalError):
                load_signed_approval(path)

    def test_malformed_json_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "approval.json")
            _write(path, "{not json")
            with self.assertRaises(ApprovalError):
                load_signed_approval(path)

    def test_duplicate_keys_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "approval.json")
            _write(path, '{"approval_id":"a","approval_id":"b"}')
            with self.assertRaises(ApprovalError):
                load_signed_approval(path)

    def test_excessive_nesting_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "approval.json")
            _write(path, "{" + "[" * (MAX_JSON_DEPTH + 2) + "1" +
                   "]" * (MAX_JSON_DEPTH + 2) + "}")
            with self.assertRaises(ApprovalError):
                load_signed_approval(path)

    def test_missing_fields_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "approval.json")
            _write(path, json.dumps({}))
            with self.assertRaises(ApprovalError):
                load_signed_approval(path)

    def test_unexpected_field_type_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = make_manifest()
            approval = make_approval(manifest)
            data = approval.to_mapping()
            data["baseline_version"] = "1"
            path = os.path.join(td, "approval.json")
            _write(path, json.dumps(data))
            with self.assertRaises(ApprovalError):
                load_signed_approval(path)

    def test_malformed_signature_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = make_manifest()
            approval = make_approval(manifest)
            data = approval.to_mapping()
            data["signature"] = "0" * 127
            path = os.path.join(td, "approval.json")
            _write(path, json.dumps(data))
            with self.assertRaises(ApprovalError):
                load_signed_approval(path)


if __name__ == "__main__":
    unittest.main()
