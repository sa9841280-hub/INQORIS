"""Provider-independent AI model adapter interfaces.

AI models are optional collaborators.  The core problem representation,
evidence tracking, validation and reproducibility work without any adapter.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


class ModelError(Exception):
    """Classified model adapter error."""

    CATEGORIES = (
        "config",
        "auth",
        "rate_limit",
        "timeout",
        "unavailable",
        "invalid_request",
        "invalid_response",
        "cancelled",
    )

    def __init__(self, message: str, category: str = "unavailable",
                 retryable: bool = False):
        if category not in self.CATEGORIES:
            category = "unavailable"
        self.category = category
        self.retryable = retryable
        super().__init__(message)


@dataclass
class ModelCapability:
    name: str
    available: bool = False
    reason: str = ""
    capabilities: List[str] = field(default_factory=list)
    model: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "available": self.available,
            "reason": self.reason,
            "capabilities": list(self.capabilities),
            "model": self.model,
        }


@dataclass
class ModelMessage:
    role: str
    content: str

    def to_dict(self) -> Dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass
class ModelRequest:
    messages: List[ModelMessage]
    model: Optional[str] = None
    max_tokens: Optional[int] = None
    temperature: float = 0.0
    timeout_seconds: float = 30.0
    response_format: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def validate(self) -> List[str]:
        errors: List[str] = []
        if not self.messages:
            errors.append("messages must not be empty")
        for index, msg in enumerate(self.messages):
            if msg.role not in ("system", "user", "assistant"):
                errors.append(f"message {index}: invalid role {msg.role!r}")
            if not isinstance(msg.content, str):
                errors.append(f"message {index}: content must be a string")
        if self.max_tokens is not None and self.max_tokens <= 0:
            errors.append("max_tokens must be positive")
        if self.timeout_seconds is None or self.timeout_seconds <= 0:
            errors.append("timeout_seconds must be positive")
        if not isinstance(self.temperature, (int, float)) or isinstance(self.temperature, bool):
            errors.append("temperature must be numeric")
        if self.response_format not in (None, "json"):
            errors.append("response_format must be None or 'json'")
        return errors


@dataclass
class ModelResponse:
    text: str
    model: str = ""
    provider: str = ""
    finish_reason: str = "stop"
    usage: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "model": self.model,
            "provider": self.provider,
            "finish_reason": self.finish_reason,
            "usage": dict(self.usage),
            "metadata": dict(self.metadata),
        }


class ModelAdapter(ABC):
    name: str = "base"

    @abstractmethod
    def capabilities(self) -> ModelCapability:
        ...

    @abstractmethod
    def complete(self, request: ModelRequest) -> ModelResponse:
        ...

    def is_available(self) -> bool:
        return self.capabilities().available

    def cancel(self) -> None:
        """Best-effort cancellation. Adapters that cannot cancel do nothing."""
        return None


def validate_structured_output(response: ModelResponse,
                               required_keys: List[str]) -> Dict[str, Any]:
    """Validate that a response is a JSON object with required keys.

    Returns ``{"valid": bool, "errors": [...], "data": dict | None}``.
    """
    import json

    errors: List[str] = []
    data: Any = None
    try:
        data = json.loads(response.text)
    except (TypeError, ValueError) as exc:
        errors.append("response is not valid JSON: " + str(exc))
    if data is not None and not isinstance(data, dict):
        errors.append("response JSON must be an object")
        data = None
    if isinstance(data, dict):
        for key in required_keys:
            if key not in data:
                errors.append("missing key: " + key)
    return {"valid": not errors, "errors": errors, "data": data}
