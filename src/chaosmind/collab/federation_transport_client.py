"""HTTP client for the federation transport."""

from __future__ import annotations

import http.client
import json
import os
import ssl
from typing import Any, Dict

from .federation_transport import FederationTransport, TransportError
from .federation_transport_protocol import canonical_json, check_message_shape
from .federation_transport_security import parse_endpoint


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def _endpoint_host(endpoint: str) -> str:
    if "://" in endpoint:
        rest = endpoint.split("://", 1)[1]
    else:
        rest = endpoint
    host = rest.partition(":")[0].strip("[]")
    return host


class FederationTransportClient:
    def __init__(self, service: Any, allow_loopback: bool = False, timeout: float = 5.0,
                 ca_bundle: str = None):
        self.transport = FederationTransport(service, allow_loopback=allow_loopback)
        self.timeout = timeout
        if ca_bundle is None:
            ca_bundle = os.environ.get("CHAOSMIND_FEDERATION_CA_BUNDLE", "")
        self.ca_bundle = ca_bundle

    def request(self, target_installation: str, method: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        request = self.transport.build_request(target_installation, method, payload)
        row = self.transport.peer_by_installation(target_installation)
        if row is None or row["approval_state"] != "approved":
            raise TransportError("target peer is not approved", 404)
        host, port, scheme = parse_endpoint(row["endpoint"], allow_loopback=self.transport.allow_loopback)
        if scheme != "https" and not self.transport.allow_loopback:
            raise TransportError("http endpoints are only allowed for loopback", 400)
        if scheme == "https":
            connect_host = _endpoint_host(row["endpoint"])
            if self.ca_bundle:
                context = ssl.create_default_context(cafile=self.ca_bundle)
            else:
                context = ssl.create_default_context()
            conn = http.client.HTTPSConnection(connect_host, port, timeout=self.timeout, context=context)
        else:
            conn = http.client.HTTPConnection(host, port, timeout=self.timeout)
        try:
            conn.request("POST", "/federation-transport", body=canonical_json(request), headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            data = response.read()
            if response.status != 200:
                detail = data.decode("utf-8", "replace")
                raise TransportError(f"transport request failed: {response.status} {detail}", response.status)
            message = json.loads(data.decode("utf-8"))
        except OSError as exc:
            raise TransportError(f"transport request failed: {exc}", 400) from exc
        finally:
            conn.close()
        try:
            check_message_shape(message, "response")
        except ValueError as exc:
            raise TransportError(str(exc), 400) from exc
        if message["request_id"] != request["request_id"]:
            raise TransportError("response request_id mismatch", 400)
        if message["target_installation"] != request["from_installation"]:
            raise TransportError("response target mismatch", 400)
        if not self.transport._verify_message_signature(message, row["public_key"]):
            raise TransportError("invalid response signature", 401)
        return message
