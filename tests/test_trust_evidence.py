"""Evidence records, chain verification and provenance guard-rails."""

import unittest

from chaosmind.trust.evidence import EvidenceError, EvidenceLog
from tests.trust_fixtures import make_manifest


def _log():
    manifest = make_manifest()
    log = EvidenceLog()
    log.append("guest.identity", "guest", True, "PASS", {"uid": 1000},
               {"uid": 1000}, "guest:fixture", "2026-12-14T00:00:00Z",
               manifest.baseline_id, manifest.computed_sha256, "approval-1")
    log.append("guest.groups", "guest", True, "PASS", [1000], [1000],
               "guest:fixture", "2026-12-14T00:00:00Z",
               manifest.baseline_id, manifest.computed_sha256, "approval-1")
    return log


class TestEvidenceLog(unittest.TestCase):
    def test_fresh_chain_verifies(self):
        self.assertEqual(_log().verify(), [])

    def test_record_ids_are_sequential(self):
        log = _log()
        self.assertEqual([r.record_id for r in log.records], [1, 2])

    def test_tampered_observed_value_is_detected(self):
        log = _log()
        record = log.records[0]
        tampered = record.__class__(
            **{**record.to_mapping(), "observed": {"uid": 0}})
        log._records[0] = tampered
        problems = log.verify()
        self.assertTrue(any("hash mismatch" in p for p in problems))

    def test_reordered_records_are_detected(self):
        log = _log()
        log._records.reverse()
        problems = log.verify()
        self.assertTrue(any("order" in p or "chain" in p for p in problems))

    def test_duplicate_check_is_detected(self):
        log = _log()
        manifest = make_manifest()
        log.append("guest.identity", "guest", True, "PASS", {"uid": 1000},
                   {"uid": 1000}, "guest:fixture", "2026-12-14T00:00:00Z",
                   manifest.baseline_id, manifest.computed_sha256, "approval-1")
        self.assertTrue(any("duplicate evidence" in p for p in log.verify()))

    def test_truncated_jsonl_is_rejected(self):
        text = _log().to_jsonl()
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl(text[:-10])

    def test_jsonl_round_trip_is_stable(self):
        log = _log()
        text = log.to_jsonl()
        restored = EvidenceLog.from_jsonl(text)
        self.assertEqual(restored.to_jsonl(), text)

    def test_guest_source_cannot_be_host_category(self):
        log = EvidenceLog()
        with self.assertRaises(EvidenceError):
            log.append("host.vhdx_acl", "host", True, "PASS", [],
                       "restricted", "guest:forged", "2026-12-14T00:00:00Z",
                       "b", "a" * 64)

    def test_missing_category_cannot_claim_pass(self):
        log = _log()
        record = log.records[0]
        forged = record.__class__(
            **{**record.to_mapping(), "category": "missing",
               "source": "missing:collector"})
        log._records[0] = forged
        self.assertTrue(any("hash mismatch" in p or "missing" in p
                            for p in log.verify()))

    def test_empty_log_is_not_parseable(self):
        with self.assertRaises(EvidenceError):
            EvidenceLog.from_jsonl("")


if __name__ == "__main__":
    unittest.main()
