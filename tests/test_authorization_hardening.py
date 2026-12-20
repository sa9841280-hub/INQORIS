"""Adversarial tests for authorization lifecycle and production disablement.

These tests cover disabled production authorization, malformed grants, frozen
object mutation, trusted-clock expiry, registry cleanup, synthetic provenance,
unverified isolation and disabled backend execution.  Grant-lifecycle tests
use a test-only registration helper; production ``authorize`` always refuses.
"""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from chaosmind.sandbox.base import (
    ExecutionRequest,
    ExecutionStatus,
    SandboxConfig,
)
from chaosmind.sandbox.docker import DockerSandbox
from chaosmind.sandbox.policy import (
    REQUIRED_CONTROLS,
    ExecutionPolicy,
    FailClosedSandbox,
    IsolationReport,
    isolation_cache_key,
    verify_isolation,
)
from chaosmind.sandbox.simulated import SimulatedSandbox
from chaosmind.trust import provenance
from chaosmind.trust.authorization import (
    AuthorizationGate,
    AuthorizationGrant,
    TrustDenied,
    TrustUnavailable,
    workload_fingerprint,
)
from chaosmind.trust.provenance import Channel, ProvenanceError, ProvenanceIssuer
from chaosmind.trust.verifier import (
    EnvironmentVerifier,
    FixtureCollector,
)
from tests.test_trust_decision import build_log
from tests.test_trust_verifier import verify
from tests.trust_fixtures import (
    TEST_STORE,
    guest_observations,
    host_observations,
    make_approval,
    make_manifest,
)

NOW = datetime.now(timezone.utc)
FINGERPRINT = workload_fingerprint(
    ["python", "-m", "pytest"], "/tmp/project")


def _setup():
    manifest = make_manifest()
    approval = make_approval(manifest)
    log = build_log(manifest, approval)
    return manifest, approval, log


def _gate(clock_value=None):
    return AuthorizationGate(TEST_STORE,
                             clock=(lambda: clock_value) if clock_value is not None
                             else (lambda: NOW))


def _grant(grant_id="grant-1", expires_at=None, fingerprint=FINGERPRINT):
    return AuthorizationGrant(
        grant_id=grant_id,
        manifest_sha256="a" * 64,
        baseline_id="wsl-exec-test-1",
        baseline_version=1,
        approval_id="approval-test-1",
        run_nonce="ab" * 16,
        workload_fingerprint=fingerprint,
        issued_at=NOW,
        expires_at=expires_at or NOW + timedelta(minutes=1),
    )


def _register_test_grant(gate, grant):
    """Test-only white-box registration.  Not a production API."""
    gate._issued[grant.grant_id] = (grant, gate._grant_snapshot(grant))
    return grant


def _request(command=None):
    return ExecutionRequest(command=command or ["python", "-m", "pytest"],
                            project_path="/tmp/project")


class TestProductionAuthorizationDisabled(unittest.TestCase):
    def setUp(self):
        self.manifest, self.approval, self.log = _setup()

    def test_authorize_is_unavailable_even_with_fixtures(self):
        gate = _gate()
        with self.assertRaises(TrustUnavailable) as ctx:
            gate.authorize(
                self.manifest, self.approval, self.log,
                ["python", "-m", "pytest"], "/tmp/project")
        self.assertIn("disabled", str(ctx.exception))
        self.assertEqual(gate._issued, {})

    def test_authorize_without_store_is_unavailable(self):
        gate = AuthorizationGate(None, clock=lambda: NOW)
        with self.assertRaises(TrustUnavailable) as ctx:
            gate.authorize(
                self.manifest, self.approval, self.log,
                ["python", "-m", "pytest"], "/tmp/project")
        self.assertIn("trust store", str(ctx.exception))

    def test_authorize_has_no_time_or_synthetic_override(self):
        gate = _gate()
        with self.assertRaises(TypeError):
            gate.authorize(
                self.manifest, self.approval, self.log,
                ["python"], "/tmp/project", now=NOW)
        with self.assertRaises(TypeError):
            gate.authorize(
                self.manifest, self.approval, self.log,
                ["python"], "/tmp/project", synthetic=False)

    def test_synthetic_trusted_decision_never_authorizes(self):
        from chaosmind.trust.decision import TrustState, decide
        decision = decide(self.log, self.manifest, self.approval, NOW,
                          trust_store=TEST_STORE, synthetic=False)
        self.assertIs(decision.state, TrustState.TRUSTED)
        self.assertTrue(decision.synthetic)
        self.assertFalse(decision.authorizes_workload())


