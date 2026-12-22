"""Tests for integrated autonomous capabilities."""

import tempfile
import unittest
from pathlib import Path

from chaosmind.core.evidence import (
    compare_candidates, detect_contradictions, uncertainty_report,
)
from chaosmind.core.execution import EvaluationRecord
from chaosmind.unified.registry import (
    domain_capabilities, get_domain, list_domains,
)
from chaosmind.unified.runner import run_domain
from chaosmind.models import (
    ModelError, ModelMessage, ModelRequest, LocalModelAdapter,
    MockModelAdapter, get_adapter, list_adapters,
    validate_structured_output,
)
from chaosmind.unified.collaboration import run_calibrated_setpoint_workflow


class TestGenericDebuggingIntegration(unittest.TestCase):
    def test_generic_domain_registered(self):
        names = [d["name"] for d in list_domains()]
        self.assertIn("software_debugging_generic", names)

    def test_generic_domain_executes_static(self):
        result = run_domain("software_debugging_generic", seed=1)
        self.assertEqual(result["domain"], "software_debugging_generic")
        self.assertIn("static_diagnosis", result["extensions"])
        diag = result["extensions"]["static_diagnosis"]
        self.assertFalse(diag["executed_target_code"])
        self.assertEqual(diag["dynamic_execution"], "disabled")
        self.assertTrue(diag["hypotheses"])
        self.assertIn("python", diag["supported_languages"])

    def test_generic_domain_capabilities(self):
        info = domain_capabilities("software_debugging_generic")
        self.assertEqual(info["analysis_mode"], "static-only")
        self.assertEqual(info["dynamic_execution"], "disabled")


class TestAdaptivePipeline(unittest.TestCase):
    def test_engineering_adaptive_completed(self):
        result = run_domain("engineering", seed=1, n_candidates=10, adaptive=True)
        adaptive = result["extensions"]["adaptive"]
        self.assertTrue(adaptive["requested"])
        self.assertTrue(adaptive["attempted"])
        self.assertTrue(adaptive["executed"])
        self.assertEqual(adaptive["status"], "completed")
        self.assertGreaterEqual(adaptive["steps"], 1)
        self.assertIn("stopped_reason", adaptive)
        self.assertTrue(adaptive["evidence_records"])

    def test_scientific_adaptive_completed(self):
        result = run_domain("scientific", seed=1, n_candidates=10, adaptive=True)
        adaptive = result["extensions"]["adaptive"]
        self.assertEqual(adaptive["status"], "completed")
        self.assertGreaterEqual(adaptive["steps"], 1)

    def test_adaptive_disabled_by_default(self):
        result = run_domain("engineering", seed=1, n_candidates=5)
        self.assertNotIn("adaptive", result["extensions"])


class TestModelAdapters(unittest.TestCase):
    def test_mock_deterministic(self):
        adapter = MockModelAdapter(responses=['{"answer": 42}'], available=True)
        response = adapter.complete(ModelRequest(
            messages=[ModelMessage("user", "hello")]))
        self.assertEqual(response.text, '{"answer": 42}')
        self.assertTrue(response.metadata["mock"])

    def test_mock_structured_validation(self):
        adapter = MockModelAdapter(responses=['{"answer": 42}'])
        response = adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        validated = validate_structured_output(response, ["answer"])
        self.assertTrue(validated["valid"])
        self.assertEqual(validated["data"]["answer"], 42)
        bad = validate_structured_output(response, ["missing"])
        self.assertFalse(bad["valid"])

    def test_invalid_request_rejected(self):
        adapter = MockModelAdapter()
        with self.assertRaises(ModelError) as ctx:
            adapter.complete(ModelRequest(messages=[]))
        self.assertEqual(ctx.exception.category, "invalid_request")

    def test_unavailable_adapter_does_not_require_key(self):
        adapter = LocalModelAdapter(base_url="", model="")
        self.assertFalse(adapter.is_available())
        with self.assertRaises(ModelError) as ctx:
            adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        self.assertEqual(ctx.exception.category, "config")

    def test_local_adapter_with_injected_transport(self):
        calls = []

        def transport(url, payload, timeout):
            calls.append(url)
            return {
                "model": "local-test",
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"total_tokens": 3},
            }

        adapter = LocalModelAdapter(base_url="http://127.0.0.1:9/v1",
                                    model="local-test", transport=transport)
        response = adapter.complete(ModelRequest(
            messages=[ModelMessage("user", "hi")]))
        self.assertEqual(response.text, "ok")
        self.assertEqual(response.provider, "local")
        self.assertEqual(calls, ["http://127.0.0.1:9/v1/chat/completions"])

    def test_local_adapter_retries_retryable(self):
        calls = {"n": 0}

        def transport(url, payload, timeout):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ModelError("temporary", category="unavailable", retryable=True)
            return {"choices": [{"message": {"content": "ok"}}]}

        adapter = LocalModelAdapter(base_url="http://127.0.0.1:9/v1",
                                    model="m", max_attempts=2, transport=transport)
        response = adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        self.assertEqual(response.text, "ok")
        self.assertEqual(calls["n"], 2)

    def test_registry_lists_mock_and_local(self):
        names = [row["name"] for row in list_adapters()]
        self.assertIn("mock", names)
        self.assertIn("local", names)
        self.assertIsInstance(get_adapter("mock"), MockModelAdapter)

    def test_solve_with_mock_model_is_optional(self):
        result = run_domain("engineering", seed=1, n_candidates=5, model="mock")
        info = result["extensions"]["model"]
        self.assertTrue(info["requested"])
        self.assertTrue(info["attempted"])
        self.assertTrue(info["executed"])
        self.assertEqual(info["status"], "completed")
        self.assertEqual(info["provider"], "mock")

    def test_solve_with_missing_model_does_not_fail_core(self):
        result = run_domain("engineering", seed=1, n_candidates=5, model="missing")
        info = result["extensions"]["model"]
        self.assertEqual(info["status"], "failed")
        self.assertIn("final", result)


class TestCrossDomainWorkflow(unittest.TestCase):
    def test_calibrated_setpoint_workflow(self):
        result = run_calibrated_setpoint_workflow(seed=2, target_response=10.0)
        self.assertEqual(result["status"], "completed")
        from chaosmind.domains.scientific.parameter_estimation import (
            ScientificParameterEstimationDomain,
        )
        expected = ScientificParameterEstimationDomain.least_squares_solution()
        a = result["calibration"]["a"]
        b = result["calibration"]["b"]
        self.assertAlmostEqual(a, expected["a"], places=6)
        self.assertAlmostEqual(b, expected["b"], places=6)
        best = result["engineering"]["final"]["best"]
        self.assertIsNotNone(best)
        self.assertAlmostEqual(best["objective"], 0.0, places=3)
        self.assertTrue(result["provenance"]["scientific_run_id"])
        self.assertIn("uncertainty", result["engineering"]["evidence"])

    def test_cross_domain_cli(self):
        from chaosmind.cli import main
        with tempfile.TemporaryDirectory() as td:
            code = main(["cross-domain", "--seed", "1", "--out", td])
            self.assertEqual(code, 0)
            self.assertTrue((Path(td) / "cross_domain.json").exists())


if __name__ == "__main__":
    unittest.main()
