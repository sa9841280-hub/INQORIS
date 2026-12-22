"""Four-state decision rules, fail-closed invariants and run binding."""

import unittest

from chaosmind.trust.approval import ApprovalError
from chaosmind.trust.decision import TrustState, decide
from chaosmind.trust.evidence import EvidenceLog, _VERIFIER_CAPABILITY
from chaosmind.trust.manifest import Approval, parse_manifest
from tests.trust_fixtures import (
    RUN_NONCE,
    TEST_STORE,
    make_approval,
    make_manifest,
    test_trust_store,
)

TS = "2026-12-14T00:00:00Z"
SOURCES = {"host": "host:fixture", "guest": "guest:fixture",
           "cross": "derived:fixture"}
RECORD_CATEGORY = {"host": "host", "guest": "guest", "cross": "derived"}


def build_log(manifest, approval, results=None, mutate=None,
              baseline_id=None, nonce=None):
    """Append coherent records through the public API, so hashes are valid."""
    results = results or {}
    mutate = mutate or {}
    log = EvidenceLog()
    for check in manifest.checks:
        check_id = check["id"]
        category = RECORD_CATEGORY[check["category"]]
        record = {
            "result": results.get(check_id, "PASS"),
            "category": category,
            "mandatory": check["mandatory"],
            "producer": category,
        }
        record.update(mutate.get(check_id, {}))
        log._append_verified(
            _VERIFIER_CAPABILITY,
            check_id, record["category"], record["mandatory"],
            record["result"], check_id, check_id,
            record["category"] + ":fixture", TS,
            baseline_id or manifest.baseline_id,
            manifest.computed_sha256,
            approval.approval_id if approval else None,
            run_nonce=nonce if nonce is not None else
            getattr(approval, "run_nonce", None),
            producer=record["producer"],
            channel_authenticated=record["category"] in ("host", "guest"))
    return log