class TestGrantConsumeLifecycle(unittest.TestCase):
    def test_registered_grant_is_accepted_once(self):
        gate = _gate()
        grant = _register_test_grant(gate, _grant())
        gate.consume(grant, FINGERPRINT)
        with self.assertRaises(TrustDenied):
            gate.consume(grant, FINGERPRINT)

    def test_forged_grant_is_rejected(self):
        gate = _gate()
        forged = _grant(grant_id="forged")
        with self.assertRaises(TrustDenied) as ctx:
            gate.consume(forged, FINGERPRINT)
        self.assertIn("not issued by this gate", str(ctx.exception))

    def test_foreign_gate_grant_is_rejected(self):
        gate = _gate()
        other = _gate()
        grant = _register_test_grant(other, _grant())
        with self.assertRaises(TrustDenied):
            gate.consume(grant, FINGERPRINT)

    def test_copied_grant_object_is_rejected(self):
        gate = _gate()
        grant = _register_test_grant(gate, _grant())
        copy = AuthorizationGrant(**{**grant.__dict__})
        with self.assertRaises(TrustDenied) as ctx:
            gate.consume(copy, FINGERPRINT)
        self.assertIn("does not match", str(ctx.exception))

    def test_expired_grant_is_rejected_without_time_override(self):
        gate = _gate(NOW + timedelta(minutes=5))
        grant = _register_test_grant(gate, _grant())
        with self.assertRaises(TrustDenied) as ctx:
            gate.consume(grant, FINGERPRINT)
        self.assertIn("expired", str(ctx.exception))
        self.assertNotIn(grant.grant_id, gate._issued)

    def test_consume_has_no_public_time_override(self):
        gate = _gate()
        grant = _register_test_grant(gate, _grant())
        with self.assertRaises(TypeError):
            gate.consume(grant, FINGERPRINT, now=NOW - timedelta(hours=1))

    def test_modified_frozen_grant_is_rejected(self):
        gate = _gate()
        grant = _register_test_grant(gate, _grant())
        object.__setattr__(grant, "expires_at", NOW + timedelta(days=30))
        with self.assertRaises(TrustDenied) as ctx:
            gate.consume(grant, FINGERPRINT)
        self.assertIn("modified after issuance", str(ctx.exception))

    def test_modified_fingerprint_is_rejected(self):
        gate = _gate()
        grant = _register_test_grant(gate, _grant())
        other = workload_fingerprint(["python", "other.py"], "/tmp/project")
        with self.assertRaises(TrustDenied):
            gate.consume(grant, other)

    def test_malformed_grants_raise_defined_denial(self):
        gate = _gate()
        for bad in (None, "grant", [], {}, ["unhashable"]):
            with self.assertRaises(TrustDenied):
                gate.consume(bad, FINGERPRINT)
        malformed = _grant()
        object.__setattr__(malformed, "grant_id", ["unhashable"])
        with self.assertRaises(TrustDenied):
            gate.consume(malformed, FINGERPRINT)
        bad_lifetime = _grant(expires_at=NOW)
        with self.assertRaises(TrustDenied):
            gate.consume(bad_lifetime, FINGERPRINT)

    def test_expired_registry_entries_are_pruned(self):
        gate = _gate(NOW + timedelta(minutes=10))
        old = _register_test_grant(gate, _grant("old"))
        self.assertIn("old", gate._issued)
        with self.assertRaises(TrustDenied):
            gate.consume(_grant("other"), FINGERPRINT)
        self.assertNotIn(old.grant_id, gate._issued)


