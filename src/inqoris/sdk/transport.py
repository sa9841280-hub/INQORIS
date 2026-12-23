"""Standard-library HTTP transport for the INQORIS SDK.

The transport is deliberately small and replaceable. Tests can pass their own
object with the same ``request`` method to simulate network failures, slow
servers and malformed replies without a socket.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any, Dict, NamedTuple, Optional

from .errors import InqorisTimeout, TransportError

DEFAULT_USER_AGENT = "inqoris-sdk/0.1"


class Response(NamedTuple):
    status: int
    headers: Dict[str, str]
    body: bytes

    @property
    def api_version(self) -> Optional[str]:
        for key, value in self.headers.items():
            if key.lower() == "x-inqoris-api-version":
                return value
        return None

    def json(self) -> Any:
        if not self.body:
            return {}
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise TransportError(
                "the server reply is not valid JSON: " + str(exc)) from exc


class HTTPTransport:
    """Send one request with urllib and return the raw reply."""

    def __init__(self, user_agent: str = DEFAULT_USER_AGENT):
        self.user_agent = user_agent

    def request(self, method: str, url: str, headers: Dict[str, str],
                body: Optional[bytes], timeout: float) -> Response:
        request = urllib.request.Request(url, data=body, method=method.upper())
        for key, value in headers.items():
            request.add_header(key, value)
        request.add_header("User-Agent", self.user_agent)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as reply:
                return Response(int(reply.status), dict(reply.headers.items()),
                                reply.read())
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read()
            except Exception:  # pragma: no cover - defensive
                payload = b""
            return Response(int(exc.code), dict(exc.headers.items())
                            if exc.headers else {}, payload)
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise InqorisTimeout(
                    "request to %s timed out after %ss" % (url, timeout)) from exc
            raise TransportError(
                "request to %s failed: %s" % (url, reason)) from exc
        except (socket.timeout, TimeoutError) as exc:
            raise InqorisTimeout(
                "request to %s timed out after %ss" % (url, timeout)) from exc
        except OSError as exc:
            raise TransportError(
                "request to %s failed: %s" % (url, exc)) from exc
