"""Adversarial regression tests for critical remediation findings N1-N15."""

import os
import pathlib
import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone

from chaosmind.domains.software_debugging.adapter import SoftwareDebuggingDomain
from chaosmind.sandbox.base import ExecutionResult, ExecutionStatus, SandboxConfig
from chaosmind.sandbox.simulated import SimulatedSandbox
from chaosmind.trust.decision import TrustDecision, TrustState, decide
from chaosmind.trust.evidence import EvidenceError, EvidenceLog
from chaosmind.trust.manifest import parse_manifest
from chaosmind.trust.verifier import EnvironmentVerifier, FixtureCollector
from tests.test_trust_decision import build_log
from tests.test_trust_verifier import verify
from tests.trust_fixtures import (
    TEST_STORE,
    guest_observations,
    host_observations,
    make_approval,
    make_manifest,
)

TS = datetime.now(timezone.utc)


class TestN1TargetExecutionRemoved(unittest.TestCase):
    def _write_marker_target(self, root, marker):
        marker_repr = repr(str(marker))
        body = (
            "from pathlib import Path\n"
            f"Path({marker_repr}).write_text('imported', encoding='utf-8')\n"
        )
        for name in ("calc", "stats", "pipeline"):
            with open(os.path.join(root, f"{name}.py"), "w", encoding="utf-8") as fh:
                fh.write(body)
                fh.write(f"def {('run' if name == 'pipeline' else 'mean' if name == 'stats' else 'add')}():\n")
                fh.write("    return 1\n")
        with open(os.path.join(root, "tests.py"), "w", encoding="utf-8") as fh:
            fh.write(body)
            fh.write("def test_add():\n")
            fh.write(f"    Path({marker_repr}).write_text('executed', encoding='utf-8')\n")
            fh.write("    return add()\n")
        with open(os.path.join(root, "calc.py"), "a", encoding="utf-8") as fh:
            fh.write("def add():\n    return 1\n")

    def test_marker_target_is_never_executed_or_imported(self):
        before = set(sys.modules)
        with tempfile.TemporaryDirectory() as td:
            marker = pathlib.Path(td) / "MARKER.txt"
            self._write_marker_target(td, marker)
            domain = SoftwareDebuggingDomain(target_dir=td)
            self.assertFalse(marker.exists(),
                             "target code must never execute or be imported")
            self.assertEqual(domain.analysis_mode, "static-only")
            self.assertEqual(domain.dynamic_execution, "disabled")
            self.assertIn("test_add", domain.static_edges)
            self.assertIn("calc::add", domain.static_edges["test_add"])
            summary = domain.evidence_summary()
            self.assertTrue(summary["static_only"])
            self.assertIn("test_add", domain.test_outcomes)
            self.assertEqual(domain.test_outcomes["test_add"],
                             "not_run_static_only")
            # No target-like modules appeared in sys.modules.
            new_modules = set(sys.modules) - before
            for name in list(new_modules):
                if name.startswith("target") or name in (
                        "calc", "stats", "pipeline", "tests"):
                    self.fail(f"target module imported: {name}")

    def test_adapter_source_has_no_dynamic_loading_or_execution(self):
        path = pathlib.Path(
            "src/chaosmind/domains/software_debugging/adapter.py").resolve()
        if not path.exists():
            root = pathlib.Path(__file__).resolve().parents[1]
            path = root / "src/chaosmind/domains/software_debugging/adapter.py"
        source = path.read_text(encoding="utf-8")
        for token in ("importlib", "exec_module", "spec_from_file_location",
                      "sys.path", "_load_target", "exec(", "eval(", "compile("):
            self.assertNotIn(token, source)


