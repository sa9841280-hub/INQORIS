"""Deterministic mock model adapter for tests only.

This adapter is never reported as a real AI provider.
"""

from __future__ import annotations

from typing import List, Optional

from .base import ModelAdapter, ModelCapability, ModelError, ModelRequest, ModelResponse


class MockModelAdapter(ModelAdapter):
    name = "mock"

    def __init__(self, responses: Optional[List[str]] = None,
                 available: bool = True, fail: Optional[str] = None):
        self._responses = list(responses or [])
        self._available = available
        self._fail = fail
        self.calls: List[ModelRequest] = []

    def capabilities(self) -> ModelCapability:
        reason = "" if self._available else "mock adapter disabled"
        return ModelCapability(
            name=self.name,
            available=self._available,
            reason=reason,
            capabilities=["chat", "structured_output"],
            model="mock-deterministic",
        )

    def complete(self, request: ModelRequest) -> ModelResponse:
        errors = request.validate()
        if errors:
            raise ModelError("; ".join(errors), category="invalid_request")
        if self._fail:
            raise ModelError(self._fail, category="unavailable")
        self.calls.append(request)
        if self._responses:
            text = self._responses.pop(0)
        else:
            text = "mock response"
        return ModelResponse(
            text=text,
            model="mock-deterministic",
            provider=self.name,
            finish_reason="stop",
            usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            metadata={"mock": True},
        )
