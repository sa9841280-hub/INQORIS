"""The INQORIS Python SDK client.

The client talks to a running INQORIS server over its versioned public HTTP
API. It imports no platform module, opens no database and holds no secret
beyond the session token the caller gives it.

Example::

    from inqoris.sdk import InqorisClient

    client = InqorisClient("http://127.0.0.1:8000")
    client.login("devuser", "password123")
    project = client.create_project("Latency study")
"""

from __future__ import annotations

import json
import time
import urllib.parse
from typing import Any, Dict, Iterable, Iterator, List, Optional

from .errors import (  # noqa: F401 - re-exported for callers
    APIError,
    AuthenticationError,
    ConflictError,
    ForbiddenError,
    InqorisError,
    InqorisTimeout,
    NotFoundError,
    RateLimitError,
    ServerError,
    TransportError,
    ValidationError,
    error_for_response,
)
from .models import (
    Agent,
    EvidenceBundle,
    Extension,
    Investigation,
    Orchestration,
    Page,
    Project,
)
from .transport import HTTPTransport, Response

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_API_VERSION = "v1"
_RETRY_STATUSES = (429, 502, 503, 504)
_MAX_PAGE_SIZE = 100


class InqorisClient:
    """A synchronous client for the INQORIS public API."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL,
                 token: Optional[str] = None,
                 timeout: float = 30.0,
                 max_retries: int = 2,
                 retry_backoff: float = 0.5,
                 api_version: str = DEFAULT_API_VERSION,
                 transport: Any = None):
        if not base_url or not isinstance(base_url, str):
            raise ValueError("base_url is required, for example "
                             "http://127.0.0.1:8000")
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        if max_retries < 0:
            raise ValueError("max_retries must not be negative")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.retry_backoff = float(retry_backoff)
        self.api_version = api_version
        self.transport = transport or HTTPTransport()
        self.last_api_version: Optional[str] = None

    # ------------------------------------------------------------------
    # Lifecycle and plumbing
    # ------------------------------------------------------------------
    def __enter__(self) -> "InqorisClient":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    def close(self) -> None:
        """Drop the token. The client holds no open socket."""
        self.token = None

    def _url(self, path: str, params: Optional[Dict[str, Any]] = None) -> str:
        url = "%s/api/%s%s" % (self.base_url, self.api_version, path)
        clean = {key: value for key, value in (params or {}).items()
                 if value is not None}
        if clean:
            url = url + "?" + urllib.parse.urlencode(clean)
        return url

    def _send(self, method: str, url: str, headers: Dict[str, str],
              body: Optional[bytes]) -> Response:
        attempt = 0
        while True:
            try:
                response = self.transport.request(method, url, headers, body,
                                                  self.timeout)
            except (TransportError, InqorisTimeout):
                if attempt >= self.max_retries or method == "POST":
                    raise
                attempt += 1
                time.sleep(self.retry_backoff * (2 ** (attempt - 1)))
                continue
            self.last_api_version = response.api_version
            if (response.status in _RETRY_STATUSES
                    and attempt < self.max_retries):
                attempt += 1
                time.sleep(self.retry_backoff * (2 ** (attempt - 1)))
                continue
            return response

    def request(self, method: str, path: str,
                body: Optional[Dict[str, Any]] = None,
                params: Optional[Dict[str, Any]] = None,
                auth: bool = True) -> Any:
        """Send one request and return the decoded JSON body.

        Raises a subclass of ``InqorisError`` for a transport failure or an
        error reply. No error is silently turned into an empty result.
        """
        headers: Dict[str, str] = {"Accept": "application/json"}
        payload: Optional[bytes] = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body, allow_nan=False).encode("utf-8")
        if auth and self.token:
            headers["Authorization"] = "Bearer " + self.token
        response = self._send(method.upper(), self._url(path, params), headers,
                              payload)
        parsed: Any = {}
        if response.body:
            parsed = response.json()
        if response.status >= 400:
            raise error_for_response(response.status, parsed,
                                     response.api_version)
        return parsed

    # ------------------------------------------------------------------
    # Metadata
    # ------------------------------------------------------------------
    def version(self) -> Dict[str, Any]:
        return self.request("GET", "/version", auth=False)

    def openapi(self) -> Dict[str, Any]:
        return self.request("GET", "/openapi.json", auth=False)

    def health(self) -> Dict[str, Any]:
        return self.request("GET", "/health", auth=False)

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------
    def register(self, username: str, email: str, password: str,
                 display_name: Optional[str] = None) -> Dict[str, Any]:
        result = self.request("POST", "/auth/register", {
            "username": username, "email": email, "password": password,
            "display_name": display_name,
        }, auth=False)
        self.token = result.get("token")
        return result

    def login(self, identifier: str, password: str) -> Dict[str, Any]:
        result = self.request("POST", "/auth/login", {
            "identifier": identifier, "password": password,
        }, auth=False)
        self.token = result.get("token")
        return result

    def logout(self) -> Dict[str, Any]:
        result = self.request("POST", "/auth/logout", {})
        self.token = None
        return result

    def me(self) -> Dict[str, Any]:
        return self.request("GET", "/auth/me")

    # ------------------------------------------------------------------
    # Projects (the INQORIS problem container)
    # ------------------------------------------------------------------
    def create_project(self, name: str, description: str = "",
                       visibility: str = "private",
                       org: Optional[str] = None,
                       team_id: Optional[str] = None) -> Project:
        result = self.request("POST", "/projects", {
            "name": name, "description": description,
            "visibility": visibility, "org": org, "team_id": team_id,
        })
        return Project.from_dict(result)

    def get_project(self, project: str) -> Project:
        return Project.from_dict(
            self.request("GET", "/projects/" + urllib.parse.quote(project)))

    def list_projects(self, limit: int = 50, offset: int = 0,
                      scope: str = "accessible",
                      include_archived: bool = False) -> Page:
        limit = max(1, min(int(limit), _MAX_PAGE_SIZE))
        result = self.request("GET", "/projects", params={
            "limit": limit, "offset": offset, "scope": scope,
            "include_archived": include_archived,
        })
        items = [Project.from_dict(item) for item in result.get("projects", [])]
        return self._page(items, result, limit, offset)

    def iter_projects(self, page_size: int = 50) -> Iterator[Project]:
        offset = 0
        while True:
            page = self.list_projects(limit=page_size, offset=offset)
            for item in page.items:
                yield item
            if not page.items or page.next_cursor is None:
                return
            offset = int(page.next_cursor)

    @staticmethod
    def _page(items: List[Any], result: Dict[str, Any], limit: int,
              offset: int) -> Page:
        total = result.get("total")
        if isinstance(total, int):
            has_more = offset + len(items) < total
        else:
            has_more = len(items) >= limit
        next_cursor = str(offset + len(items)) if items and has_more else None
        return Page(items=items, next_cursor=next_cursor, total=total)

    # ------------------------------------------------------------------
    # Investigations
    # ------------------------------------------------------------------
    def create_investigation(self, project: str,
                             domain: str = "software_debugging",
                             seed: int = 0,
                             title: Optional[str] = None,
                             adaptive: bool = False) -> Investigation:
        result = self.request(
            "POST", "/projects/%s/investigations" % urllib.parse.quote(project),
            {"domain": domain, "seed": seed, "title": title,
             "adaptive": adaptive})
        return Investigation.from_dict(result)

    def get_investigation(self, investigation_id: str) -> Investigation:
        return Investigation.from_dict(self.request(
            "GET", "/investigations/" + urllib.parse.quote(investigation_id)))

    def list_investigations(self, project: str, limit: int = 50,
                            offset: int = 0) -> Page:
        limit = max(1, min(int(limit), _MAX_PAGE_SIZE))
        result = self.request(
            "GET", "/investigations", params={
                "project": project, "limit": limit, "offset": offset})
        items = [Investigation.from_dict(item)
                 for item in result.get("investigations", [])]
        return self._page(items, result, limit, offset)

    def list_evidence(self, investigation_id: str) -> EvidenceBundle:
        return EvidenceBundle.from_dict(self.request(
            "GET",
            "/investigations/%s/evidence" % urllib.parse.quote(investigation_id)))

    # ------------------------------------------------------------------
    # Agents and orchestration
    # ------------------------------------------------------------------
    def list_agent_adapters(self) -> List[Dict[str, Any]]:
        return self.request("GET", "/agents/adapters").get("adapters", [])

    def register_agent(self, name: str, role: str,
                       adapter_id: str = "deterministic_specialist",
                       version: str = "1.0.0",
                       description: Optional[str] = None,
                       capabilities: Optional[List[str]] = None,
                       task_types: Optional[List[str]] = None,
                       permissions: Optional[List[str]] = None) -> Agent:
        result = self.request("POST", "/agents", {
            "name": name, "role": role, "adapter_id": adapter_id,
            "version": version, "description": description,
            "capabilities": capabilities, "task_types": task_types,
            "permissions": permissions,
        })
        return Agent.from_dict(result.get("agent", {}))

    def list_agents(self, role: Optional[str] = None) -> List[Agent]:
        result = self.request("GET", "/agents", params={"role": role})
        return [Agent.from_dict(item) for item in result.get("agents", [])]

    def create_orchestration(self, project: str, objective: str,
                             claims: Optional[List[Dict[str, Any]]] = None,
                             evidence: Optional[List[Dict[str, Any]]] = None,
                             seed: int = 0,
                             domain: Optional[str] = None,
                             idempotency_key: Optional[str] = None) -> Orchestration:
        result = self.request(
            "POST",
            "/projects/%s/orchestrations" % urllib.parse.quote(project),
            {"objective": objective, "claims": claims, "evidence": evidence,
             "seed": seed, "domain": domain,
             "idempotency_key": idempotency_key})
        return Orchestration.from_dict(result.get("run", {}))

    def run_orchestration(self, run_id: str,
                          max_steps: Optional[int] = None) -> Orchestration:
        result = self.request(
            "POST", "/orchestrations/%s/run" % urllib.parse.quote(run_id),
            {"max_steps": max_steps})
        return Orchestration.from_dict(result.get("run", {}))

    def get_orchestration_result(self, run_id: str) -> Dict[str, Any]:
        return self.request(
            "GET", "/orchestrations/%s/result" % urllib.parse.quote(run_id))

    def orchestration_report(self, run_id: str) -> Dict[str, Any]:
        return self.request(
            "GET", "/orchestrations/%s/report" % urllib.parse.quote(run_id))

    # ------------------------------------------------------------------
    # Extensions
    # ------------------------------------------------------------------
    def register_extension(self, org: str,
                           manifest: Dict[str, Any]) -> Extension:
        result = self.request(
            "POST", "/organizations/%s/extensions" % urllib.parse.quote(org),
            manifest)
        return Extension.from_dict(result.get("extension", {}))

    def list_extensions(self, org: str, capability: Optional[str] = None,
                        status: Optional[str] = None) -> List[Extension]:
        result = self.request(
            "GET", "/organizations/%s/extensions" % urllib.parse.quote(org),
            params={"capability": capability, "status": status})
        return [Extension.from_dict(item)
                for item in result.get("extensions", [])]

    def get_extension(self, extension_id: str) -> Extension:
        return Extension.from_dict(self.request(
            "GET", "/extensions/" + urllib.parse.quote(extension_id)
        ).get("extension", {}))

    def activate_extension(self, extension_id: str) -> Extension:
        return Extension.from_dict(self.request(
            "POST",
            "/extensions/%s/activate" % urllib.parse.quote(extension_id),
            {}).get("extension", {}))

    def deactivate_extension(self, extension_id: str) -> Extension:
        return Extension.from_dict(self.request(
            "POST",
            "/extensions/%s/deactivate" % urllib.parse.quote(extension_id),
            {}).get("extension", {}))

    def execute_extension(self, extension_id: str, capability: str,
                          permission: str, inputs: Optional[Dict[str, Any]] = None,
                          timeout_seconds: Optional[int] = None,
                          required_version: Optional[str] = None,
                          correlation_id: Optional[str] = None,
                          idempotency_key: Optional[str] = None) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "capability": capability, "permission": permission,
            "inputs": inputs or {},
        }
        if timeout_seconds is not None:
            body["timeout_seconds"] = timeout_seconds
        if required_version is not None:
            body["required_version"] = required_version
        if correlation_id is not None:
            body["correlation_id"] = correlation_id
        if idempotency_key is not None:
            body["idempotency_key"] = idempotency_key
        return self.request(
            "POST", "/extensions/%s/execute" % urllib.parse.quote(extension_id),
            body)

    def list_extension_executions(self, extension_id: str,
                                  limit: int = 50) -> List[Dict[str, Any]]:
        result = self.request(
            "GET", "/extensions/%s/executions" % urllib.parse.quote(extension_id),
            params={"limit": limit})
        return result.get("executions", [])

    def get_extension_execution(self, execution_id: str) -> Dict[str, Any]:
        return self.request(
            "GET", "/extension-executions/%s" % urllib.parse.quote(execution_id))


__all__ = [
    "InqorisClient",
    "DEFAULT_BASE_URL",
    "APIError",
    "AuthenticationError",
    "ConflictError",
    "ForbiddenError",
    "InqorisError",
    "InqorisTimeout",
    "NotFoundError",
    "RateLimitError",
    "ServerError",
    "TransportError",
    "ValidationError",
]