class TestDecision(unittest.TestCase):
    def _happy(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        return manifest, approval, build_log(manifest, approval)

    def _decide(self, log, manifest, approval):
        return decide(log, manifest, approval, trust_store=TEST_STORE)

    def test_all_pass_is_trusted_synthetic_only(self):
        manifest, approval, log = self._happy()
        decision = self._decide(log, manifest, approval)
        self.assertIs(decision.state, TrustState.TRUSTED)
        self.assertTrue(decision.synthetic)
        self.assertFalse(decision.authorizes_workload())
        self.assertEqual(decision.reasons, ())
        self.assertEqual(decision.run_nonce, RUN_NONCE)
        self.assertEqual(decision.evidence_sha256, log.digest())

    def test_decision_object_is_not_truthy(self):
        manifest, approval, log = self._happy()
        decision = self._decide(log, manifest, approval)
        with self.assertRaises(TypeError):
            bool(decision)

    def test_unsigned_approval_is_rejected(self):
        manifest, approval, log = self._happy()
        unsigned = Approval(
            approval_id="approval-test-1",
            baseline_id=manifest.baseline_id,
            manifest_sha256=manifest.computed_sha256,
            approved_by="human:test",
            approved_at="2026-12-14T00:00:00Z",
            expires_at="2099-01-01T00:00:00Z",
        )
        self.assertIs(self._decide(log, manifest, unsigned).state,
                      TrustState.REJECTED)

    def test_missing_trust_store_is_rejected(self):
        manifest, approval, log = self._happy()
        self.assertIs(
            decide(log, manifest, approval, trust_store=None).state,
            TrustState.REJECTED)

    def test_mandatory_fail_is_rejected(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval, {"guest.sudo": "FAIL"})
        self.assertIs(self._decide(log, manifest, approval).state,
                      TrustState.REJECTED)

    def test_mandatory_unknown_is_unknown(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval, {"guest.devices": "UNKNOWN"})
        self.assertIs(self._decide(log, manifest, approval).state,
                      TrustState.UNKNOWN)

    def test_advisory_failure_is_degraded_only(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval, {"guest.resolver": "FAIL"})
        self.assertIs(self._decide(log, manifest, approval).state,
                      TrustState.DEGRADED)

    def test_missing_mandatory_evidence_is_unknown(self):
        manifest, approval, _ = self._happy()
        log = EvidenceLog()
        for check in manifest.checks:
            if check["id"] == "guest.groups":
                continue
            category = RECORD_CATEGORY[check["category"]]
            log._append_verified(
                _VERIFIER_CAPABILITY,
                check["id"], category, check["mandatory"], "PASS",
                check["id"], check["id"], SOURCES[check["category"]],
                TS, manifest.baseline_id, manifest.computed_sha256,
                approval.approval_id, run_nonce=approval.run_nonce,
                producer=category,
                channel_authenticated=category in ("host", "guest"))
        self.assertIs(self._decide(log, manifest, approval).state,
                      TrustState.UNKNOWN)

    def test_guest_evidence_cannot_satisfy_host_check(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval, mutate={
            "host.vhdx_acl": {"category": "guest"}})
        decision = self._decide(log, manifest, approval)
        self.assertIs(decision.state, TrustState.REJECTED)
        self.assertTrue(any("claims category" in reason
                            for reason in decision.reasons))

    def test_evidence_bound_to_other_baseline_is_rejected(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval, baseline_id="other-baseline")
        self.assertIs(self._decide(log, manifest, approval).state,
                      TrustState.REJECTED)

    def test_evidence_from_another_run_is_rejected(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval, nonce="cd" * 16)
        decision = self._decide(log, manifest, approval)
        self.assertIs(decision.state, TrustState.REJECTED)
        self.assertTrue(any("another run" in reason
                            for reason in decision.reasons))

    def test_approval_mismatch_is_rejected(self):
        manifest, _, _ = self._happy()
        other = make_manifest(baseline_id="wsl-exec-test-2")
        approval = make_approval(other)
        log = build_log(manifest, approval)
        self.assertIs(self._decide(log, manifest, approval).state,
                      TrustState.REJECTED)

    def test_expired_approval_is_rejected(self):
        manifest = make_manifest()
        approval = make_approval(manifest,
                                 expires_at="2020-01-01T00:00:00Z")
        log = build_log(manifest, approval)
        self.assertIs(self._decide(log, manifest, approval).state,
                      TrustState.REJECTED)

    def test_missing_approval_is_rejected(self):
        manifest, _, _ = self._happy()
        log = build_log(manifest, None, nonce=None)
        self.assertIs(self._decide(log, manifest, None).state,
                      TrustState.REJECTED)

    def test_modified_manifest_is_rejected(self):
        manifest, approval, log = self._happy()
        body = manifest.data
        body["network"]["max_default_routes"] = 5
        body["manifest_sha256"] = "d" * 64
        tampered = parse_manifest(body)
        self.assertIs(self._decide(log, tampered, approval).state,
                      TrustState.REJECTED)

    def test_rejection_dominates_unknown(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval,
                        {"guest.sudo": "FAIL", "guest.devices": "UNKNOWN"})
        self.assertIs(self._decide(log, manifest, approval).state,
                      TrustState.REJECTED)

    def test_forged_mandatory_flag_is_rejected(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval, mutate={
            "guest.sudo": {"mandatory": False}})
        decision = self._decide(log, manifest, approval)
        self.assertIs(decision.state, TrustState.REJECTED)
        self.assertTrue(any("mandatory flag" in reason
                            for reason in decision.reasons))

    def test_missing_record_claiming_pass_is_rejected(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval, mutate={
            "guest.sudo": {"category": "missing", "result": "PASS"}})
        decision = self._decide(log, manifest, approval)
        self.assertIs(decision.state, TrustState.REJECTED)
        self.assertTrue(any("cannot be PASS" in reason
                            for reason in decision.reasons))

    def test_nat_baseline_cannot_be_trusted(self):
        manifest = make_manifest(network={"mode": "nat",
                                          "max_default_routes": 1,
                                          "resolver_present": False})
        approval = make_approval(manifest)
        log = build_log(manifest, approval)
        decision = self._decide(log, manifest, approval)
        self.assertIs(decision.state, TrustState.DEGRADED)
        self.assertFalse(decision.authorizes_workload())

    def test_undeclared_evidence_degrades(self):
        manifest, approval, _ = self._happy()
        log = build_log(manifest, approval)
        log._append_verified(
            _VERIFIER_CAPABILITY,
            "guest.extra", "guest", False, "PASS", 1, 1,
            "guest:fixture", TS, manifest.baseline_id,
            manifest.computed_sha256, approval.approval_id,
            run_nonce=approval.run_nonce, producer="guest",
            channel_authenticated=True)
        self.assertIs(self._decide(log, manifest, approval).state,
                      TrustState.DEGRADED)

    def test_rollback_below_pinned_floor_is_rejected(self):
        manifest = make_manifest(baseline_version=1)
        approval = make_approval(manifest)
        log = build_log(manifest, approval)
        store = test_trust_store({manifest.baseline_id: 4})
        decision = decide(log, manifest, approval, trust_store=store)
        self.assertIs(decision.state, TrustState.REJECTED)
        self.assertTrue(any("rollback" in reason for reason in decision.reasons))


if __name__ == "__main__":
    unittest.main()