class TestN2N3N14SyntheticProvenance(unittest.TestCase):
    def _happy(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        return manifest, approval, build_log(manifest, approval)

    def test_synthetic_false_argument_cannot_promote_decision(self):
        manifest, approval, log = self._happy()
        decision = decide(log, manifest, approval, TS, trust_store=TEST_STORE,
                          synthetic=False)
        self.assertIs(decision.state, TrustState.TRUSTED)
        self.assertTrue(decision.synthetic)
        self.assertFalse(decision.authorizes_workload())

    def test_direct_non_synthetic_decision_is_rejected(self):
        with self.assertRaises(ValueError):
            TrustDecision(state=TrustState.TRUSTED, reasons=(),
                          evidence_ids=(), baseline_id="b",
                          baseline_sha256="a" * 64, approval_id=None,
                          synthetic=False)

    def test_deserialized_log_cannot_authorize_or_be_mutated(self):
        manifest, approval, log = self._happy()
        restored = EvidenceLog.from_jsonl(log.to_jsonl())
        self.assertTrue(restored.sealed)
        decision = decide(restored, manifest, approval, TS,
                          trust_store=TEST_STORE, synthetic=False)
        self.assertTrue(decision.synthetic)
        self.assertFalse(decision.authorizes_workload())
        with self.assertRaises(EvidenceError):
            restored.append("x", "guest", False, "PASS", 1, 1, "guest:x",
                            "2026-12-14T00:00:00Z", manifest.baseline_id,
                            manifest.computed_sha256)

    def test_caller_cannot_assert_channel_authentication(self):
        manifest, approval, _ = self._happy()
        log = EvidenceLog()
        with self.assertRaises(EvidenceError):
            log.append("guest.identity", "guest", True, "PASS", {}, {},
                       "guest:fixture", "2026-12-14T00:00:00Z",
                       manifest.baseline_id, manifest.computed_sha256,
                       approval.approval_id, channel_authenticated=True)

    def test_missing_and_failed_observations_are_not_authenticated(self):
        manifest, approval, _ = self._happy()
        host = host_observations()
        del host["host.base_path"]
        result = verify(manifest, approval, host=host)
        records = {r.check_id: r for r in result.log.records}
        self.assertFalse(records["host.base_path"].channel_authenticated)
        self.assertEqual(records["host.base_path"].category, "missing")
        self.assertFalse(records["cross.manifest_integrity"].channel_authenticated)
        self.assertTrue(records["host.wsl_version"].channel_authenticated)

        unauth = EnvironmentVerifier(
            manifest, FixtureCollector(host_observations()),
            FixtureCollector(guest_observations()), approval,
            trust_store=TEST_STORE).verify()
        for record in unauth.log.records:
            if record.category == "derived":
                self.assertFalse(record.channel_authenticated)


class TestN4N13Integrity(unittest.TestCase):
    def test_manifest_checks_are_defensive_copies(self):
        manifest = make_manifest()
        checks = manifest.checks
        checks[0]["mandatory"] = False
        self.assertNotEqual(manifest.checks[0]["mandatory"], False)
        self.assertTrue(manifest.hash_matches())

    def test_manifest_hash_recomputes_from_current_content(self):
        manifest = make_manifest()
        original = manifest.computed_sha256
        manifest._data["network"]["max_default_routes"] = 5
        self.assertNotEqual(manifest.computed_sha256, original)
        self.assertFalse(manifest.hash_matches())

    def test_decision_binds_exact_evidence_digest(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        log = build_log(manifest, approval)
        decision = decide(log, manifest, approval, TS, trust_store=TEST_STORE)
        self.assertEqual(decision.evidence_sha256, log.digest())

    def test_verification_seals_log_against_post_verification_mutation(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        result = verify(manifest, approval)
        self.assertTrue(result.log.sealed)
        self.assertIsInstance(result.log._records, tuple)
        with self.assertRaises(TypeError):
            result.log._records[0] = result.log.records[0]
        with self.assertRaises(EvidenceError):
            result.log.append("extra", "guest", False, "PASS", 1, 1,
                              "guest:extra", "2026-12-14T00:00:00Z",
                              manifest.baseline_id, manifest.computed_sha256)

    def test_evidence_record_is_frozen(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        log = build_log(manifest, approval)
        with self.assertRaises(FrozenInstanceError):
            log.records[0].result = "FAIL"


class TestN11NegativeMeasurements(unittest.TestCase):
    def test_negative_process_and_listener_counts_reject(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        for processes, listeners in ((-1, 0), (1, -1), (-5, -5)):
            guest = guest_observations(**{
                "guest.processes": {"processes": processes,
                                    "listeners": listeners}})
            result = verify(manifest, approval, guest=guest)
            record = [r for r in result.log.records
                      if r.check_id == "guest.processes"][0]
            self.assertEqual(record.result, "FAIL")
            self.assertIs(result.state, TrustState.REJECTED)


class TestN15Simulation(unittest.TestCase):
    def test_simulated_results_are_explicitly_marked(self):
        sim = SimulatedSandbox()
        result = sim.run(None, SandboxConfig())
        self.assertEqual(result.status, ExecutionStatus.SUCCESS)
        self.assertTrue(result.simulated)
        self.assertEqual(result.backend, "simulated")
        unavailable = SimulatedSandbox(available=False).run(
            None, SandboxConfig())
        self.assertTrue(unavailable.simulated)
        self.assertEqual(unavailable.status, ExecutionStatus.UNAVAILABLE)

        supplied = ExecutionResult(status=ExecutionStatus.SUCCESS, exit_code=0)
        result2 = SimulatedSandbox(supplied).run(None, SandboxConfig())
        self.assertTrue(result2.simulated)
        self.assertEqual(result2.backend, "simulated")


if __name__ == "__main__":
    unittest.main()
