"""Public API versioning, error catalogue and OpenAPI generation.

The platform route table in ``api.py`` is the single source of truth. This
module adds a versioned prefix on top of it and generates an OpenAPI document
from the registered routes, so the specification cannot drift from the code.

Versioning rules:

* ``/api/...`` is the legacy, unversioned surface. It stays byte-compatible.
* ``/api/v1/...`` is the public, versioned surface. It resolves to the same
  handler and the same JSON body as the legacy path.
* An unknown version under ``/api/<version>/...`` is rejected with
  ``unsupported_api_version`` instead of silently falling through to a 404.

The OpenAPI document lists the routes that this build actually serves. It is
generated, not hand written, and it describes no route that the server does
not have.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Tuple

API_VERSION = "v1"
SUPPORTED_VERSIONS: Tuple[str, ...] = ("v1",)
LEGACY_PREFIX = "/api"
API_PREFIX = "/api/v1"
VERSION_HEADER = "X-Inqoris-API-Version"
VERSION_PATH_RE = re.compile(r"^/api/(?P<version>v[0-9]+)(?=/|$)")

# error code -> (HTTP status, short description)
ERROR_CATALOGUE: Dict[str, Tuple[int, str]] = {
    "validation_error": (400, "The request is not valid."),
    "unauthorized": (401, "Authentication is required or the session is "
                           "invalid."),
    "forbidden": (403, "The caller is authenticated but not permitted."),
    "not_found": (404, "The resource does not exist or is not visible to the "
                       "caller."),
    "unsupported_api_version": (404, "The requested API version is not "
                                     "served by this build."),
    "method_not_allowed": (405, "The path exists but not for this method."),
    "not_implemented": (501, "The route exists but this build does not serve "
                             "the operation."),
    "conflict": (409, "The request conflicts with current state."),
    "version_conflict": (409, "The resource version changed."),
    "payload_too_large": (413, "The request body is too large."),
    "agent_contract_error": (422, "The agent output breaks its contract."),
    "rate_limited": (429, "Too many requests."),
    "quota_exceeded": (429, "An organization quota was exceeded."),
    "signature_error": (400, "A manifest signature is invalid or missing."),
    "execution_error": (500, "An extension execution failed."),
    "internal_error": (500, "The server failed to handle the request."),
    "agent_adapter_error": (500, "The agent adapter failed."),
    "provider_unavailable": (503, "The provider transport is not configured "
                                  "or not reachable."),
}

# handler-name prefix produced by the route table
_HANDLER_PREFIX = "_h_"

# Routes inherited from earlier phases whose handler name has no service
# method behind it. They were found by inspecting the route table: calling one
# raised AttributeError and returned HTTP 500. They now answer 501 with a
# reason instead of pretending to work.
UNIMPLEMENTED_OPERATIONS: Dict[str, str] = {
    "add_evidence": ("Investigation evidence is recorded by the domain run. "
                     "No service method accepts manual investigation "
                     "evidence in this build."),
    "add_finding": ("Investigations report findings through synthesis. No "
                    "service method accepts a manual investigation finding "
                    "in this build."),
    "list_findings": ("Investigations expose results through the result and "
                      "orchestration endpoints. No service method lists "
                      "investigation findings in this build."),
}


class VersionResolution:
    """The result of resolving a raw request path against the version prefix."""

    __slots__ = ("path", "version", "versioned", "unsupported")

    def __init__(self, path: str, version: Optional[str], versioned: bool,
                 unsupported: bool = False):
        self.path = path
        self.version = version
        self.versioned = versioned
        self.unsupported = unsupported


def resolve_version_path(path: str) -> VersionResolution:
    """Map ``/api/v1/x`` to ``/api/x`` and report the requested version."""
    match = VERSION_PATH_RE.match(path or "")
    if match is None:
        return VersionResolution(path, None, False)
    version = match.group("version")
    rewritten = LEGACY_PREFIX + (path[match.end():] or "")
    if version not in SUPPORTED_VERSIONS:
        return VersionResolution(path, version, True, unsupported=True)
    return VersionResolution(rewritten, version, True)


def unsupported_version_error(version: Optional[str]) -> Dict[str, Any]:
    return {
        "error": {
            "code": "unsupported_api_version",
            "message": "API version %s is not served by this build" % version,
            "details": {"supported_versions": list(SUPPORTED_VERSIONS),
                        "current_version": API_VERSION},
        }
    }


def version_document() -> Dict[str, Any]:
    return {
        "api_version": API_VERSION,
        "supported_versions": list(SUPPORTED_VERSIONS),
        "versioned_prefix": API_PREFIX,
        "legacy_prefix": LEGACY_PREFIX,
        "version_header": VERSION_HEADER,
        "compatibility": ("Legacy /api paths stay served. /api/v1 paths use "
                          "the same handlers and the same JSON bodies."),
    }


def openapi_path(pattern: str) -> str:
    """Convert a compiled route pattern back to an OpenAPI path template."""
    path = pattern.lstrip("^").rstrip("$")
    path = re.sub(r"\(\?P<(?P<name>[A-Za-z_][A-Za-z0-9_]*)>\[\^/\]\+\)",
                  lambda m: "{" + m.group("name") + "}", path)
    if path.startswith(LEGACY_PREFIX):
        path = path[len(LEGACY_PREFIX):]
    return API_PREFIX + path


def _path_parameters(pattern: str) -> List[str]:
    return re.findall(r"\(\?P<([A-Za-z_][A-Za-z0-9_]*)>", pattern.lstrip("^"))


def openapi_document(api: Any) -> Dict[str, Any]:
    """Generate an OpenAPI 3.0.3 document from the live route table."""
    paths: Dict[str, Dict[str, Any]] = {}
    operation_ids: List[str] = []
    for (method, pattern, auth_mode, handler) in api._routes:  # noqa: SLF001
        path = openapi_path(pattern.pattern)
        params = _path_parameters(pattern.pattern)
        handler_name = getattr(handler, "__name__", "handler")
        if handler_name.startswith(_HANDLER_PREFIX):
            handler_name = handler_name[len(_HANDLER_PREFIX):]
        operation_id = method.lower() + "_" + handler_name
        if operation_id in operation_ids:
            suffix = 2
            while (operation_id + "_" + str(suffix)) in operation_ids:
                suffix += 1
            operation_id = operation_id + "_" + str(suffix)
        operation_ids.append(operation_id)
        tags = [segment for segment in path[len(API_PREFIX):].split("/")
                if segment and not segment.startswith("{")][:1] or ["root"]
        parameters = [{
            "name": name,
            "in": "path",
            "required": True,
            "schema": {"type": "string"},
        } for name in params]
        responses: Dict[str, Any] = {
            "2XX": {"description": "Success. The body is documented per "
                                   "resource envelope."},
        }
        for code, (status, description) in sorted(ERROR_CATALOGUE.items()):
            responses.setdefault(str(status), {
                "description": description,
                "content": {"application/json": {"schema": {
                    "$ref": "#/components/schemas/ErrorEnvelope"}}},
            })
        operation: Dict[str, Any] = {
            "operationId": operation_id,
            "tags": tags,
            "summary": "%s %s" % (method.upper(), path),
            "parameters": parameters,
            "responses": responses,
        }
        if auth_mode == "required":
            operation["security"] = [{"bearerAuth": []}]
        elif auth_mode == "optional":
            operation["security"] = [{}, {"bearerAuth": []}]
        if method in ("POST", "PATCH", "PUT"):
            operation["requestBody"] = {
                "required": False,
                "content": {"application/json": {"schema": {
                    "type": "object",
                    "description": ("Request fields are passed to the service "
                                    "layer. See the developer guide for the "
                                    "fields of each operation."),
                }}},
            }
        paths.setdefault(path, {})[method.lower()] = operation
    document = {
        "openapi": "3.0.3",
        "info": {
            "title": "INQORIS Public API",
            "version": API_VERSION,
            "description": ("Generated from the served route table. Every path "
                            "here is handled by this build."),
        },
        "servers": [{"url": "/"}],
        "tags": [],
        "paths": {key: paths[key] for key in sorted(paths)},
        "components": {
            "securitySchemes": {
                "bearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "description": ("Session token from POST /api/v1/auth/login "
                                    "or /api/v1/auth/register."),
                },
            },
            "schemas": {
                "ErrorEnvelope": {
                    "type": "object",
                    "required": ["error"],
                    "properties": {
                        "error": {
                            "type": "object",
                            "required": ["code", "message"],
                            "properties": {
                                "code": {"type": "string",
                                         "enum": sorted(ERROR_CATALOGUE)},
                                "message": {"type": "string"},
                                "details": {"type": "object"},
                            },
                        },
                    },
                },
            },
        },
    }
    tag_names = sorted({tag for item in document["paths"].values()
                        for op in item.values() for tag in op["tags"]})
    document["tags"] = [{"name": name} for name in tag_names]
    return document


def openapi_digest(document: Dict[str, Any]) -> str:
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
