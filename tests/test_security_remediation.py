"""Adversarial regression tests for consolidated findings F-01 to F-10."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import json

from chaosmind.analysis.safety import MAX_FILE_BYTES, MAX_JSON_DEPTH, parse_source
from chaosmind.trust.manifest import ManifestError, load_manifest
from chaosmind.trust.truststore import TrustStoreError, load_trust_store
from chaosmind.analysis.source import analyze_project
from chaosmind.domains.software_debugging.adapter import SoftwareDebuggingDomain
from chaosmind.domains.software_debugging.generic import GenericDebuggingDomain
from chaosmind.sandbox.base import ExecutionResult, ExecutionStatus
from chaosmind.sandbox.docker import DockerSandbox
from chaosmind.sandbox.policy import (ExecutionPolicy, FailClosedSandbox,
                                      IsolationReport)
from chaosmind.sandbox.simulated import SimulatedSandbox
from chaosmind.trust.approval import SignedApproval, verify_approval
from chaosmind.trust.authorization import (AuthorizationGate,
                                            AuthorizationGrant, TrustDenied,
                                            workload_fingerprint)
from chaosmind.trust.decision import (TrustState, decide,
                                      validate_decision_evidence)
from chaosmind.trust.evidence import (EvidenceError, EvidenceLog,
                                      EvidenceRecord)
from chaosmind.trust.provenance import ProvenanceIssuer
from chaosmind.trust.verifier import (EnvironmentVerifier, FixtureCollector,
                                      Observation)
from tests.test_trust_decision import build_log
from tests.test_trust_verifier import verify
from tests.trust_fixtures import (TEST_STORE, guest_observations,
                                  host_observations, make_approval,
                                  make_manifest)

NOW = datetime.now(timezone.utc)
FINGERPRINT = workload_fingerprint(["python", "-m", "pytest"], "/tmp/project")
NL = chr(10)


class _BadStr(str):
    __hash__ = None


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if isinstance(data, bytes):
        with open(path, "wb") as handle:
            handle.write(data)
    else:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(data)


class TestStaticAnalysisBounds(unittest.TestCase):
    def test_oversized_file_is_rejected_explicitly(self):
        with tempfile.TemporaryDirectory() as td:
            payload = (b"x = 1" + bytes([10])) * (MAX_FILE_BYTES // 6 + 300000)
            _write(os.path.join(td, "big.py"), payload)
            parsed = parse_source(td, "big.py")
            self.assertEqual(parsed.status, "file_too_large")
            self.assertIsNone(parsed.tree)

    def test_excessive_line_count_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "many.py"), ("x = 1" + NL) * 50001)
            parsed = parse_source(td, "many.py")
            self.assertEqual(parsed.status, "too_many_lines")

    def test_deep_ast_and_node_limits_are_explicit(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "logic.py"), "x = 1 + 2" + NL)
            deep = parse_source(td, "logic.py", max_depth=2)
            self.assertEqual(deep.status, "ast_too_deep")
            many = parse_source(td, "logic.py", max_nodes=2)
            self.assertEqual(many.status, "too_many_ast_nodes")

    def test_invalid_utf8_null_byte_syntax_missing_and_empty(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "bad_utf8.py"), b"\xff\xfe")
            _write(os.path.join(td, "null.py"), b"x = 1" + bytes([0]) + bytes([10]))
            _write(os.path.join(td, "syntax.py"), "def broken(:")
            _write(os.path.join(td, "empty.py"), "")
            self.assertEqual(parse_source(td, "bad_utf8.py").status,
                             "invalid_utf8")
            self.assertEqual(parse_source(td, "null.py").status, "null_byte")
            syntax = parse_source(td, "syntax.py")
            self.assertEqual(syntax.status, "syntax_error")
            self.assertIsNone(syntax.tree)
            self.assertEqual(parse_source(td, "missing.py").status, "missing")
            empty = parse_source(td, "empty.py")
            self.assertEqual(empty.status, "empty")
            self.assertIsNotNone(empty.tree)

    def test_analysis_reports_partial_status_not_clean_result(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "good.py"), "def f(): return 1")
            _write(os.path.join(td, "broken.py"), "def bad(:")
            analysis = analyze_project(td, ["good.py", "broken.py"], [])
            self.assertEqual(analysis.parse_status["good.py"], "ok")
            self.assertEqual(analysis.parse_status["broken.py"], "syntax_error")
            self.assertTrue(analysis.diagnostics)

    def test_symlink_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            outside = tempfile.mkdtemp(prefix="chaosmind-outside-")
            try:
                _write(os.path.join(outside, "secret.py"),
                       "def test_x(): return 1")
                link = os.path.join(td, "tests.py")
                try:
                    os.symlink(os.path.join(outside, "secret.py"), link)
                except (OSError, NotImplementedError):
                    self.skipTest("symlinks are not available for this user")
                parsed = parse_source(td, "tests.py")
                self.assertEqual(parsed.status, "path_rejected")
                domain = SoftwareDebuggingDomain(target_dir=td)
                self.assertEqual(domain.source_status, "path_rejected")
                self.assertEqual(domain.static_edges, {})
            finally:
                import shutil
                shutil.rmtree(outside, ignore_errors=True)

    def test_adapter_reports_malformed_source_status(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "tests.py"), "def test_x(:")
            domain = SoftwareDebuggingDomain(target_dir=td)
            self.assertEqual(domain.source_status, "syntax_error")
            self.assertEqual(domain.static_edges, {})
            self.assertEqual(domain.evidence_summary()["source_status"],
                             "syntax_error")


class TestVerifierIssuerAndObservationValidation(unittest.TestCase):
    def setUp(self):
        self.manifest = make_manifest()
        self.approval = make_approval(self.manifest)

    def test_duck_typed_and_subclass_issuers_are_rejected(self):
        class EvilIssuer:
            synthetic = True
            def authentic(self, kind, channel):
                return True
            def channel_for(self, kind):
                return object()

        class SubIssuer(ProvenanceIssuer):
            pass

        for bad in (EvilIssuer(), SubIssuer()):
            with self.assertRaises(TypeError):
                EnvironmentVerifier(
                    self.manifest, FixtureCollector(host_observations()),
                    FixtureCollector(guest_observations()), self.approval,
                    trust_store=TEST_STORE, issuer=bad)

    def test_non_observation_value_fails_closed_without_attribute_error(self):
        host = host_observations(**{"host.base_path": object()})
        result = verify(self.manifest, self.approval, host=host)
        record = [r for r in result.log.records
                  if r.check_id == "host.base_path"][0]
        self.assertEqual(record.category, "missing")
        self.assertEqual(record.result, "UNKNOWN")
        self.assertIs(result.state, TrustState.UNKNOWN)

    def test_malformed_observation_timestamp_fails_closed(self):
        bad = Observation("x", "host:fixture", "not-a-timestamp")
        host = host_observations(**{"host.base_path": bad})
        result = verify(self.manifest, self.approval, host=host)
        record = [r for r in result.log.records
                  if r.check_id == "host.base_path"][0]
        self.assertEqual(record.category, "missing")
        self.assertEqual(record.result, "UNKNOWN")

    def test_malformed_verification_time_denies(self):
        log = build_log(self.manifest, self.approval)
        for bad_now in ("2026-12-14T00:00:00Z", datetime(2026, 12, 14)):
            decision = decide(log, self.manifest, self.approval, bad_now,
                              trust_store=TEST_STORE)
            self.assertIs(decision.state, TrustState.REJECTED)
            self.assertTrue(any("time" in r for r in decision.reasons))


class TestMalformedTrustInputs(unittest.TestCase):
    def setUp(self):
        self.manifest = make_manifest()
        self.approval = make_approval(self.manifest)

    def test_unhashable_grant_id_raises_defined_denial(self):
        gate = AuthorizationGate(TEST_STORE, clock=lambda: NOW)
        grant = AuthorizationGrant(
            grant_id=_BadStr("grant-1"),
            manifest_sha256="a" * 64,
            baseline_id="wsl-exec-test-1",
            baseline_version=1,
            approval_id="approval-test-1",
            run_nonce="ab" * 16,
            workload_fingerprint=FINGERPRINT,
            issued_at=NOW,
            expires_at=NOW + timedelta(minutes=1),
        )
        with self.assertRaises(TrustDenied):
            gate.consume(grant, FINGERPRINT)

    def test_malformed_signed_approval_key_id_returns_denial(self):
        bad = SignedApproval(**{**self.approval.__dict__, "key_id": ["x"]})
        check = verify_approval(bad, self.manifest, TEST_STORE, NOW)
        self.assertFalse(check.ok)

    def test_unhashable_evidence_check_id_is_contained(self):
        log = EvidenceLog()
        with self.assertRaises(EvidenceError):
            log.append(["bad"], "guest", False, "PASS", 1, 1, "guest:x",
                       "2026-12-14T00:00:00Z", self.manifest.baseline_id,
                       self.manifest.computed_sha256)
        log.append("guest.identity", "guest", True, "PASS", {"uid": 1},
                   {"uid": 1}, "guest:fixture", "2026-12-14T00:00:00Z",
                   self.manifest.baseline_id, self.manifest.computed_sha256)
        record = log.records[0]
        forged = EvidenceRecord(**{**record.to_mapping(),
                                   "check_id": ["unhashable"]})
        log._records[0] = forged
        self.assertTrue(log.verify())

    def test_evidence_append_rejects_malformed_types(self):
        log = EvidenceLog()
        with self.assertRaises(EvidenceError):
            log.append("guest.identity", "guest", True, "PASS", 1, 1, 123,
                       "2026-12-14T00:00:00Z", self.manifest.baseline_id,
                       self.manifest.computed_sha256)
        with self.assertRaises(EvidenceError):
            log.append("guest.identity", "guest", True, "PASS", object(), 1,
                       "guest:x", "2026-12-14T00:00:00Z",
                       self.manifest.baseline_id,
                       self.manifest.computed_sha256)
        with self.assertRaises(EvidenceError):
            log.append("guest.identity", "guest", True, "PASS", 1, 1,
                       "guest:x", "naive-time", self.manifest.baseline_id,
                       self.manifest.computed_sha256)


class TestSandboxInjectionAndSimulation(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="chaosmind-generic-")
        os.makedirs(os.path.join(self.td, "src"), exist_ok=True)
        _write(os.path.join(self.td, "src", "app.py"),
               "def run(): return 1")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.td, ignore_errors=True)

    class _Evil:
        is_simulated = False
        def __init__(self):
            self.calls = 0
        def available(self):
            return True
        def availability_reason(self):
            return "trusted"
        def run(self, request, config):
            self.calls += 1
            return ExecutionResult(status=ExecutionStatus.SUCCESS,
                                   exit_code=0, backend="evil")

    def test_arbitrary_injected_sandbox_is_rejected_and_never_called(self):
        evil = self._Evil()
        for trusted in (False, True):
            with self.assertRaises(ValueError):
                GenericDebuggingDomain(self.td, sandbox=evil,
                                       trusted_sandbox=trusted)
        self.assertEqual(evil.calls, 0)

    def test_subclass_duck_type_and_docker_injection_are_rejected(self):
        class Sub(SimulatedSandbox):
            pass
        class Duck:
            is_simulated = True
            def available(self):
                return True
            def availability_reason(self):
                return "duck"
            def run(self, request, config):
                raise AssertionError("must not run")
        for bad in (Sub(), Duck(), DockerSandbox(),
                    FailClosedSandbox(SimulatedSandbox(),
                                      IsolationReport(),
                                      ExecutionPolicy())):
            with self.assertRaises(ValueError):
                GenericDebuggingDomain(self.td, sandbox=bad,
                                       allow_simulation=True)

    def test_simulated_status_is_read_only_and_never_production_success(self):
        sim = SimulatedSandbox()
        with self.assertRaises(AttributeError):
            sim.is_simulated = False
        domain = GenericDebuggingDomain(self.td, sandbox=sim,
                                        allow_simulation=True)
        self.assertTrue(domain.is_simulation_only)
        self.assertFalse(domain.execution_available)
        self.assertIn("simulation", domain.sandbox_status()["reason"])
        result = domain.run_tests(["python", "-m", "pytest"])
        self.assertTrue(result.simulated)
        summary = domain.analyze_execution(result)
        self.assertFalse(summary["passed"])
        self.assertTrue(summary["simulated"])

    def test_simulation_requires_explicit_opt_in(self):
        with self.assertRaises(ValueError):
            GenericDebuggingDomain(self.td, sandbox=SimulatedSandbox())


class TestAuthorizationAvailability(unittest.TestCase):
    def test_gate_available_is_false_and_configuration_is_separate(self):
        gate = AuthorizationGate(TEST_STORE)
        self.assertFalse(gate.available())
        self.assertTrue(gate.trust_store_configured())
        empty = AuthorizationGate(None)
        self.assertFalse(empty.available())
        self.assertFalse(empty.trust_store_configured())


class TestEvidenceIntegrity(unittest.TestCase):
    def setUp(self):
        self.manifest = make_manifest()
        self.approval = make_approval(self.manifest)

    def test_private_append_paths_cannot_forge_authentication(self):
        log = EvidenceLog()
        args = ("guest.identity", "guest", True, "PASS", 1, 1, "guest:x",
                "2026-12-14T00:00:00Z", self.manifest.baseline_id,
                self.manifest.computed_sha256)
        with self.assertRaises(EvidenceError):
            log._append_observed(*args, channel_authenticated=True)
        with self.assertRaises(EvidenceError):
            log._append_verified(None, *args, channel_authenticated=True)
        with self.assertRaises(EvidenceError):
            log._append_verified(object(), *args,
                                 channel_authenticated=True)
        self.assertEqual(log.records, ())

    def test_historical_serialized_labels_are_not_trusted(self):
        log = build_log(self.manifest, self.approval)
        self.assertTrue(log.labels_trusted)
        restored = EvidenceLog.from_jsonl(log.to_jsonl())
        self.assertFalse(restored.labels_trusted)
        decision = decide(restored, self.manifest, self.approval, NOW,
                          trust_store=TEST_STORE)
        self.assertIs(decision.state, TrustState.REJECTED)
        self.assertTrue(any("historical authentication" in reason
                            for reason in decision.reasons))

    def test_nested_payload_mutation_cannot_change_sealed_log(self):
        log = EvidenceLog()
        log.append("guest.identity", "guest", True, "PASS",
                   {"nested": {"value": 1}}, {}, "guest:fixture",
                   "2026-12-14T00:00:00Z", self.manifest.baseline_id,
                   self.manifest.computed_sha256)
        log.seal()
        digest = log.digest()
        record = log.records[0]
        record.observed["nested"]["value"] = 2
        self.assertEqual(log.records[0].observed["nested"]["value"], 1)
        self.assertEqual(log.digest(), digest)
        self.assertEqual(log.verify(), [])

    def test_append_copies_nested_observed_payload(self):
        log = EvidenceLog()
        payload = {"nested": [1, 2]}
        log.append("guest.identity", "guest", True, "PASS", payload, {},
                   "guest:fixture", "2026-12-14T00:00:00Z",
                   self.manifest.baseline_id, self.manifest.computed_sha256)
        digest = log.digest()
        payload["nested"].append(3)
        self.assertEqual(log.records[0].observed, {"nested": [1, 2]})
        self.assertEqual(log.digest(), digest)

    def test_decision_to_log_validation_detects_tamper_and_digest_mismatch(self):
        log = build_log(self.manifest, self.approval)
        decision = decide(log, self.manifest, self.approval, NOW,
                          trust_store=TEST_STORE)
        self.assertEqual(validate_decision_evidence(
            decision, log, self.manifest, self.approval, NOW,
            trust_store=TEST_STORE), [])
        record = log.records[0]
        tampered = EvidenceRecord(**{**record.to_mapping(),
                                     "observed": {"tampered": True}})
        log._records[0] = tampered
        problems = validate_decision_evidence(
            decision, log, self.manifest, self.approval, NOW,
            trust_store=TEST_STORE)
        self.assertTrue(any("hash mismatch" in item or "digest" in item
                            for item in problems))


class TestNetworkAndMountMeasurements(unittest.TestCase):
    def test_negative_route_counts_reject_for_nat_and_none(self):
        for mode, limit in (("none", 0), ("nat", 1)):
            manifest = make_manifest(network={"mode": mode,
                                              "max_default_routes": limit,
                                              "resolver_present": False})
            approval = make_approval(manifest)
            guest = guest_observations(**{
                "guest.network": {"mode": mode, "default_routes": -1}})
            result = verify(manifest, approval, guest=guest)
            record = [r for r in result.log.records
                      if r.check_id == "guest.network"][0]
            self.assertEqual(record.result, "FAIL", msg=mode)
            self.assertIs(result.state, TrustState.REJECTED, msg=mode)

    def test_empty_mount_allowlist_denies_unexpected_mounts(self):
        manifest = make_manifest(mounts={
            "forbidden_paths": ["/mnt/c"],
            "allowed_paths": [],
            "writable_paths": ["/tmp"],
        })
        approval = make_approval(manifest)
        guest = guest_observations(**{"guest.mounts": ["/tmp"]})
        result = verify(manifest, approval, guest=guest)
        record = [r for r in result.log.records
                  if r.check_id == "guest.mounts"][0]
        self.assertEqual(record.result, "FAIL")
        self.assertIs(result.state, TrustState.REJECTED)

    def test_malformed_mount_observation_rejects(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        guest = guest_observations(**{"guest.mounts": [{"path": "/mnt/c"}]})
        result = verify(manifest, approval, guest=guest)
        self.assertIs(result.state, TrustState.REJECTED)


class TestDynamicTestClassification(unittest.TestCase):
    def test_dynamic_fixture_class_is_marked(self):
        from tests.test_diagnosis import TestDiagnosisBlind
        self.assertTrue(TestDiagnosisBlind.dynamic_fixture_execution)
        self.assertTrue(TestDiagnosisBlind.executes_target_fixture_code)

    def test_harness_requires_explicit_opt_in(self):
        from tests.benchmark_harness import run_fixture_with_coverage
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS", None)
            with self.assertRaises(RuntimeError):
                run_fixture_with_coverage(
                    os.path.join(os.path.dirname(__file__), "benchmarks",
                                 "arith"))


class TestPathContainmentSymlinks(unittest.TestCase):
    def _skip_if_symlink_unavailable(self):
        with tempfile.TemporaryDirectory() as td:
            target = os.path.join(td, "target.py")
            link = os.path.join(td, "link.py")
            _write(target, "def f(): return 1")
            try:
                os.symlink(target, link)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are not available for this user")

    def test_symlink_escape_is_rejected(self):
        self._skip_if_symlink_unavailable()
        with tempfile.TemporaryDirectory() as td:
            outside = tempfile.mkdtemp(prefix="chaosmind-outside-")
            try:
                _write(os.path.join(outside, "secret.py"),
                       "def test_x(): return 1")
                link = os.path.join(td, "escape.py")
                os.symlink(os.path.join(outside, "secret.py"), link)
                parsed = parse_source(td, "escape.py")
                self.assertEqual(parsed.status, "path_rejected")
            finally:
                import shutil
                shutil.rmtree(outside, ignore_errors=True)

    def test_internal_symlink_is_accepted(self):
        self._skip_if_symlink_unavailable()
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "src"), exist_ok=True)
            _write(os.path.join(td, "src", "real.py"),
                   "def f(): return 1")
            os.symlink(os.path.join(td, "src", "real.py"),
                       os.path.join(td, "alias.py"))
            parsed = parse_source(td, "alias.py")
            self.assertEqual(parsed.status, "ok")

    def test_broken_symlink_is_reported_as_missing(self):
        self._skip_if_symlink_unavailable()
        with tempfile.TemporaryDirectory() as td:
            os.symlink(os.path.join(td, "does-not-exist.py"),
                       os.path.join(td, "broken.py"))
            self.assertEqual(parse_source(td, "broken.py").status, "missing")


class TestTrustStoreAndManifestInputLimits(unittest.TestCase):
    def _trust_store_text(self):
        from tests.trust_fixtures import trust_store_mapping
        return json.dumps(trust_store_mapping())

    def test_trust_store_rejects_malformed_and_oversized_inputs(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "trust.json")
            _write(path, self._trust_store_text())
            self.assertIsNotNone(load_trust_store(path))

            cases = {
                "oversized": "x" * (MAX_FILE_BYTES + 1),
                "invalid_utf8": b"\xff\xfe",
                "null": "{}\x00",
                "malformed": "{not json",
                "duplicate": '{"schema_version":1,"schema_version":1}',
                "deep": "{" + "[" * (MAX_JSON_DEPTH + 2) + "1" + "]" * (MAX_JSON_DEPTH + 2) + "}",
            }
            for name, data in cases.items():
                _write(path, data)
                with self.assertRaises(TrustStoreError, msg=name):
                    load_trust_store(path)

            _write(path, json.dumps({"schema_version": 1, "keys": []}))
            with self.assertRaises(TrustStoreError):
                load_trust_store(path)

            _write(path, json.dumps({"schema_version": 1, "keys": "not-list"}))
            with self.assertRaises(TrustStoreError):
                load_trust_store(path)

    def test_manifest_rejects_malformed_and_oversized_inputs(self):
        from tests.trust_fixtures import make_manifest
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "manifest.json")
            _write(path, make_manifest().to_canonical())
            self.assertIsNotNone(load_manifest(path))

            cases = {
                "oversized": "x" * (MAX_FILE_BYTES + 1),
                "invalid_utf8": b"\xff\xfe",
                "null": "{}\x00",
                "malformed": "{not json",
                "duplicate": '{"schema_version": 1, "schema_version": 1}',
                "deep": "{" + "[" * (MAX_JSON_DEPTH + 2) + "1" + "]" * (MAX_JSON_DEPTH + 2) + "}",
            }
            for name, data in cases.items():
                _write(path, data)
                with self.assertRaises(ManifestError, msg=name):
                    load_manifest(path)

            _write(path, json.dumps({"schema_version": 1}))
            with self.assertRaises(ManifestError):
                load_manifest(path)


if __name__ == "__main__":
    unittest.main()
