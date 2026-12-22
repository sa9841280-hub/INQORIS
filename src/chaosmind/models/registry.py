"""Model adapter registry and selection."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from .base import ModelAdapter, ModelCapability
from .local import LocalModelAdapter, discover_models
from .mock import MockModelAdapter

REGISTRY: Dict[str, Callable[[], ModelAdapter]] = {
    "local": LocalModelAdapter,
    "mock": MockModelAdapter,
}

DESCRIPTIONS = {
    "local": "Local OpenAI-compatible HTTP endpoint (requires CHAOSMIND_LOCAL_MODEL_URL).",
    "mock": "Deterministic mock adapter for tests only.",
}


def list_adapters() -> List[Dict[str, Any]]:
    rows = []
    for name in sorted(REGISTRY):
        try:
            adapter = REGISTRY[name]()
        except Exception as exc:  # defensive: broken adapter must not break listing
            rows.append({"name": name, "description": DESCRIPTIONS.get(name, ""),
                         "available": False, "reason": str(exc)})
            continue
        cap = adapter.capabilities()
        rows.append({
            "name": name,
            "description": DESCRIPTIONS.get(name, ""),
            "available": cap.available,
            "reason": cap.reason,
            "model": cap.model,
            "capabilities": list(cap.capabilities),
            "mock": isinstance(adapter, MockModelAdapter),
        })
    return rows


def get_adapter(name: str) -> ModelAdapter:
    if name not in REGISTRY:
        raise ValueError(f"unknown model adapter {name!r}; known: {sorted(REGISTRY)}")
    return REGISTRY[name]()


def select_adapter(name: Optional[str] = None) -> Optional[ModelAdapter]:
    """Return an available adapter, or None. Never raises for unavailability."""
    if name is None:
        name = "local"
    try:
        adapter = get_adapter(name)
    except ValueError:
        return None
    if adapter.is_available():
        return adapter
    return None


__all__ = [
    "REGISTRY",
    "DESCRIPTIONS",
    "list_adapters",
    "get_adapter",
    "select_adapter",
    "discover_models",
]
