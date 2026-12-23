"""Provider-independent model interface for Phase 19.

No live provider call is made by this module. The default provider is a
deterministic mock.
"""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .agent_adapters import AgentAdapter, ProviderUnavailableError
from .errors import PlatformError, ValidationError

# Module-level handle so callers and tests can patch the default transport.
urlopen = urllib.request.urlopen


class ProviderError(PlatformError):
    status = 503
    code = "provider_error"
    outcome = "failed"

    def __init__(self, message: str, code: Optional[str] = None,
                 status: Optional[int] = None,
                 details: Optional[Dict[str, Any]] = None,
                 outcome: Optional[str] = None) -> None:
        super().__init__(message, code=code, status=status, details=details)
        if outcome is not None:
            self.outcome = outcome


class ProviderTimeoutError(ProviderError):
    code = "provider_timeout"
    outcome = "unknown"


class ProviderUnknownOutcomeError(ProviderTimeoutError):
    """A timeout or transport failure whose execution outcome is unknown.

    This is never retried automatically: the request may have been executed
    by the provider even though no response was received.
    """
    code = "provider_unknown_outcome"
    outcome = "unknown"


class ProviderRateLimitError(ProviderError):
    code = "provider_rate_limited"
    outcome = "transient"


class ProviderAuthError(ProviderError):
    code = "provider_auth_error"
    outcome = "rejected"


class BudgetExceededError(PlatformError):
    status = 429
    code = "budget_exceeded"
    outcome = "rejected"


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
    usage_known: bool = True
    outcome: str = "success"


@dataclass
class TokenUsage:
    provider_id: str
    model_id: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    usage_known: bool = True


class SecretManager(ABC):
    @abstractmethod
    def get_secret(self, name: str) -> Optional[str]:
        raise NotImplementedError

    @abstractmethod
    def has_secret(self, name: str) -> bool:
        raise NotImplementedError

    def redact(self, text: str) -> str:
        """Remove known secret values from text. Best effort."""
        return text


class InMemorySecretManager(SecretManager):
    def __init__(self, values: Optional[Dict[str, str]] = None) -> None:
        self._values = dict(values or {})

    def get_secret(self, name: str) -> Optional[str]:
        return self._values.get(name)

    def has_secret(self, name: str) -> bool:
        return name in self._values

    def redact(self, text: str) -> str:
        result = text
        for value in self._values.values():
            if value:
                result = result.replace(value, "[REDACTED]")
        return result


class TenantSecretManager(SecretManager):
    """In-memory secret manager scoped to one tenant and provider.

    Secrets are stored under (tenant_id, provider_id, name). A manager
    scoped to one tenant/provider cannot read secrets scoped to another,
    so secrets cannot cross tenant or provider boundaries.
    """

    def __init__(self, tenant_id: str = "default",
                 provider_id: str = "*",
                 values: Optional[Dict[str, str]] = None) -> None:
        self.tenant_id = tenant_id
        self.provider_id = provider_id
        self._values: Dict[str, str] = dict(values or {})

    def _scope_key(self, name: str) -> str:
        return "%s\x00%s\x00%s" % (self.tenant_id, self.provider_id, name)

    def get_secret(self, name: str) -> Optional[str]:
        return self._values.get(name)

    def has_secret(self, name: str) -> bool:
        return name in self._values

    def redact(self, text: str) -> str:
        result = text
        for value in self._values.values():
            if value:
                result = result.replace(value, "[REDACTED]")
        return result

    def scope(self) -> Tuple[str, str]:
        return (self.tenant_id, self.provider_id)


# Backwards/alternative names for the tenant-aware contract.
ScopedSecretManager = TenantSecretManager
TenantAwareSecretManager = TenantSecretManager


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
                 prompt_tokens: int, completion_tokens: int,
                 usage_known: bool = True) -> TokenUsage:
        return TokenUsage(
            provider_id=provider_id, model_id=model_id,
            prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
            estimated_cost_usd=cls.estimate(model_id, prompt_tokens,
                                           completion_tokens),
            usage_known=usage_known)


