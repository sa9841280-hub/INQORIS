"""Phase 19.1 Groq adapter preparation (mock-only) tests."""

from __future__ import annotations

import json
import socket
import threading
import unittest
from typing import Any, Dict

from chaosmind.collab.model_provider import (
    AuditLogger,
    BudgetExceededError,
    CompletionRequest,
    CostEstimator,
    GroqProvider,
    InMemorySecretManager,
    ModelProvider,
    ModelRegistry,
    ProviderAuthError,
    ProviderBackedAdapter,
    ProviderCapability,
    ProviderConfig,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnknownOutcomeError,
    SecretManager,
    StructuredOutputValidator,
    TenantSecretManager,
    TokenUsage,
    UsageBudget,
    ValidationError,
    default_groq_config,
    default_groq_provider,
    normalize_provider_error,
    provider_backed_complete,
)


def _ok_payload(summary="groq summary"):
    return {
        "choices": [{"message": {"content": json.dumps(
            {"summary": summary, "findings": []})}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        "model": "openai/gpt-oss-20b",
    }


class Phase191GroqTests(unittest.TestCase):
    def _reg(self, provider, cfg=None, enabled=True):
        reg = ModelRegistry()
        if cfg is None:
            cfg = ProviderConfig(
                provider_id=provider.provider_id if hasattr(provider, "provider_id") else "groq",
                enabled=enabled,
                model_id="openai/gpt-oss-20b",
            )
        reg.register(provider, cfg)
        return reg

    def test_groq_success_mock_transport(self):
        def transport(url, headers, body, timeout):
            return (200, {}, json.dumps(_ok_payload()).encode())
        p = GroqProvider(transport=transport, api_key="k")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        req = CompletionRequest(prompt="hello", system="sys")
        resp = provider_backed_complete(reg, "groq", req)
        obj = StructuredOutputValidator.parse_json(resp.text)
        self.assertEqual(obj["summary"], "groq summary")
        self.assertTrue(resp.usage_known)
        self.assertEqual(resp.provider_id, "groq")

    def test_disabled_config_no_request(self):
        calls = {"n": 0}

        def transport(*a, **k):
            calls["n"] += 1
            return (200, {}, b"{}")

        p = GroqProvider(transport=transport, api_key="k")
        reg = ModelRegistry()
        cfg = ProviderConfig(provider_id="groq", enabled=False,
                             model_id="openai/gpt-oss-20b")
        reg.register(p, cfg)
        req = CompletionRequest(prompt="hello")
        with self.assertRaises(ProviderError):
            provider_backed_complete(reg, "groq", req)
        self.assertEqual(calls["n"], 0)

    def test_default_config_disabled(self):
        cfg = default_groq_config()
        self.assertFalse(cfg.enabled)
        self.assertEqual(cfg.model_id, "openai/gpt-oss-20b")
        self.assertEqual(cfg.base_url, "https://api.groq.com/openai/v1")

    def test_capability_discovery(self):
        p = GroqProvider(api_key="k")
        caps = p.capabilities()
        self.assertTrue(caps.json_mode)
        self.assertTrue(caps.streaming)

    def test_provider_backed_adapter_unavailable_when_disabled(self):
        reg = ModelRegistry()
        cfg = default_groq_config()
        p = GroqProvider(api_key="k")
        reg.register(p, cfg)
        adapter = ProviderBackedAdapter(reg, "groq")
        self.assertFalse(adapter.available())

    def test_auth_error_normalized(self):
        def transport(url, headers, body, timeout):
            return (401, {}, b'{"error":"unauthorized"}')
        p = GroqProvider(transport=transport, api_key="k")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        req = CompletionRequest(prompt="hello")
        with self.assertRaises(ProviderAuthError):
            provider_backed_complete(reg, "groq", req)

    def test_rate_limit_error(self):
        def transport(url, headers, body, timeout):
            return (429, {}, b'{"error":"rate limited"}')
        p = GroqProvider(transport=transport, api_key="k", max_retries=0)
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        cfg.max_retries = 0
        reg.register(p, cfg)
        req = CompletionRequest(prompt="hello")
        with self.assertRaises(ProviderRateLimitError):
            provider_backed_complete(reg, "groq", req)

    def test_unknown_outcome_on_timeout_not_retried(self):
        calls = {"n": 0}

        def transport(url, headers, body, timeout):
            calls["n"] += 1
            raise socket.timeout("t")

        p = GroqProvider(transport=transport, api_key="k", max_retries=2)
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        cfg.max_retries = 2
        reg.register(p, cfg)
        req = CompletionRequest(prompt="hello")
        budget = UsageBudget(max_cost_usd=10.0, max_tokens=1000)
        with self.assertRaises(ProviderUnknownOutcomeError):
            provider_backed_complete(reg, "groq", req, budget=budget)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(len(budget.unknown_outcomes), 1)

    def test_missing_usage_marked_unknown(self):
        def transport(url, headers, body, timeout):
            payload = {"choices": [{"message": {"content": json.dumps(
                {"summary": "s", "findings": []})}}], "model": "openai/gpt-oss-20b"}
            return (200, {}, json.dumps(payload).encode())
        p = GroqProvider(transport=transport, api_key="k")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        req = CompletionRequest(prompt="hello")
        resp = provider_backed_complete(reg, "groq", req)
        self.assertFalse(resp.usage_known)
        self.assertEqual(resp.prompt_tokens, 0)
        self.assertEqual(resp.completion_tokens, 0)

    def test_malformed_usage_marked_unknown(self):
        def transport(url, headers, body, timeout):
            payload = {"choices": [{"message": {"content": json.dumps(
                {"summary": "s", "findings": []})}}],
                "usage": {"prompt_tokens": "x", "completion_tokens": 5},
                "model": "openai/gpt-oss-20b"}
            return (200, {}, json.dumps(payload).encode())
        p = GroqProvider(transport=transport, api_key="k")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        req = CompletionRequest(prompt="hello")
        resp = provider_backed_complete(reg, "groq", req)
        self.assertFalse(resp.usage_known)

    def test_budget_exhaustion(self):
        def transport(url, headers, body, timeout):
            return (200, {}, json.dumps(_ok_payload()).encode())
        p = GroqProvider(transport=transport, api_key="k")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        budget = UsageBudget(max_cost_usd=0.0, max_tokens=1)
        req = CompletionRequest(prompt="hello world")
        with self.assertRaises(BudgetExceededError):
            provider_backed_complete(reg, "groq", req, budget=budget)

    def test_reservation_released_on_confirmed_failure(self):
        def transport(url, headers, body, timeout):
            return (400, {}, b'{"error":"bad"}')
        p = GroqProvider(transport=transport, api_key="k", max_retries=0)
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        cfg.max_retries = 0
        reg.register(p, cfg)
        budget = UsageBudget(max_cost_usd=10.0, max_tokens=1000)
        before = budget.spent_tokens
        req = CompletionRequest(prompt="hello")
        with self.assertRaises(ProviderError):
            provider_backed_complete(reg, "groq", req, budget=budget)
        self.assertEqual(budget.spent_tokens, before)

    def test_concurrent_reservations(self):
        def transport(url, headers, body, timeout):
            return (200, {}, json.dumps(_ok_payload()).encode())
        p = GroqProvider(transport=transport, api_key="k")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        budget = UsageBudget(max_cost_usd=100.0, max_tokens=20)
        successes = {"n": 0}
        errors = {"n": 0}
        lock = threading.Lock()

        def worker():
            try:
                provider_backed_complete(
                    reg, "groq", CompletionRequest(prompt="hi", max_tokens=1),
                    budget=budget)
                with lock:
                    successes["n"] += 1
            except BudgetExceededError:
                with lock:
                    errors["n"] += 1

        threads = [threading.Thread(target=worker) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertLessEqual(budget.spent_tokens, 20 + (2 + 1))
        self.assertGreater(errors["n"], 0)

    def test_usage_reconciliation(self):
        def transport(url, headers, body, timeout):
            payload = _ok_payload()
            payload["usage"] = {"prompt_tokens": 3, "completion_tokens": 2}
            return (200, {}, json.dumps(payload).encode())
        p = GroqProvider(transport=transport, api_key="k")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        budget = UsageBudget(max_cost_usd=10.0, max_tokens=1000)
        req = CompletionRequest(prompt="hello world")
        provider_backed_complete(reg, "groq", req, budget=budget)
        # actual tokens 3+2=5, not the estimate
        self.assertEqual(budget.spent_tokens, 5)

    def test_provider_specific_pricing(self):
        cost = CostEstimator.estimate("openai/gpt-oss-20b", 1_000_000, 1_000_000)
        self.assertAlmostEqual(cost, 0.40, places=2)
        self.assertEqual(GroqProvider.PRICING, (0.10, 0.30))

    def test_tenant_secret_isolation(self):
        a = TenantSecretManager(tenant_id="t1", provider_id="groq",
                                values={"K": "value-a"})
        b = TenantSecretManager(tenant_id="t2", provider_id="groq",
                                values={"K": "value-b"})
        self.assertEqual(a.get_secret("K"), "value-a")
        self.assertEqual(b.get_secret("K"), "value-b")
        # provider boundary
        c = TenantSecretManager(tenant_id="t1", provider_id="other",
                                values={"K": "value-c"})
        self.assertEqual(c.get_secret("K"), "value-c")
        self.assertNotEqual(a.get_secret("K"), c.get_secret("K"))

    def test_secret_not_in_audit_or_error(self):
        secret = "super-secret-value"
        sm = TenantSecretManager(tenant_id="t", provider_id="groq",
                                 values={"GROQ_API_KEY": secret})

        def transport(url, headers, body, timeout):
            raise RuntimeError("boom " + secret)

        p = GroqProvider(transport=transport, secret_manager=sm, tenant_id="t")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        audit = AuditLogger()
        req = CompletionRequest(prompt="hello")
        with self.assertRaises(ProviderError) as ctx:
            provider_backed_complete(reg, "groq", req, audit=audit)
        msg = str(ctx.exception)
        self.assertNotIn(secret, msg)
        for ev in audit.recent():
            self.assertNotIn(secret, str(ev))

    def test_redact_secrets(self):
        sm = TenantSecretManager(tenant_id="t", provider_id="groq",
                                 values={"GROQ_API_KEY": "secret123"})
        self.assertEqual(sm.redact("token secret123 leaked"),
                         "token [REDACTED] leaked")

    def test_invalid_structured_output_rejected(self):
        def transport(url, headers, body, timeout):
            payload = {"choices": [{"message": {"content": json.dumps(
                {"bad": 1})}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                "model": "openai/gpt-oss-20b"}
            return (200, {}, json.dumps(payload).encode())
        p = GroqProvider(transport=transport, api_key="k")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        adapter = ProviderBackedAdapter(reg, "groq")
        with self.assertRaises(ValidationError):
            adapter.execute({"role": "researcher", "objective": "x"})

    def test_bounded_retries(self):
        calls = {"n": 0}

        def transport(url, headers, body, timeout):
            calls["n"] += 1
            return (500, {}, b'{"error":"server"}')

        p = GroqProvider(transport=transport, api_key="k", max_retries=1)
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        cfg.max_retries = 1
        reg.register(p, cfg)
        req = CompletionRequest(prompt="hello")
        # 500 raises ProviderError (not retried by recovery for generic)
        with self.assertRaises(ProviderError):
            provider_backed_complete(reg, "groq", req)
        self.assertLessEqual(calls["n"], 2)

    def test_no_network_default_transport_unused(self):
        # socket guard: GroqProvider with transport does not touch socket.
        calls = {"n": 0}
        real_socket = socket.socket

        def guarded(*a, **k):
            calls["n"] += 1
            raise RuntimeError("network disabled")

        socket.socket = guarded  # type: ignore
        try:
            def transport(url, headers, body, timeout):
                return (200, {}, json.dumps(_ok_payload()).encode())
            p = GroqProvider(transport=transport, api_key="k")
            reg = self._reg(p)
            cfg = reg.get("groq")[1]
            cfg.enabled = True
            reg.register(p, cfg)
            req = CompletionRequest(prompt="hello")
            resp = provider_backed_complete(reg, "groq", req)
            self.assertIsNotNone(resp)
        finally:
            socket.socket = real_socket
        self.assertEqual(calls["n"], 0)

    def test_default_groq_provider_factory(self):
        p = default_groq_provider(transport=lambda *a, **k: (200, {}, b"{}"),
                                  api_key="k")
        self.assertEqual(p.model_id, "openai/gpt-oss-20b")

    def test_transport_dict_style(self):
        def transport(spec):
            return (200, {}, json.dumps(_ok_payload()).encode())
        p = GroqProvider(transport=transport, api_key="k")
        reg = self._reg(p)
        cfg = reg.get("groq")[1]
        cfg.enabled = True
        reg.register(p, cfg)
        req = CompletionRequest(prompt="hello")
        resp = provider_backed_complete(reg, "groq", req)
        self.assertIn("summary", resp.text)

    def test_tenant_secret_cross_provider_boundary(self):
        # same tenant, different provider: separate managers
        a = TenantSecretManager(tenant_id="t", provider_id="groq",
                                values={"K": "groq-secret"})
        b = TenantSecretManager(tenant_id="t", provider_id="other",
                                values={"K": "other-secret"})
        self.assertEqual(a.get_secret("K"), "groq-secret")
        self.assertEqual(b.get_secret("K"), "other-secret")
        self.assertNotEqual(a.get_secret("K"), b.get_secret("K"))


if __name__ == "__main__":
    unittest.main()
