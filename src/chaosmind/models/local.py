"""Local OpenAI-compatible model adapter using only the standard library.

The adapter is configured through environment variables:
- ``CHAOSMIND_LOCAL_MODEL_URL``: base URL of a local OpenAI-compatible server.
  Both ``http://127.0.0.1:11434`` (Ollama server root) and
  ``http://127.0.0.1:11434/v1`` are accepted.  A full
  ``.../chat/completions`` URL is also accepted.
- ``CHAOSMIND_LOCAL_MODEL_NAME``: model name to request.
- ``CHAOSMIND_MODEL_TIMEOUT``: optional timeout in seconds.

No network call happens at import time and no API key is required to import
or use the core platform.  Model discovery is explicit
(``discover_models``) or used by the CLI ``models --discover`` command.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from .base import ModelAdapter, ModelCapability, ModelError, ModelRequest, ModelResponse

Transport = Callable[[str, Dict[str, Any], float], Dict[str, Any]]

MAX_ATTEMPTS = 5
_LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _open(url: str, request: Any, timeout: float):
    host = urllib.parse.urlsplit(url).hostname or ""
    if host in _LOOPBACK_HOSTS:
        return _DIRECT_OPENER.open(request, timeout=timeout)
    return urllib.request.urlopen(request, timeout=timeout)


def _default_transport(url: str, payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _open(url, request, timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        try:
            exc.close()
        except Exception:
            pass
        category = "unavailable"
        retryable = True
        if exc.code in (401, 403):
            category = "auth"
            retryable = False
        elif exc.code == 404:
            category = "unavailable"
            retryable = False
        elif exc.code == 429:
            category = "rate_limit"
            retryable = True
        elif exc.code == 408:
            category = "timeout"
            retryable = True
        elif exc.code == 400:
            category = "invalid_request"
            retryable = False
        raise ModelError("HTTP %s from model endpoint" % exc.code,
                         category=category, retryable=retryable) from exc
    except TimeoutError as exc:
        raise ModelError("model request timed out", category="timeout", retryable=True) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError):
            raise ModelError("model request timed out", category="timeout", retryable=True) from exc
        raise ModelError("model endpoint unavailable: " + str(reason),
                         category="unavailable", retryable=True) from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise ModelError("model endpoint returned invalid JSON",
                         category="invalid_response") from exc


def _get_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/json"},
                                     method="GET")
    try:
        with _open(url, request, timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        try:
            exc.close()
        except Exception:
            pass
        raise ModelError("HTTP %s from model server" % exc.code,
                         category="unavailable", retryable=False) from exc
    except (TimeoutError, OSError) as exc:
        raise ModelError("model server unavailable: " + str(exc),
                         category="unavailable", retryable=False) from exc
    except urllib.error.URLError as exc:
        raise ModelError("model server unavailable: " + str(getattr(exc, "reason", exc)),
                         category="unavailable", retryable=False) from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise ModelError("model server returned invalid JSON",
                         category="invalid_response", retryable=False) from exc


def _server_root(base_url: str) -> str:
    parsed = urllib.parse.urlsplit(base_url.rstrip("/"))
    path = parsed.path
    for suffix in ("/chat/completions", "/v1", "/api"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def _candidate_servers(server: Optional[str] = None) -> List[str]:
    candidates: List[str] = []
    if server:
        candidates.append(server)
    env_url = os.environ.get("CHAOSMIND_LOCAL_MODEL_URL")
    if env_url:
        candidates.append(env_url)
    ollama = os.environ.get("OLLAMA_HOST")
    if ollama:
        if "://" not in ollama:
            ollama = "http://" + ollama
        parsed = urllib.parse.urlsplit(ollama)
        host = parsed.hostname or "127.0.0.1"
        if host in ("0.0.0.0", "::"):
            host = "127.0.0.1"
        port = parsed.port or 11434
        candidates.append("http://%s:%d" % (host, port))
    candidates.append("http://127.0.0.1:11434")
    seen = []
    for item in candidates:
        root = _server_root(item)
        if root and root not in seen:
            seen.append(root)
    return seen


def discover_models(server: Optional[str] = None, timeout: float = 3.0) -> Dict[str, Any]:
    """Discover models on a local OpenAI-compatible/Ollama server.

    Tries ``<server>/v1/models`` first, then Ollama's ``<server>/api/tags``.
    Never raises for an unavailable server; returns ``reachable: False``.
    """
    timeout = max(0.05, min(float(timeout), 30.0))
    errors: List[str] = []
    for root in _candidate_servers(server):
        for path in ("/v1/models", "/api/tags"):
            url = root + path
            try:
                data = _get_json(url, timeout)
            except ModelError as exc:
                errors.append("%s: %s" % (url, exc))
                continue
            models: List[str] = []
            if isinstance(data, dict):
                raw_models = data.get("models") or data.get("data") or []
                if isinstance(raw_models, list):
                    for item in raw_models:
                        if isinstance(item, dict):
                            name = item.get("name") or item.get("id") or item.get("model")
                            if isinstance(name, str) and name and name not in models:
                                models.append(name)
            return {
                "reachable": True,
                "server": root,
                "endpoint": root + "/v1/chat/completions",
                "models": models,
                "source": url,
                "attempts": errors,
            }
    return {
        "reachable": False,
        "server": None,
        "endpoint": None,
        "models": [],
        "source": None,
        "attempts": errors,
    }


class LocalModelAdapter(ModelAdapter):
    name = "local"

    def __init__(self, base_url: Optional[str] = None, model: Optional[str] = None,
                 timeout: float = 30.0, max_attempts: int = 2,
                 retry_delay: float = 0.25,
                 transport: Optional[Transport] = None):
        self.base_url = base_url or os.environ.get("CHAOSMIND_LOCAL_MODEL_URL", "")
        self.model = model or os.environ.get("CHAOSMIND_LOCAL_MODEL_NAME", "")
        env_timeout = os.environ.get("CHAOSMIND_MODEL_TIMEOUT")
        if env_timeout:
            try:
                timeout = float(env_timeout)
            except ValueError:
                pass
        self.timeout = float(timeout)
        self.max_attempts = max(1, min(int(max_attempts), MAX_ATTEMPTS))
        self.retry_delay = max(0.0, float(retry_delay))
        self._transport = transport or _default_transport

    def capabilities(self) -> ModelCapability:
        if not self.base_url:
            return ModelCapability(
                name=self.name, available=False,
                reason="CHAOSMIND_LOCAL_MODEL_URL is not set",
                capabilities=["chat", "structured_output"], model=self.model or None)
        if not self.model:
            return ModelCapability(
                name=self.name, available=False,
                reason="CHAOSMIND_LOCAL_MODEL_NAME is not set",
                capabilities=["chat", "structured_output"], model=None)
        return ModelCapability(
            name=self.name, available=True, reason="",
            capabilities=["chat", "structured_output"], model=self.model)

    def _endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        parsed = urllib.parse.urlsplit(base)
        path = parsed.path
        if path.endswith("/chat/completions"):
            return base
        if path.endswith("/v1"):
            return base + "/chat/completions"
        return base + "/v1/chat/completions"

    def complete(self, request: ModelRequest) -> ModelResponse:
        cap = self.capabilities()
        if not cap.available:
            raise ModelError(cap.reason, category="config", retryable=False)
        errors = request.validate()
        if errors:
            raise ModelError("; ".join(errors), category="invalid_request")
        payload: Dict[str, Any] = {
            "model": request.model or self.model,
            "messages": [msg.to_dict() for msg in request.messages],
            "temperature": request.temperature,
        }
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        if request.response_format == "json":
            payload["response_format"] = {"type": "json_object"}
        timeout = min(self.timeout, float(request.timeout_seconds))
        last_error: Optional[ModelError] = None
        for attempt in range(self.max_attempts):
            try:
                try:
                    raw = self._transport(self._endpoint(), payload, timeout)
                except TimeoutError as exc:
                    raise ModelError("model request timed out",
                                     category="timeout", retryable=True) from exc
                except ModelError:
                    raise
                except OSError as exc:
                    raise ModelError("model endpoint unavailable: " + str(exc),
                                     category="unavailable", retryable=True) from exc
                except Exception as exc:  # malformed transport response
                    raise ModelError("model transport error: " + str(exc),
                                     category="invalid_response",
                                     retryable=False) from exc
                if not isinstance(raw, dict):
                    raise ModelError("model response is not a JSON object",
                                     category="invalid_response")
                choices = raw.get("choices")
                if not isinstance(choices, list) or not choices:
                    raise ModelError("model response missing choices",
                                     category="invalid_response")
                choice = choices[0] if isinstance(choices[0], dict) else {}
                message = choice.get("message") or {}
                if not isinstance(message, dict):
                    raise ModelError("model response message is invalid",
                                     category="invalid_response")
                text = message.get("content")
                if not isinstance(text, str):
                    raise ModelError("model response missing message content",
                                     category="invalid_response")
                usage = raw.get("usage") or {}
                return ModelResponse(
                    text=text,
                    model=str(raw.get("model") or payload["model"]),
                    provider=self.name,
                    finish_reason=str(choice.get("finish_reason") or "stop"),
                    usage=dict(usage) if isinstance(usage, dict) else {},
                )
            except ModelError as exc:
                last_error = exc
                if not exc.retryable or attempt + 1 >= self.max_attempts:
                    raise
                if self.retry_delay:
                    time.sleep(self.retry_delay * (attempt + 1))
        raise last_error or ModelError("model request failed", category="unavailable")
