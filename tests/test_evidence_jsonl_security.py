"""Security tests for EvidenceLog JSONL restoration."""

import json
import os
import tempfile
import unittest

from chaosmind.trust.decision import decide, TrustState
from chaosmind.trust.evidence import EvidenceError, EvidenceLog, MAX_EVIDENCE_JSONL_BYTES
from chaosmind.trust.manifest import Manifest
from tests.test_trust_decision import build_log
from datetime import datetime, timezone
from tests.trust_fixtures import make_manifest, make_approval, TEST_STORE


def _write(path, data):
    if isinstance(data, bytes):
        with open(path, "wb") as handle:
            handle.write(data)
    else:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(data)


class TestEvidenceJsonlSecurity(unittest.TestCase):
    def setUp(self):
        self.manifest = make_manifest()
        self.approval = make_approval(self.manifest)

    def test_valid_historical_log_remains_untrusted(self):
        log = build_log(self.manifest, self.approval)
        restored = EvidenceLog.from_jsonl(log.to_jsonl())
        self.assertFalse(restored.labels_trusted)
        decision = decide(restored, self.manifest, self.approval,
                          datetime.now(timezone.utc),
                          trust_store=TEST_STORE)
        self.assertIs(decision.state, TrustState.REJECTED)

    def test_oversized_log_is_rejected(self):
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl("x" * (MAX_EVIDENCE_JSONL_BYTES + 1))

    def test_invalid_utf8_is_rejected(self):
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl("\xff")

    def test_raw_null_byte_is_rejected(self):
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl("{}\x00")

    def test_oversized_record_is_rejected(self):
        log = build_log(self.manifest, self.approval)
        line = log.to_jsonl().splitlines()[0]
        huge = line.replace('"host.wsl_version"', '"' + "x" * 70000 + '"', 1)
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl(huge + "\n")

    def test_excessive_nesting_is_rejected(self):
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl('{"a":' + '[' * 40 + '1' + ']' * 40 + '}\n')

    def test_duplicate_keys_are_rejected(self):
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl('{"a":1,"a":2}\n')

    def test_malformed_record_is_rejected(self):
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl("{not json}\n")

    def test_invalid_chain_is_rejected(self):
        log = build_log(self.manifest, self.approval)
        lines = log.to_jsonl().splitlines()
        # Corrupt a hash without changing the chain expectation.
        tampered = lines[0].replace(lines[0][-5:], "00000")
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl(tampered + "\n")

    def test_forged_authentication_label_remains_untrusted(self):
        log = build_log(self.manifest, self.approval)
        text = log.to_jsonl().replace("false", "true")
        restored = EvidenceLog.from_jsonl(text) if False else None
        # The forged text may fail chain validation; either way it must not
        # become a trusted authenticated log.
        try:
            restored = EvidenceLog.from_jsonl(text)
        except EvidenceError:
            restored = None
        if restored is not None:
            self.assertFalse(restored.labels_trusted)


if __name__ == "__main__":
    unittest.main()
