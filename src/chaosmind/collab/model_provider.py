"""Provider-independent model interface for Phase 19.

No live provider call is made by this module. The default provider is a
deterministic mock.
"""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .errors import PlatformError, ValidationError


class ProviderError(PlatformError):
    status = 503
    code = "provider_error"


class ProviderTimeoutError(ProviderError):
    code = "provider_timeout"


class ProviderRateLimitError(ProviderError):
    code = "provider_rate_limited"


class ProviderAuthError(ProviderError):
    code = "provider_auth_error"


class BudgetExceededError(PlatformError):
    status = 429
    code = "budget_exceeded"


@dataclass
class ProviderCapability:
    streaming: bool = False
    json_mode: bool = True
    tool_calling: bool = False
    max_context_tokens: int = 8192


@dataclass
class ProviderConfig:
    provider_id: str
    enabled: bool = False
    model_id: str = ""
    base_url: Optional[str] = None
    timeout_seconds: int = 30
    max_retries: int = 2
    rate_limit_per_minute: int = 60
    capabilities: ProviderCapability = field(default_factory=ProviderCapability)


@dataclass
class CompletionRequest:
    prompt: str
    system: Optional[str] = None
    max_tokens: int = 512
    temperature: float = 0.0
    response_format: str = "json"
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CompletionResponse:
    text: str
    model_id: str
    provider_id: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TokenUsage:
    provider_id: str
    model_id: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float


class SecretManager(ABC):
    @abstractmethod
    def get_secret(self, name: str) -> Optional[str]:
        raise NotImplementedError

    @abstractmethod
    def has_secret(self, name: str) -> bool:
        raise NotImplementedError


class InMemorySecretManager(SecretManager):
    def __init__(self, values: Optional[Dict[str, str]] = None) -> None:
        self._values = dict(values or {})

    def get_secret(self, name: str) -> Optional[str]:
        return self._values.get(name)

    def has_secret(self, name: str) -> bool:
        return name in self._values


class ModelProvider(ABC):
    provider_id: str = "base"

    @abstractmethod
    def capabilities(self) -> ProviderCapability:
        raise NotImplementedError

    @abstractmethod
    def complete(self, request: CompletionRequest,
                 config: ProviderConfig) -> CompletionResponse:
        raise NotImplementedError

    def health(self) -> Dict[str, Any]:
        return {"provider": self.provider_id, "available": True}


