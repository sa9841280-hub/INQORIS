"""Adversarial audit tests for Phase 19 provider architecture."""

from __future__ import annotations

import socket
import threading
import unittest
from typing import Any, Dict

from chaosmind.collab.model_provider import (
    AuditLogger,
    BudgetExceededError,
    CompletionRequest,
    CostEstimator,
    MockProvider,
    ModelProvider,
    ModelRegistry,
    ProviderBackedAdapter,
    ProviderCapability,
    ProviderConfig,
    ProviderError,
    ProviderRecovery,
    ProviderTimeoutError,
    SecretManager,
    InMemorySecretManager,
    StructuredOutputValidator,
    UsageBudget,
    ValidationError,
    default_groq_config,
    normalize_provider_error,
    provider_backed_complete,
)


class CountingProvider(ModelProvider):
    provider_id = "counting"

    def __init__(self, output: Dict[str, Any] = None, fail_times: int = 0,
                 raise_exc: Exception = None, json_mode: bool = True,
                 max_context: int = 8192) -> None:
        self.output = output or {"summary": "s", "findings": []}
        self.fail_times = fail_times
        self.raise_exc = raise_exc
        self.calls = 0
        self.json_mode = json_mode
        self.max_context = max_context

    def capabilities(self) -> ProviderCapability:
        return ProviderCapability(json_mode=self.json_mode,
                                 max_context_tokens=self.max_context)

    def complete(self, request: CompletionRequest,
                 config: ProviderConfig) -> Any:
        from chaosmind.collab.model_provider import CompletionResponse
        self.calls += 1
        if self.raise_exc is not None:
            raise self.raise_exc
        if self.calls <= self.fail_times:
            raise ProviderTimeoutError("timeout")
        text = __import__("json").dumps(self.output, sort_keys=True)
        return CompletionResponse(
            text=text, model_id=config.model_id or "counting-model",
            provider_id=self.provider_id,
            prompt_tokens=max(1, len(request.prompt) // 4),
            completion_tokens=max(1, len(text) // 4),
            latency_ms=1, raw={"mock": True})


class SecondMockProvider(ModelProvider):
    provider_id = "secondmock"

    def capabilities(self) -> ProviderCapability:
        return ProviderCapability(json_mode=True, max_context_tokens=2048)

    def complete(self, request: CompletionRequest,
                 config: ProviderConfig) -> Any:
        from chaosmind.collab.model_provider import CompletionResponse
        text = __import__("json").dumps({"summary": "second", "findings": []},
                                       sort_keys=True)
        return CompletionResponse(
            text=text, model_id=config.model_id or "second-model",
            provider_id=self.provider_id,
            prompt_tokens=1, completion_tokens=1, latency_ms=1,
            raw={"mock": True})


class Phase19AuditTests(unittest.TestCase):
    def _reg(self, provider, cfg=None):
        reg = ModelRegistry()
        if cfg is None:
            cfg = ProviderConfig(provider_id=provider.provider_id,
                                 enabled=True,
                                 model_id=provider.provider_id + "-model")
        reg.register(provider, cfg)
        return reg

    def test_budget_enforced_before_request(self):
        prov = CountingProvider()
        reg = self._reg(prov)
        budget = UsageBudget(max_cost_usd=0.0, max_tokens=1)
        req = CompletionRequest(prompt="hello world")
        with self.assertRaises(BudgetExceededError):
            provider_backed_complete(reg, prov.provider_id, req, budget=budget)
        self.assertEqual(prov.calls, 0)

    def test_concurrent_budget_no_bypass(self):
        prov = CountingProvider()
        reg = self._reg(prov)
        budget = UsageBudget(max_cost_usd=100.0, max_tokens=5)
        # Each call uses ~2 prompt tokens + completion; allow very few.
        budget2 = UsageBudget(max_cost_usd=100.0, max_tokens=4)
        successes = {"n": 0}
        errors = {"n": 0}
        lock = threading.Lock()

        def worker():
            try:
                provider_backed_complete(reg, prov.provider_id,
                                        CompletionRequest(prompt="hi",
                                                          max_tokens=1),
                                        budget=budget2)
                with lock:
                    successes["n"] += 1
            except BudgetExceededError:
                with lock:
                    errors["n"] += 1

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # Total recorded tokens must not exceed budget by more than one
        # reservation (concurrency serialized by lock).
        self.assertLessEqual(budget2.spent_tokens, 4 +
                             (2 + 1))  # generous bound
        self.assertGreater(errors["n"], 0)

    def test_invalid_output_rejected(self):
        prov = CountingProvider(output={"bad": 1})
        reg = self._reg(prov)
        adapter = ProviderBackedAdapter(reg, prov.provider_id)
        with self.assertRaises(ValidationError):
            adapter.execute({"role": "researcher", "objective": "x"})

    def test_timeout_no_false_success(self):
        prov = CountingProvider(fail_times=10)
        reg = self._reg(prov)
        req = CompletionRequest(prompt="hello")
        with self.assertRaises(ProviderTimeoutError):
            provider_backed_complete(reg, prov.provider_id, req)

    def test_retry_bounded(self):
        prov = CountingProvider(fail_times=10)
        reg = self._reg(prov)
        cfg = reg.get(prov.provider_id)[1]
        cfg.max_retries = 1
        reg.register(prov, cfg)
        # re-register same provider id by overwriting not allowed; use new reg
        reg2 = ModelRegistry()
        prov2 = CountingProvider(fail_times=10)
        cfg2 = ProviderConfig(provider_id=prov2.provider_id, enabled=True,
                              model_id="m", max_retries=1)
        reg2.register(prov2, cfg2)
        req = CompletionRequest(prompt="hello")
        try:
            provider_backed_complete(reg2, prov2.provider_id, req)
        except ProviderTimeoutError:
            pass
        self.assertLessEqual(prov2.calls, 2)

    def test_no_network_mock(self):
        calls = {"n": 0}
        real_socket = socket.socket

        def guarded(*a, **k):
            calls["n"] += 1
            raise RuntimeError("network disabled in audit")

        socket.socket = guarded  # type: ignore
        try:
            reg = ModelRegistry()
            cfg = ProviderConfig(provider_id="mock", enabled=True,
                                 model_id="mock-model")
            reg.register(MockProvider(), cfg)
            req = CompletionRequest(prompt="hello")
            resp = provider_backed_complete(reg, "mock", req)
            self.assertIsNotNone(resp)
        finally:
            socket.socket = real_socket
        self.assertEqual(calls["n"], 0)

    def test_live_disabled_default(self):
        cfg = default_groq_config()
        self.assertFalse(cfg.enabled)
        self.assertEqual(cfg.model_id, "openai/gpt-oss-20b")
        reg = ModelRegistry()
        reg.register(MockProvider(), cfg)
        adapter = ProviderBackedAdapter(reg, "groq")
        self.assertFalse(adapter.available())

    def test_second_mock_provider_registration(self):
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="secondmock", enabled=True,
                             model_id="second-model")
        prov = SecondMockProvider()
        reg.register(prov, cfg)
        adapter = ProviderBackedAdapter(reg, "secondmock")
        out = adapter.execute({"role": "researcher", "objective": "x"})
        self.assertEqual(out["provider"], "secondmock")
        self.assertEqual(out["summary"], "second")

    def test_provider_error_normalization(self):
        prov = CountingProvider(raise_exc=RuntimeError("boom secret"))
        reg = self._reg(prov)
        req = CompletionRequest(prompt="hello")
        with self.assertRaises(ProviderError):
            provider_backed_complete(reg, prov.provider_id, req)
        # normalized message must not echo original
        try:
            provider_backed_complete(reg, prov.provider_id, req)
        except ProviderError as e:
            self.assertNotIn("secret", str(e).lower())
        rec = ProviderRecovery(max_retries=0, base_delay=0.0)
        with self.assertRaises(ProviderError):
            rec.run(lambda: (_ for _ in ()).throw(RuntimeError("x")))

    def test_capabilities_checked_before_execution(self):
        prov = CountingProvider(json_mode=False)
        reg = self._reg(prov)
        req = CompletionRequest(prompt="hello", response_format="json")
        with self.assertRaises(ProviderError):
            provider_backed_complete(reg, prov.provider_id, req)
        self.assertEqual(prov.calls, 0)

    def test_secret_not_in_audit(self):
        secret = "super-secret-value"
        sm = InMemorySecretManager({"API_KEY": secret})
        self.assertTrue(sm.has_secret("API_KEY"))
        audit = AuditLogger()
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="mock", enabled=True,
                             model_id="mock-model")
        reg.register(MockProvider(), cfg)
        req = CompletionRequest(prompt="hello")
        provider_backed_complete(reg, "mock", req, audit=audit)
        for ev in audit.recent():
            self.assertNotIn(secret, str(ev))

    def test_secret_manager_isolation(self):
        a = InMemorySecretManager({"K": "value-a"})
        b = InMemorySecretManager({"K": "value-b"})
        self.assertEqual(a.get_secret("K"), "value-a")
        self.assertEqual(b.get_secret("K"), "value-b")
        self.assertIsNone(a.get_secret("MISSING"))

    def test_provider_switch_no_accounting_corruption(self):
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="mock", enabled=True,
                             model_id="mock-model")
        reg.register(MockProvider(), cfg)
        b1 = UsageBudget(max_cost_usd=10.0, max_tokens=1000)
        b2 = UsageBudget(max_cost_usd=10.0, max_tokens=1000)
        provider_backed_complete(reg, "mock", CompletionRequest(prompt="hi"),
                                budget=b1)
        before = b2.spent_tokens
        provider_backed_complete(reg, "mock", CompletionRequest(prompt="hi"),
                                budget=b2)
        self.assertEqual(before, 0)
        self.assertGreater(b2.spent_tokens, 0)
        # b1 unchanged by b2 call
        b1_before = b1.spent_tokens
        provider_backed_complete(reg, "mock", CompletionRequest(prompt="hi"),
                                budget=b2)
        self.assertEqual(b1.spent_tokens, b1_before)

    def test_mock_contract(self):
        m = MockProvider()
        caps = m.capabilities()
        self.assertTrue(caps.json_mode)
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="mock", enabled=True,
                             model_id="mock-model")
        reg.register(m, cfg)
        req = CompletionRequest(prompt="hello")
        resp = provider_backed_complete(reg, "mock", req)
        obj = StructuredOutputValidator.parse_json(resp.text)
        StructuredOutputValidator.require_keys(obj, ["summary", "findings"])

    def test_redact_secrets(self):
        sm = InMemorySecretManager({"API_KEY": "secret123"})
        self.assertEqual(sm.redact("token secret123 leaked"), "token [REDACTED] leaked")


if __name__ == "__main__":
    unittest.main()
