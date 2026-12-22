"""Optional model-independent AI adapter interfaces."""

from .base import (
    ModelAdapter,
    ModelCapability,
    ModelError,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    validate_structured_output,
)
from .local import LocalModelAdapter, discover_models
from .mock import MockModelAdapter
from .registry import get_adapter, list_adapters, select_adapter

__all__ = [
    "ModelAdapter",
    "ModelCapability",
    "ModelError",
    "ModelMessage",
    "ModelRequest",
    "ModelResponse",
    "validate_structured_output",
    "LocalModelAdapter",
    "MockModelAdapter",
    "discover_models",
    "get_adapter",
    "list_adapters",
    "select_adapter",
]