class MockProvider(ModelProvider):
    provider_id = "mock"

    def __init__(self, fixed_output: Optional[Dict[str, Any]] = None) -> None:
        self.fixed_output = fixed_output or {
            "summary": "mock summary",
            "findings": [],
        }

    def capabilities(self) -> ProviderCapability:
        return ProviderCapability(
            streaming=False, json_mode=True, tool_calling=False,
            max_context_tokens=4096)

    def complete(self, request: CompletionRequest,
                 config: ProviderConfig) -> CompletionResponse:
        text = json.dumps(self.fixed_output, sort_keys=True)
        return CompletionResponse(
            text=text, model_id=config.model_id or "mock-model",
            provider_id=self.provider_id,
            prompt_tokens=max(1, len(request.prompt) // 4),
            completion_tokens=max(1, len(text) // 4),
            latency_ms=1, raw={"mock": True})


class ModelRegistry:
    def __init__(self) -> None:
        self._providers: Dict[str, ModelProvider] = {}
        self._configs: Dict[str, ProviderConfig] = {}

    def register(self, provider: ModelProvider,
                 config: ProviderConfig) -> None:
        self._providers[provider.provider_id] = provider
        self._configs[provider.provider_id] = config

    def get(self, provider_id: str) -> Tuple[ModelProvider, ProviderConfig]:
        if provider_id not in self._providers:
            raise ProviderError("unknown provider: %s" % provider_id)
        return self._providers[provider_id], self._configs[provider_id]

    def list_providers(self) -> List[str]:
        return sorted(self._providers.keys())

    def enabled_providers(self) -> List[str]:
        return [pid for pid, cfg in self._configs.items() if cfg.enabled]


class CostEstimator:
    # Prices in USD per 1M tokens (input, output). Mock values for design.
    PRICE_TABLE: Dict[str, Tuple[float, float]] = {
        "openai/gpt-oss-20b": (0.10, 0.30),
    }

    @classmethod
    def estimate(cls, model_id: str, prompt_tokens: int,
                 completion_tokens: int) -> float:
        prices = cls.PRICE_TABLE.get(model_id, (1.0, 2.0))
        cost = (prompt_tokens / 1_000_000.0) * prices[0]
        cost += (completion_tokens / 1_000_000.0) * prices[1]
        return round(cost, 8)

    @classmethod
    def to_usage(cls, provider_id: str, model_id: str,
                 prompt_tokens: int, completion_tokens: int) -> TokenUsage:
        return TokenUsage(
            provider_id=provider_id, model_id=model_id,
            prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
            estimated_cost_usd=cls.estimate(model_id, prompt_tokens,
                                           completion_tokens))


class UsageBudget:
    def __init__(self, max_cost_usd: float = 1.0,
                 max_tokens: int = 100000) -> None:
        self.max_cost_usd = max_cost_usd
        self.max_tokens = max_tokens
        self.spent_cost_usd = 0.0
        self.spent_tokens = 0

    def check(self, usage: TokenUsage) -> None:
        if self.spent_cost_usd + usage.estimated_cost_usd > self.max_cost_usd:
            raise BudgetExceededError("cost budget exceeded")
        if self.spent_tokens + usage.prompt_tokens + usage.completion_tokens > self.max_tokens:
            raise BudgetExceededError("token budget exceeded")

    def record(self, usage: TokenUsage) -> None:
        self.spent_cost_usd += usage.estimated_cost_usd
        self.spent_tokens += usage.prompt_tokens + usage.completion_tokens


class StructuredOutputValidator:
    @staticmethod
    def parse_json(text: str) -> Any:
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValidationError("provider output is not valid JSON") from exc

    @staticmethod
    def require_keys(obj: Any, keys: List[str]) -> None:
        if not isinstance(obj, dict):
            raise ValidationError("provider output must be an object")
        for key in keys:
            if key not in obj:
                raise ValidationError("provider output missing key: %s" % key)


class AuditLogger:
    def __init__(self) -> None:
        self.events: List[Dict[str, Any]] = []

    def log(self, event: str, **fields: Any) -> None:
        self.events.append({"event": event, "ts": time.time(), **fields})

    def recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        return self.events[-limit:]


class ProviderRecovery:
    def __init__(self, max_retries: int = 2,
                 base_delay: float = 0.0) -> None:
        self.max_retries = max_retries
        self.base_delay = base_delay

    def run(self, func: Any, *args: Any, **kwargs: Any) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                return func(*args, **kwargs)
            except (ProviderTimeoutError, ProviderRateLimitError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(self.base_delay)
                    continue
                raise
            except ProviderError:
                raise
        if last_exc is not None:
            raise last_exc
        raise ProviderError("provider call failed")


def provider_backed_complete(registry: ModelRegistry, provider_id: str,
                            request: CompletionRequest,
                            budget: Optional[UsageBudget] = None,
                            audit: Optional[AuditLogger] = None) -> CompletionResponse:
    provider, config = registry.get(provider_id)
    if not config.enabled and provider_id != "mock":
        raise ProviderError("provider is disabled: %s" % provider_id)
    recovery = ProviderRecovery(max_retries=config.max_retries)
    def _call():
        return provider.complete(request, config)
    response = recovery.run(_call)
    usage = CostEstimator.to_usage(
        response.provider_id, response.model_id,
        response.prompt_tokens, response.completion_tokens)
    if budget is not None:
        budget.check(usage)
        budget.record(usage)
    if audit is not None:
        audit.log("provider.complete", provider_id=provider_id,
                  model_id=response.model_id,
                  prompt_tokens=response.prompt_tokens,
                  completion_tokens=response.completion_tokens,
                  estimated_cost_usd=usage.estimated_cost_usd)
    return response


# Proposed Groq configuration (disabled by default).
def default_groq_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="groq",
        enabled=False,
        model_id="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        timeout_seconds=30,
        max_retries=2,
        rate_limit_per_minute=60,
        capabilities=ProviderCapability(
            streaming=True, json_mode=True, tool_calling=True,
            max_context_tokens=8192),
    )


from .agent_adapters import AgentAdapter, ProviderUnavailableError


class ProviderBackedAdapter(AgentAdapter):
    adapter_id = "provider_backed"
    adapter_version = "1"
    provider = "provider"
    deterministic = False
    roles = ("researcher", "analyst", "experimenter", "critic", "synthesizer")

    def __init__(self, registry: ModelRegistry, provider_id: str = "mock",
                 budget: Optional[UsageBudget] = None,
                 audit: Optional[AuditLogger] = None) -> None:
        self.registry = registry
        self.provider_id = provider_id
        self.budget = budget
        self.audit = audit

    @property
    def model_id(self) -> Optional[str]:
        try:
            _, cfg = self.registry.get(self.provider_id)
            return cfg.model_id
        except Exception:  # noqa: BLE001
            return None

    def capabilities(self) -> Dict[str, Any]:
        try:
            provider, cfg = self.registry.get(self.provider_id)
            caps = provider.capabilities()
            return {
                "streaming": caps.streaming,
                "json_mode": caps.json_mode,
                "tool_calling": caps.tool_calling,
                "max_context_tokens": caps.max_context_tokens,
                "provider": self.provider_id,
                "enabled": cfg.enabled or self.provider_id == "mock",
            }
        except Exception:  # noqa: BLE001
            return {"provider": self.provider_id, "enabled": False}

    def available(self) -> bool:
        try:
            provider, cfg = self.registry.get(self.provider_id)
            return cfg.enabled or self.provider_id == "mock"
        except Exception:  # noqa: BLE001
            return False

    def execute(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        if not self.available():
            raise ProviderUnavailableError(
                "provider is not available: %s" % self.provider_id)
        request = CompletionRequest(
            prompt=__import__("json").dumps(brief, sort_keys=True),
            system="You are a research assistant. Return JSON.",
            response_format="json",
        )
        response = provider_backed_complete(
            self.registry, self.provider_id, request, self.budget, self.audit)
        parsed = StructuredOutputValidator.parse_json(response.text)
        StructuredOutputValidator.require_keys(
            parsed, ["summary", "findings"])
        return {
            "role": brief.get("role", "researcher"),
            "summary": parsed.get("summary", ""),
            "findings": parsed.get("findings", []),
            "evidence_refs": parsed.get("evidence_refs", []),
            "questions": parsed.get("questions", []),
            "challenges": parsed.get("challenges", []),
            "uncertainty": parsed.get("uncertainty", {}),
            "adapter_id": self.adapter_id,
            "provider": self.provider_id,
            "model_id": response.model_id,
        }
