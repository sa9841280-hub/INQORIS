"""Adversarial tests for approvals, provenance, replay and enforcement.

These tests use coherent inputs: signatures are real and evidence chains are
built through the public API, so a rejection must come from the rule under
test, not from a broken hash.
"""

import threading
import unittest
from datetime import datetime, timedelta, timezone

from chaosmind.sandbox.base import (ExecutionRequest, ExecutionResult,
                                    ExecutionStatus, SandboxConfig)
from chaosmind.sandbox.policy import (ExecutionPolicy, FailClosedSandbox,
                                      IsolationReport)
from chaosmind.sandbox.registry import get_sandbox
from chaosmind.trust import ed25519
from chaosmind.trust.approval import (ApprovalError, SignedApproval,
                                      sign_approval, verify_approval)
from chaosmind.trust.authorization import (AuthorizationGate, TrustDenied,
                                            TrustUnavailable,
                                            workload_fingerprint)
from chaosmind.trust.decision import TrustState, decide
from chaosmind.trust.evidence import EvidenceLog
from chaosmind.trust.manifest import canonical_json, parse_manifest
from chaosmind.trust.provenance import ProvenanceError, ProvenanceIssuer
from chaosmind.trust.truststore import TrustStore, TrustStoreError
from tests.trust_fixtures import (APPROVAL_APPROVED_AT, APPROVAL_EXPIRES_AT,
                                  RUN_NONCE, TEST_KEY_ID, TEST_PUBLIC,
                                  TEST_SEED, TEST_STORE, bind,
                                  guest_observations, host_observations,
                                  make_approval, make_manifest,
                                  trust_store_mapping)

NOW = datetime.now(timezone.utc)


def _iso(offset: timedelta) -> str:
    return (NOW + offset).strftime("%Y-%m-%dT%H:%M:%SZ")


def good_approval(manifest, **overrides):
    return make_approval(manifest, **overrides)


def log_for(manifest, approval, results=None):
    from tests.test_trust_decision import build_log
    return build_log(manifest, approval, results)