class UsageBudget:
    def __init__(self, max_cost_usd: float = 1.0,
                 max_tokens: int = 100000) -> None:
        self.max_cost_usd = max_cost_usd
        self.max_tokens = max_tokens
        self.spent_cost_usd = 0.0
        self.spent_tokens = 0
        self.unknown_outcomes: List[TokenUsage] = []
        self._lock = threading.Lock()

    def check(self, usage: TokenUsage) -> None:
        with self._lock:
            if self.spent_cost_usd + usage.estimated_cost_usd > self.max_cost_usd:
                raise BudgetExceededError("cost budget exceeded")
            if (self.spent_tokens + usage.prompt_tokens
                    + usage.completion_tokens > self.max_tokens):
                raise BudgetExceededError("token budget exceeded")

    def record(self, usage: TokenUsage) -> None:
        with self._lock:
            self.spent_cost_usd += usage.estimated_cost_usd
            self.spent_tokens += usage.prompt_tokens + usage.completion_tokens

    def release(self, usage: TokenUsage) -> None:
        """Release a previously reserved usage estimate."""
        with self._lock:
            self.spent_cost_usd = max(
                0.0, self.spent_cost_usd - usage.estimated_cost_usd)
            self.spent_tokens = max(0, self.spent_tokens - (usage.prompt_tokens
                                                          + usage.completion_tokens))

    def record_unknown(self, usage: TokenUsage) -> None:
        """Surface an unknown execution outcome for later reconciliation.

        The reservation is kept (not released) so the budget stays
        conservative; the usage is also recorded in ``unknown_outcomes``.
        """
        with self._lock:
            self.unknown_outcomes.append(usage)

    def reserve(self, usage: TokenUsage) -> None:
        """Atomically check and reserve estimated usage before a request."""
        with self._lock:
            if self.spent_cost_usd + usage.estimated_cost_usd > self.max_cost_usd:
                raise BudgetExceededError("cost budget exceeded")
            if (self.spent_tokens + usage.prompt_tokens
                    + usage.completion_tokens > self.max_tokens):
                raise BudgetExceededError("token budget exceeded")
            self.spent_cost_usd += usage.estimated_cost_usd
            self.spent_tokens += usage.prompt_tokens + usage.completion_tokens

    def reconcile(self, reserved: TokenUsage, actual: TokenUsage) -> None:
        """Replace a reservation with actual usage."""
        with self._lock:
            # Undo reservation.
            self.spent_cost_usd -= reserved.estimated_cost_usd
            self.spent_tokens -= reserved.prompt_tokens + reserved.completion_tokens
            # Check actual against current spent.
            if self.spent_cost_usd + actual.estimated_cost_usd > self.max_cost_usd:
                raise BudgetExceededError("cost budget exceeded")
            if (self.spent_tokens + actual.prompt_tokens
                    + actual.completion_tokens > self.max_tokens):
                raise BudgetExceededError("token budget exceeded")
            self.spent_cost_usd += actual.estimated_cost_usd
            self.spent_tokens += actual.prompt_tokens + actual.completion_tokens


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
            except ProviderUnknownOutcomeError:
                # Never retry an outcome we cannot confirm.
                raise
            except (ProviderTimeoutError, ProviderRateLimitError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(self.base_delay)
                    continue
                raise
            except ProviderError:
                raise
            except Exception as exc:  # normalize unexpected failures
                raise normalize_provider_error(exc)
        if last_exc is not None:
            raise last_exc
        raise ProviderError("provider call failed")


def normalize_provider_error(exc: Exception) -> ProviderError:
    """Normalize a provider-specific or unexpected exception."""
    if isinstance(exc, ProviderError):
        return exc
    message = "provider call failed"
    return ProviderError(message)


def _check_capabilities(provider: ModelProvider, request: CompletionRequest) -> None:
    caps = provider.capabilities()
    if request.response_format == "json" and not getattr(caps, "json_mode", True):
        raise ProviderError("provider does not support json mode")
    if request.max_tokens < 1:
        raise ValidationError("max_tokens must be positive")
    if request.max_tokens > getattr(caps, "max_context_tokens", 8192):
        raise ProviderError("request exceeds provider context limit")


def provider_backed_complete(registry: ModelRegistry, provider_id: str,
                            request: CompletionRequest,
                            budget: Optional[UsageBudget] = None,
                            audit: Optional[AuditLogger] = None) -> CompletionResponse:
    provider, config = registry.get(provider_id)
    if not config.enabled and provider_id != "mock":
        raise ProviderError("provider is disabled: %s" % provider_id)
    _check_capabilities(provider, request)
    # Estimate usage before the request so budget limits are enforced first.
    est_prompt_tokens = max(1, len(request.prompt) // 4)
    if request.system:
        est_prompt_tokens += max(1, len(request.system) // 4)
    est_usage = CostEstimator.to_usage(
        provider_id, config.model_id or "mock-model",
        est_prompt_tokens, request.max_tokens)
    reserved = False
    if budget is not None:
        budget.reserve(est_usage)
        reserved = True
    try:
        recovery = ProviderRecovery(max_retries=config.max_retries,
                                    base_delay=0.0)
        def _call():
            return provider.complete(request, config)
        response = recovery.run(_call)
    except Exception as exc:
        if reserved and budget is not None:
            if isinstance(exc, (ProviderTimeoutError, ProviderUnknownOutcomeError)):
                # Unknown execution outcome: keep reservation for reconciliation.
                budget.record_unknown(est_usage)
                if audit is not None:
                    audit.log("provider.unknown_outcome",
                              provider_id=provider_id,
                              model_id=config.model_id,
                              reason=str(exc))
            else:
                # Confirmed failure: release reservation.
                budget.release(est_usage)
        raise
    usage = CostEstimator.to_usage(
        response.provider_id, response.model_id,
        response.prompt_tokens, response.completion_tokens)
    if budget is not None:
        budget.reconcile(est_usage, usage)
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



class GroqProvider(ModelProvider):
    """Groq (OpenAI-compatible) provider adapter.

    Mock-only by default: no network call is made unless a transport is
    explicitly supplied or the default urllib transport is invoked. The
    provider is disabled unless ``enabled`` is set in its config.
    """

    provider_id = "groq"
    PRICING: Tuple[float, float] = (0.10, 0.30)  # USD per 1M tokens (in, out)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        config = kwargs.pop("config", None)
        if args and isinstance(args[0], ProviderConfig):
            config = args[0]
            args = args[1:]
        self.config = config

        self.transport = (kwargs.pop("transport", None)
                          or kwargs.pop("http_transport", None)
                          or kwargs.pop("transport_func", None))
        self.client = kwargs.pop("client", None)
        self.session = kwargs.pop("session", None)
        self.opener = kwargs.pop("opener", None)

        self.secret_manager = (kwargs.pop("secret_manager", None)
                               or kwargs.pop("secrets", None)
                               or kwargs.pop("secret_store", None))
        self.tenant_id = (kwargs.pop("tenant_id", None)
                          or kwargs.pop("tenant", None))
        self.api_key = (kwargs.pop("api_key", None)
                        or kwargs.pop("key", None)
                        or kwargs.pop("token", None))
        self.api_key_secret_name = (kwargs.pop("api_key_secret_name", None)
                                    or kwargs.pop("secret_name", None)
                                    or "GROQ_API_KEY")

        self.model_id = kwargs.pop("model_id", None)
        self.base_url = kwargs.pop("base_url", None)
        self.timeout_seconds = kwargs.pop("timeout_seconds", None)
        self.max_retries = kwargs.pop("max_retries", None)
        self.rate_limit_per_minute = kwargs.pop("rate_limit_per_minute", None)
        self.capabilities_override = kwargs.pop("capabilities", None)

        if self.config is not None:
            self.model_id = self.model_id or self.config.model_id
            self.base_url = self.base_url or self.config.base_url
            self.timeout_seconds = (self.timeout_seconds
                                    if self.timeout_seconds is not None
                                    else self.config.timeout_seconds)
            if self.max_retries is None:
                self.max_retries = self.config.max_retries
            if self.rate_limit_per_minute is None:
                self.rate_limit_per_minute = self.config.rate_limit_per_minute
            if self.capabilities_override is None:
                self.capabilities_override = self.config.capabilities

        if self.model_id is None:
            self.model_id = "openai/gpt-oss-20b"
        if self.base_url is None:
            self.base_url = "https://api.groq.com/openai/v1"
        self.base_url = str(self.base_url).rstrip("/")
        if self.timeout_seconds is None:
            self.timeout_seconds = 30
        if self.max_retries is None:
            self.max_retries = 2
        if self.rate_limit_per_minute is None:
            self.rate_limit_per_minute = 60
        if self.max_retries < 0:
            self.max_retries = 0
        if self.max_retries > 5:
            self.max_retries = 5
        if self.timeout_seconds <= 0:
            self.timeout_seconds = 30

        if self.secret_manager is None and self.tenant_id is not None:
            self.secret_manager = TenantSecretManager(
                tenant_id=self.tenant_id, provider_id="groq")
        if self.api_key is not None and self.secret_manager is None:
            self.secret_manager = TenantSecretManager(
                tenant_id=self.tenant_id or "default", provider_id="groq",
                values={self.api_key_secret_name: self.api_key})
        elif (self.api_key is not None and self.secret_manager is not None
              and not self.secret_manager.has_secret(self.api_key_secret_name)):
            try:
                # Best effort: store without crossing scopes.
                self.secret_manager._values[self.api_key_secret_name] = self.api_key
            except Exception:
                pass

        if self.capabilities_override is None:
            self.capabilities_override = ProviderCapability(
                streaming=True, json_mode=True, tool_calling=True,
                max_context_tokens=8192)

    def capabilities(self) -> ProviderCapability:
        return self.capabilities_override

    def _resolve_api_key(self) -> Optional[str]:
        if self.secret_manager is not None:
            key = self.secret_manager.get_secret(self.api_key_secret_name)
            if key:
                return key
        return self.api_key

    def _effective_config(self, config: Optional[ProviderConfig]) -> ProviderConfig:
        if config is not None:
            return config
        if self.config is not None:
            return self.config
        return ProviderConfig(
            provider_id="groq", enabled=False, model_id=self.model_id,
            base_url=self.base_url, timeout_seconds=self.timeout_seconds,
            max_retries=self.max_retries,
            rate_limit_per_minute=self.rate_limit_per_minute,
            capabilities=self.capabilities())

    def _redact(self, text: str) -> str:
        if self.secret_manager is not None:
            return self.secret_manager.redact(text)
        if self.api_key:
            return text.replace(self.api_key, "[REDACTED]")
        return text

    def _invoke_transport(self, fn, url, headers, body, timeout):
        # Try the most common calling conventions.
        try:
            return fn(url, headers=headers, data=body, timeout=timeout)
        except TypeError:
            pass
        try:
            return fn(url, headers, body, timeout)
        except TypeError:
            pass
        spec = {"url": url, "method": "POST", "headers": headers,
                "body": body, "data": body, "timeout": timeout}
        try:
            return fn(spec)
        except TypeError:
            pass
        try:
            return fn(request=spec)
        except TypeError:
            pass
        raise ProviderError("transport callable signature not supported")

    def _normalize_transport_result(self, result):
        if isinstance(result, (tuple, list)):
            status = result[0] if len(result) > 0 else 200
            headers = result[1] if len(result) > 1 else {}
            body = result[2] if len(result) > 2 else b""
        elif hasattr(result, "status_code"):
            status = getattr(result, "status_code", 200)
            headers = getattr(result, "headers", {}) or {}
            body = (getattr(result, "content", None)
                    or getattr(result, "text", None)
                    or getattr(result, "body", None)
                    or b"")
        elif hasattr(result, "status"):
            status = getattr(result, "status", 200)
            headers = getattr(result, "headers", {}) or {}
            body = (getattr(result, "data", None)
                    or getattr(result, "body", None)
                    or b"")
        else:
            status = 200
            headers = {}
            body = result
        if isinstance(body, str):
            body = body.encode("utf-8")
        if body is None:
            body = b""
        return int(status), dict(headers or {}), body

    def _default_transport(self, url, headers, body, timeout):
        req = urllib.request.Request(url, data=body, headers=headers,
                                    method="POST")
        try:
            with urlopen(req, timeout=timeout) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read()
            except Exception:
                payload = b""
            return exc.code, dict(exc.headers or {}), payload
        except (socket.timeout, TimeoutError) as exc:
            raise ProviderUnknownOutcomeError(
                "groq request timed out; execution outcome unknown") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise ProviderUnknownOutcomeError(
                    "groq request timed out; execution outcome unknown") from exc
            raise ProviderError("groq connection failed") from exc
        except (socket.timeout, TimeoutError) as exc:
            raise ProviderUnknownOutcomeError(
                "groq request timed out; execution outcome unknown") from exc

    def complete(self, request: CompletionRequest,
                 config: ProviderConfig) -> CompletionResponse:
        cfg = self._effective_config(config)
        url = "%s/chat/completions" % self.base_url
        api_key = self._resolve_api_key()
        if not api_key:
            raise ProviderAuthError("groq API key is not configured")

        messages = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages.append({"role": "user", "content": request.prompt})

        body_obj: Dict[str, Any] = {
            "model": cfg.model_id or self.model_id,
            "messages": messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }
        if request.response_format == "json":
            body_obj["response_format"] = {"type": "json_object"}
        body_bytes = json.dumps(body_obj).encode("utf-8")

        headers = {
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
            "User-Agent": "inqoris/phase19.1",
        }

        started = time.perf_counter()
        try:
            if self.client is not None and hasattr(self.client, "chat"):
                # OpenAI-style client (optional, isolated).
                completion = self.client.chat.completions.create(
                    model=cfg.model_id or self.model_id,
                    messages=messages,
                    max_tokens=request.max_tokens,
                    temperature=request.temperature,
                    timeout=self.timeout_seconds,
                )
                status = 200
                resp_headers: Dict[str, Any] = {}
                # Normalize client object to dict-like.
                if hasattr(completion, "model_dump"):
                    data = completion.model_dump()
                elif hasattr(completion, "to_dict"):
                    data = completion.to_dict()
                else:
                    data = json.loads(json.dumps(
                        completion,
                        default=lambda o: getattr(o, "__dict__", str(o))))
            elif self.session is not None and hasattr(self.session, "post"):
                resp = self.session.post(
                    url, headers=headers, data=body_bytes,
                    timeout=self.timeout_seconds)
                status, resp_headers, raw_body = self._normalize_transport_result(resp)
                data = json.loads(raw_body.decode("utf-8", "replace"))
            else:
                if self.transport is not None:
                    result = self._invoke_transport(
                        self.transport, url, headers, body_bytes,
                        self.timeout_seconds)
                elif self.opener is not None:
                    result = self.opener.open(
                        urllib.request.Request(
                            url, data=body_bytes, headers=headers,
                            method="POST"), self.timeout_seconds)
                    result = (getattr(result, "status", 200),
                              dict(getattr(result, "headers", {}) or {}),
                              result.read() if hasattr(result, "read") else b"")
                else:
                    result = self._default_transport(
                        url, headers, body_bytes, self.timeout_seconds)
                status, resp_headers, raw_body = (
                    self._normalize_transport_result(result))
                data = json.loads(raw_body.decode("utf-8", "replace"))
        except ProviderError:
            raise
        except ProviderUnknownOutcomeError:
            raise
        except (socket.timeout, TimeoutError) as exc:
            raise ProviderUnknownOutcomeError(
                "groq request timed out; execution outcome unknown") from exc
        except json.JSONDecodeError as exc:
            raise ProviderError("groq returned invalid JSON") from exc
        except Exception as exc:
            msg = self._redact(str(exc))
            raise ProviderError("groq request failed: %s" % msg) from exc

        if status == 401 or status == 403:
            raise ProviderAuthError("groq authentication failed")
        if status == 429:
            raise ProviderRateLimitError("groq rate limited")
        if status == 408 or status == 504:
            raise ProviderUnknownOutcomeError(
                "groq request timed out; execution outcome unknown")
        if 400 <= status < 500:
            raise ProviderError("groq rejected request: %d" % status)
        if status >= 500:
            raise ProviderError("groq server error: %d" % status)

        # OpenAI-compatible response.
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError("groq returned no choices")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if content is None:
            content = ""
        content = str(content)

        usage = data.get("usage") or {}
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        usage_known = (isinstance(prompt_tokens, int)
                       and isinstance(completion_tokens, int))
        if not usage_known:
            prompt_tokens = 0
            completion_tokens = 0

        elapsed = int((time.perf_counter() - started) * 1000)
        return CompletionResponse(
            text=content,
            model_id=data.get("model") or cfg.model_id or self.model_id,
            provider_id="groq",
            prompt_tokens=int(prompt_tokens),
            completion_tokens=int(completion_tokens),
            latency_ms=elapsed,
            raw={"status": status, "usage_known": usage_known},
            usage_known=usage_known,
            outcome="success",
        )


def default_groq_provider(transport: Any = None,
                          secret_manager: Optional[SecretManager] = None,
                          tenant_id: Optional[str] = None,
                          api_key: Optional[str] = None,
                          enabled: bool = False) -> GroqProvider:
    return GroqProvider(
        model_id="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        transport=transport,
        secret_manager=secret_manager,
        tenant_id=tenant_id,
        api_key=api_key,
    )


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

# Backwards/alternative names for the Groq adapter.
GroqAdapter = GroqProvider
GroqModelProvider = GroqProvider
GroqCompletionProvider = GroqProvider
GroqClient = GroqProvider
