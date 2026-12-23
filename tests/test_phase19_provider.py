"""Phase 19 provider architecture tests."""

from __future__ import annotations

import unittest

from chaosmind.collab.model_provider import (
    AuditLogger, CostEstimator, MockProvider, ModelRegistry,
    ProviderConfig, ProviderRecovery, StructuredOutputValidator,
    UsageBudget, CompletionRequest, ProviderBackedAdapter,
    provider_backed_complete, BudgetExceededError, ValidationError,
)


class ProviderArchitectureTests(unittest.TestCase):
    def test_mock_provider_returns_json(self):
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="mock", enabled=True, model_id="mock-model")
        reg.register(MockProvider(), cfg)
        req = CompletionRequest(prompt="hello", response_format="json")
        resp = provider_backed_complete(reg, "mock", req)
        obj = StructuredOutputValidator.parse_json(resp.text)
        self.assertIn("summary", obj)

    def test_budget_enforced(self):
        budget = UsageBudget(max_cost_usd=0.0, max_tokens=1)
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="mock", enabled=True, model_id="mock-model")
        reg.register(MockProvider(), cfg)
        req = CompletionRequest(prompt="hello")
        with self.assertRaises(BudgetExceededError):
            provider_backed_complete(reg, "mock", req, budget=budget)

    def test_provider_recovery_retries_timeout(self):
        calls = {"n": 0}
        def flaky():
            calls["n"] += 1
            if calls["n"] == 1:
                from chaosmind.collab.model_provider import ProviderTimeoutError
                raise ProviderTimeoutError("timeout")
            return "ok"
        rec = ProviderRecovery(max_retries=1, base_delay=0.0)
        self.assertEqual(rec.run(flaky), "ok")

    def test_structured_output_validation(self):
        with self.assertRaises(ValidationError):
            StructuredOutputValidator.parse_json("{bad")
        with self.assertRaises(ValidationError):
            StructuredOutputValidator.require_keys({"a": 1}, ["b"])

    def test_cost_estimator_groq(self):
        cost = CostEstimator.estimate("openai/gpt-oss-20b", 1_000_000, 1_000_000)
        self.assertAlmostEqual(cost, 0.40, places=2)

    def test_provider_backed_adapter(self):
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="mock", enabled=True, model_id="mock-model")
        reg.register(MockProvider(fixed_output={"summary": "s", "findings": []}), cfg)
        adapter = ProviderBackedAdapter(reg, "mock")
        out = adapter.execute({"role": "researcher", "objective": "x"})
        self.assertEqual(out["provider"], "mock")
        self.assertEqual(out["summary"], "s")

    def test_audit_logging(self):
        audit = AuditLogger()
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="mock", enabled=True, model_id="mock-model")
        reg.register(MockProvider(), cfg)
        req = CompletionRequest(prompt="hello")
        provider_backed_complete(reg, "mock", req, audit=audit)
        self.assertEqual(len(audit.recent()), 1)

    def test_orchestration_not_provider_specific(self):
        # ProviderBackedAdapter can be swapped without changing orchestration contract.
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="mock", enabled=True, model_id="mock-model")
        reg.register(MockProvider(), cfg)
        adapter = ProviderBackedAdapter(reg, "mock")
        identity = adapter.identity()
        self.assertIn("provider", identity)
        self.assertTrue(adapter.available())

    def test_disabled_live_provider_not_available(self):
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="groq", enabled=False,
                             model_id="openai/gpt-oss-20b")
        # Register mock as placeholder? Use MockProvider for interface only.
        reg.register(MockProvider(), cfg)
        adapter = ProviderBackedAdapter(reg, "groq")
        self.assertFalse(adapter.available())


if __name__ == "__main__":
    unittest.main()