class TestEd25519(unittest.TestCase):
    def test_rfc8032_vector(self):
        seed = bytes.fromhex(
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        expected_pk = (
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        expected_sig = (
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e0652249015"
            "55fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
        self.assertEqual(ed25519.public_key(seed).hex(), expected_pk)
        self.assertEqual(ed25519.sign(seed, b"").hex(), expected_sig)
        self.assertTrue(ed25519.verify(bytes.fromhex(expected_pk), b"",
                                       bytes.fromhex(expected_sig)))

    def test_signature_rejects_changed_message(self):
        signature = ed25519.sign(TEST_SEED, b"payload")
        self.assertFalse(ed25519.verify(TEST_PUBLIC, b"payload2", signature))

    def test_signature_rejects_wrong_key(self):
        other = ed25519.public_key(bytes([7]) * 32)
        signature = ed25519.sign(TEST_SEED, b"payload")
        self.assertFalse(ed25519.verify(other, b"payload", signature))

    def test_malformed_inputs_never_raise(self):
        self.assertFalse(ed25519.verify(b"", b"m", b""))
        self.assertFalse(ed25519.verify(TEST_PUBLIC, b"m", b"\x00" * 64))
        with self.assertRaises(ed25519.Ed25519Error):
            ed25519.public_key(b"short")


class TestApproval(unittest.TestCase):
    def setUp(self):
        self.manifest = make_manifest()
        self.approval = good_approval(self.manifest)

    def check(self, approval, store=TEST_STORE, now=NOW):
        return verify_approval(approval, self.manifest, store, now)

    def test_valid_approval(self):
        self.assertTrue(self.check(self.approval).ok)

    def test_tampered_identity_breaks_signature(self):
        tampered = SignedApproval(
            **{**self.approval.__dict__, "approved_by": "human:attacker"})
        result = self.check(tampered)
        self.assertFalse(result.ok)
        self.assertTrue(any("signature" in reason for reason in result.reasons))

    def test_tampered_manifest_hash_breaks_binding(self):
        tampered = SignedApproval(
            **{**self.approval.__dict__, "manifest_sha256": "b" * 64})
        self.assertFalse(self.check(tampered).ok)

    def test_unknown_key_is_rejected(self):
        other = SignedApproval(
            **{**self.approval.__dict__, "key_id": "0" * 64})
        self.assertFalse(self.check(other).ok)

    def test_revoked_key_is_rejected(self):
        store = TrustStore.from_mapping({
            "schema_version": 1,
            "keys": [{
                "key_id": TEST_KEY_ID,
                "public_key": TEST_PUBLIC.hex(),
                "status": "revoked",
                "not_before": "2020-01-01T00:00:00Z",
                "not_after": None,
            }],
        })
        self.assertFalse(self.check(self.approval, store).ok)

    def test_key_validity_window_is_enforced(self):
        store = TrustStore.from_mapping({
            "schema_version": 1,
            "keys": [{
                "key_id": TEST_KEY_ID,
                "public_key": TEST_PUBLIC.hex(),
                "status": "active",
                "not_before": "2020-01-01T00:00:00Z",
                "not_after": "2026-12-01T00:00:00Z",
            }],
        })
        self.assertFalse(self.check(self.approval, store).ok)

    def test_expired_approval_is_rejected(self):
        expired = good_approval(self.manifest,
                                expires_at="2020-01-01T00:00:00Z")
        self.assertFalse(self.check(expired).ok)

    def test_lifetime_cap_is_enforced(self):
        long_lived = good_approval(
            self.manifest,
            approved_at="2026-01-01T00:00:00Z",
            expires_at="2026-12-01T00:00:00Z")
        result = self.check(long_lived)
        self.assertFalse(result.ok)
        self.assertTrue(any("lifetime" in reason for reason in result.reasons))

    def test_future_approval_is_rejected(self):
        future = good_approval(
            self.manifest,
            approved_at=_iso(timedelta(days=1)),
            expires_at=_iso(timedelta(days=2)))
        result = self.check(future)
        self.assertFalse(result.ok)
        self.assertTrue(any("future" in reason for reason in result.reasons))

    def test_missing_expiry_is_not_constructible(self):
        payload = self.approval.to_mapping()
        del payload["expires_at"]
        with self.assertRaises(ApprovalError):
            SignedApproval.from_mapping(payload)

    def test_baseline_version_mismatch_is_rejected(self):
        other = good_approval(self.manifest, baseline_version=9)
        self.assertFalse(self.check(other).ok)

    def test_rollback_floor_is_rejected(self):
        store = TrustStore.from_mapping(
            trust_store_mapping({self.manifest.baseline_id: 5}))
        self.assertFalse(self.check(self.approval, store).ok)

    def test_bad_nonce_is_rejected_at_schema(self):
        payload = self.approval.to_mapping()
        payload["run_nonce"] = "xyz"
        with self.assertRaises(ApprovalError):
            SignedApproval.from_mapping(payload)

    def test_signing_uses_the_manifest_hash(self):
        other_manifest = make_manifest(baseline_id="wsl-exec-test-2")
        approval = sign_approval(
            TEST_SEED, approval_id="a2", manifest=other_manifest,
            baseline_version=1, approved_by="human:test",
            approved_at=APPROVAL_APPROVED_AT,
            expires_at=APPROVAL_EXPIRES_AT, run_nonce=RUN_NONCE)
        self.assertTrue(
            verify_approval(approval, other_manifest, TEST_STORE, NOW).ok)


class TestTrustStore(unittest.TestCase):
    def test_key_id_must_match_key(self):
        data = trust_store_mapping()
        data["keys"][0]["key_id"] = "0" * 64
        with self.assertRaises(TrustStoreError):
            TrustStore.from_mapping(data)

    def test_unknown_fields_rejected(self):
        data = trust_store_mapping()
        data["extra"] = True
        with self.assertRaises(TrustStoreError):
            TrustStore.from_mapping(data)

    def test_empty_store_rejected(self):
        with self.assertRaises(TrustStoreError):
            TrustStore.from_mapping({"schema_version": 1, "keys": []})


class TestProvenance(unittest.TestCase):
    def test_channel_cannot_be_constructed_directly(self):
        from chaosmind.trust.provenance import Channel
        with self.assertRaises(ProvenanceError):
            Channel("host", object())

    def test_issuer_channels_are_distinct(self):
        issuer = ProvenanceIssuer()
        self.assertIsNot(issuer.host_channel(), issuer.guest_channel())
        self.assertTrue(issuer.authentic("host", issuer.host_channel()))
        self.assertFalse(issuer.authentic("host", issuer.guest_channel()))
        self.assertFalse(issuer.authentic("host", None))


class TestGate(unittest.TestCase):
    def setUp(self):
        self.manifest = make_manifest()
        self.approval = good_approval(self.manifest)
        self.log = log_for(self.manifest, self.approval)
        self.gate = AuthorizationGate(TEST_STORE, clock=lambda: NOW)

    def test_production_authorize_is_disabled(self):
        with self.assertRaises(TrustUnavailable) as ctx:
            self.gate.authorize(self.manifest, self.approval, self.log,
                                ["python", "-m", "pytest"], "/tmp/project")
        self.assertIn("disabled", str(ctx.exception))

    def test_authorize_has_no_time_or_synthetic_override(self):
        with self.assertRaises(TypeError):
            self.gate.authorize(
                self.manifest, self.approval, self.log,
                ["python", "-m", "pytest"], "/tmp/project", now=NOW)
        with self.assertRaises(TypeError):
            self.gate.authorize(
                self.manifest, self.approval, self.log,
                ["python", "-m", "pytest"], "/tmp/project",
                synthetic=False)

    def test_environment_values_change_the_fingerprint(self):
        base = workload_fingerprint(["python"], "/tmp/p", env={"A": "1"})
        other = workload_fingerprint(["python"], "/tmp/p", env={"A": "2"})
        self.assertNotEqual(base, other)
        self.assertEqual(base, workload_fingerprint(["python"], "/tmp/p",
                                                    env={"A": "1"}))

    def test_missing_grant_is_rejected(self):
        with self.assertRaises(TrustDenied):
            self.gate.consume(None, "f" * 64)

    def test_no_store_means_unavailable(self):
        gate = AuthorizationGate(None, clock=lambda: NOW)
        with self.assertRaises(TrustUnavailable):
            gate.authorize(self.manifest, self.approval, self.log,
                           ["python"], "/tmp/project")


class _FakeBackend:
    def __init__(self):
        self.calls = 0

    def available(self):
        return True

    def availability_reason(self):
        return "fake"

    def run(self, request, config):
        self.calls += 1
        return ExecutionResult(status=ExecutionStatus.SUCCESS, exit_code=0,
                               backend="fake")


def _report(backend=None, policy=None):
    from chaosmind.sandbox.policy import (REQUIRED_CONTROLS,
                                          isolation_cache_key)
    key = isolation_cache_key(backend, policy) if backend is not None else ""
    return IsolationReport.from_controls(
        {name: (True, "test") for name in REQUIRED_CONTROLS}, config_key=key)


class TestSandboxEnforcement(unittest.TestCase):
    def setUp(self):
        self.manifest = make_manifest()
        self.approval = good_approval(self.manifest)
        self.log = log_for(self.manifest, self.approval)
        self.gate = AuthorizationGate(TEST_STORE, clock=lambda: NOW)
        self.backend = _FakeBackend()
        self.policy = ExecutionPolicy(allowed_commands=("python",))
        self.sandbox = FailClosedSandbox(
            self.backend, _report(self.backend, self.policy), self.policy,
            trust_gate=self.gate)
        self.request = ExecutionRequest(command=["python", "x.py"],
                                        project_path="/tmp/project")

    def test_execution_without_grant_is_unavailable(self):
        result = self.sandbox.run(self.request, SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.UNAVAILABLE)
        self.assertEqual(self.backend.calls, 0)

    def test_no_grant_is_consumed_and_execution_stays_disabled(self):
        with self.assertRaises(TrustUnavailable):
            self.gate.authorize(
                self.manifest, self.approval, self.log,
                self.request.command, self.request.project_path)
        policy = ExecutionPolicy(allowed_commands=("python",),
                                 require_verified_isolation=False)
        sandbox = FailClosedSandbox(
            self.backend, _report(self.backend, policy), policy,
            trust_gate=self.gate)
        result = sandbox.run(self.request, SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", result.error or "")
        self.assertEqual(self.backend.calls, 0)
        self.request.authorization = object()
        again = sandbox.run(self.request, SandboxConfig())
        self.assertEqual(again.status, ExecutionStatus.UNAVAILABLE)
        self.assertEqual(self.backend.calls, 0)

    def test_missing_gate_is_unavailable(self):
        sandbox = FailClosedSandbox(
            self.backend, _report(self.backend, self.policy), self.policy,
            trust_gate=None)
        result = sandbox.run(self.request, SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.UNAVAILABLE)
        self.assertEqual(self.backend.calls, 0)

    def test_isolation_still_enforced(self):
        sandbox = FailClosedSandbox(self.backend,
                                    IsolationReport.from_controls({}),
                                    self.policy,
                                    trust_gate=self.gate)
        result = sandbox.run(self.request, SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.UNAVAILABLE)
        self.assertEqual(self.backend.calls, 0)

    def test_trust_enforcement_cannot_be_disabled(self):
        with self.assertRaises(ValueError):
            FailClosedSandbox(
                self.backend, _report(self.backend, self.policy), self.policy,
                trust_gate=self.gate, enforce_trust=False)

    def test_production_factory_is_gated_without_environment(self):
        import os
        os.environ.pop("CHAOSMIND_TRUST_STORE", None)
        sandbox = get_sandbox("docker")
        self.assertFalse(sandbox.trust_available())


class TestDecisionHardening(unittest.TestCase):
    def test_receipts_are_bound_to_approval_id(self):
        manifest = make_manifest()
        approval = good_approval(manifest)
        log = log_for(manifest, approval)
        other_approval = good_approval(manifest, approval_id="approval-2")
        decision = decide(log, manifest, other_approval,
                          trust_store=TEST_STORE)
        self.assertIsNot(decision.state, TrustState.TRUSTED)

    def test_coherent_forgery_cannot_be_trusted_without_store(self):
        manifest = make_manifest()
        approval = good_approval(manifest)
        log = log_for(manifest, approval)
        self.assertIs(decide(log, manifest, approval).state,
                      TrustState.REJECTED)


if __name__ == "__main__":
    unittest.main()
