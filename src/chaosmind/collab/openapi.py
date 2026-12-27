"""Machine-readable description of the INQORIS HTTP API."""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional

from chaosmind import __version__


def _path_from_pattern(pattern: str) -> str:
    text = pattern
    if text.startswith("^"):
        text = text[1:]
    if text.endswith("$"):
        text = text[:-1]

    def repl(match: re.Match[str]) -> str:
        return "{" + match.group(1) + "}"

    text = re.sub(r"\(\?P<([^>]+)>[^)]*\)", repl, text)
    if text.startswith("/api/") or text == "/api":
        text = "/api/v1" + text[len("/api"):]
    return text


def _summary(handler: Callable) -> str:
    doc = getattr(handler, "__doc__", None)
    if doc:
        first = doc.strip().splitlines()[0].strip()
        if first:
            return first
    name = getattr(handler, "__name__", "handler")
    return name.replace("_", " ")


def build_openapi_document(api: Any = None, *, service: Any = None,
                          routes: Any = None) -> Dict[str, Any]:
    """Build an OpenAPI 3.0.3 document from the live route table."""
    if routes is None:
        if api is None:
            from .api import PlatformAPI
            from .service import PlatformService
            from .db import Database

            if service is None:
                service = PlatformService(db_path=":memory:")
            api = PlatformAPI(service)
        routes = getattr(api, "_routes", None)
        if service is None:
            service = getattr(api, "service", None)

    if routes is None:
        routes = []

    if service is not None:
        try:
            schema_version = service.db.schema_version()
        except Exception:
            schema_version = None
    else:
        schema_version = None

    paths: Dict[str, Dict[str, Any]] = {}
    for method, compiled, auth_mode, handler in routes:
        path = _path_from_pattern(getattr(compiled, "pattern", str(compiled)))
        operation: Dict[str, Any] = {
            "summary": _summary(handler),
            "responses": {
                "200": {"description": "Successful response"},
                "400": {"description": "Bad request"},
                "401": {"description": "Authentication required"},
                "403": {"description": "Forbidden"},
            },
        }
        if auth_mode != "none":
            operation["security"] = [{"bearerAuth": []}]
        paths.setdefault(path, {})[method.lower()] = operation

    document: Dict[str, Any] = {
        "openapi": "3.0.3",
        "info": {
            "title": "INQORIS API",
            "version": __version__,
            "x-schema-version": schema_version,
        },
        "paths": paths,
        "components": {
            "securitySchemes": {
                "bearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "session token",
                }
            }
        },
    }
    # Keep the conventional schema version key as well.
    document["info"]["schema_version"] = schema_version
    return document