class TestProvenanceLimits(unittest.TestCase):
    def test_direct_channel_construction_is_possible_but_not_authentic(self):
        channel = Channel("host", provenance._TOKEN)
        issuer = ProvenanceIssuer()
        self.assertFalse(issuer.authentic("host", channel))
        self.assertTrue(channel.synthetic)

    def test_non_synthetic_channel_is_rejected(self):
        with self.assertRaises(ProvenanceError):
            Channel("host", provenance._TOKEN, synthetic=False)

    def test_synthetic_issuer_channels_are_marked(self):
        issuer = ProvenanceIssuer()
        self.assertTrue(issuer.host_channel().synthetic)
        self.assertTrue(issuer.guest_channel().synthetic)

    def test_production_issuer_is_disabled(self):
        with self.assertRaises(ProvenanceError):
            ProvenanceIssuer(synthetic=False)

    def test_verifier_result_is_synthetic_by_default(self):
        manifest, approval, _ = _setup()
        result = verify(manifest, approval)
        self.assertTrue(result.decision.synthetic)
        self.assertFalse(result.decision.authorizes_workload())

    def test_verifier_refuses_non_synthetic_flag(self):
        manifest, approval, _ = _setup()
        with self.assertRaises(ValueError):
            EnvironmentVerifier(
                manifest, FixtureCollector({}), FixtureCollector({}),
                approval, trust_store=TEST_STORE, synthetic=False)

    def test_verifier_refuses_allow_unauthenticated_escape(self):
        manifest, approval, _ = _setup()
        with self.assertRaises(ValueError):
            EnvironmentVerifier(
                manifest, FixtureCollector({}), FixtureCollector({}),
                approval, trust_store=TEST_STORE,
                allow_unauthenticated=True)

    def test_unauthenticated_observation_is_not_marked_authenticated(self):
        manifest, approval, _ = _setup()
        result = EnvironmentVerifier(
            manifest, FixtureCollector(host_observations()),
            FixtureCollector(guest_observations()), approval,
            trust_store=TEST_STORE).verify()
        self.assertIs(result.state.value, "REJECTED")
        for record in result.log.records:
            if record.category == "derived":
                self.assertFalse(record.channel_authenticated)


class TestIsolationVerificationDisabled(unittest.TestCase):
    def test_verify_isolation_runs_no_backend(self):
        backend = SimulatedSandbox()
        backend.run = lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("isolation probe must not run"))
        report = verify_isolation(backend, ExecutionPolicy())
        self.assertFalse(report.verified())
        self.assertEqual(report.unverified_controls(),
                         sorted(REQUIRED_CONTROLS))

    def test_manual_complete_report_cannot_verify_isolation(self):
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        report = IsolationReport.from_controls(
            {name: (True, "claimed") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        self.assertFalse(report.verified())
        self.assertFalse(report.matches(backend, policy))
        sb = FailClosedSandbox(backend, report, policy, trust_gate=_gate())
        res = sb.run(_request(), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertEqual(backend.calls if hasattr(backend, "calls") else 0, 0)

    def test_unverified_report_cannot_be_used(self):
        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        sb = FailClosedSandbox(backend, verify_isolation(backend, policy),
                               policy, trust_gate=_gate())
        self.assertFalse(sb.available())
        res = sb.run(_request(), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)


class TestBackendExecutionDisabled(unittest.TestCase):
    def test_docker_run_never_calls_subprocess(self):
        sb = DockerSandbox(privileged_runtime=True)
        sb._avail = True
        sb.runtime = "direct"
        with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
            res = sb.run(_request(), SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        self.assertIn("execution disabled", res.error or "")
        mock_run.assert_not_called()

    def test_request_attributes_cannot_enable_execution(self):
        sb = DockerSandbox(privileged_runtime=True)
        sb._avail = True
        sb.runtime = "direct"
        req = _request()
        req._trust_ticket = object()
        req.authorization = object()
        with patch("chaosmind.sandbox.docker.subprocess.run") as mock_run:
            res = sb.run(req, SandboxConfig())
        self.assertEqual(res.status, ExecutionStatus.UNAVAILABLE)
        mock_run.assert_not_called()

    def test_duck_typed_gate_is_rejected(self):
        class FakeGate:
            def available(self):
                return True

            def consume(self, grant, fingerprint):
                return None

        backend = SimulatedSandbox()
        policy = ExecutionPolicy(allowed_commands=("python",))
        report = IsolationReport.from_controls(
            {name: (True, "ok") for name in REQUIRED_CONTROLS},
            config_key=isolation_cache_key(backend, policy))
        with self.assertRaises(TypeError):
            FailClosedSandbox(backend, report, policy, trust_gate=FakeGate())


if __name__ == "__main__":
    unittest.main()
