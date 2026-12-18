"""Endpoint validation, SSRF protections and persistent replay storage."""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import threading
import time
from typing import Any, Dict

from .federation_transport_protocol import canonical_json

_PRIVATE_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
)


def _is_private_ip(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(address in network for network in _PRIVATE_NETWORKS)


def _resolve_host(host: str) -> str:
    try:
        info = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ValueError("endpoint host does not resolve")
    if not info:
        raise ValueError("endpoint host does not resolve")
    return info[0][4][0]


def parse_endpoint(endpoint: Any, allow_loopback: bool = False) -> tuple[str, int, str]:
    """Parse and validate a host:port endpoint.

    Returns (host, port, scheme). The host is the resolved IP address.
    Private addresses are rejected unless ``allow_loopback`` is true and
    the host is a loopback address.
    """
    if not isinstance(endpoint, str) or not endpoint:
        raise ValueError("endpoint must be a non-empty string")
    endpoint = endpoint.strip()
    scheme = "http"
    if "://" in endpoint:
        scheme, rest = endpoint.split("://", 1)
        if scheme not in ("http", "https"):
            raise ValueError("endpoint scheme must be http or https")
        if "@" in rest or "/" in rest or "?" in rest or "#" in rest:
            raise ValueError("endpoint contains unsafe characters")
        host_part, _, port_part = rest.partition(":")
        if not host_part or not port_part.isdigit():
            raise ValueError("endpoint must be host:port")
    else:
        if "@" in endpoint or "/" in endpoint or "?" in endpoint or "#" in endpoint:
            raise ValueError("endpoint contains unsafe characters")
        if endpoint.count(":") > 1:
            raise ValueError("endpoint must be host:port")
        host_part, _, port_part = endpoint.partition(":")
        if not host_part or not port_part.isdigit():
            raise ValueError("endpoint must be host:port")
    host = host_part.strip("[]")
    if not host:
        raise ValueError("endpoint host is empty")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if _is_private_ip(host):
            if not (allow_loopback and ipaddress.ip_address(host).is_loopback):
                raise ValueError("endpoint host is private")
    resolved = _resolve_host(host)
    if _is_private_ip(resolved):
        if not (allow_loopback and ipaddress.ip_address(resolved).is_loopback):
            raise ValueError("endpoint host is private")
    try:
        port = int(port_part)
    except ValueError as exc:
        raise ValueError("endpoint port is invalid") from exc
    if not 1 <= port <= 65535:
        raise ValueError("endpoint port is out of range")
    return (resolved, port, scheme)


class ReplayStore:
    """Persistent replay protection store.

    The store keeps a set of used request IDs and nonces in a JSON file.
    Entries expire after ``ttl_seconds`` and the store is capped at
    ``max_entries`` with oldest-first eviction.
    """

    def __init__(self, path: str, ttl_seconds: int = 3600, max_entries: int = 10000):
        self.path = path
        self.ttl_seconds = max(0, int(ttl_seconds))
        self.max_entries = max(1, int(max_entries))
        self._lock = threading.Lock()
        self._used: Dict[str, float] = {}
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as stream:
                data = json.load(stream)
            if isinstance(data, dict) and isinstance(data.get("used"), dict):
                self._used = {str(k): float(v) for k, v in data["used"].items()}
        except (OSError, ValueError, json.JSONDecodeError):
            pass

    def _save(self) -> None:
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as stream:
            json.dump({"used": {k: int(v) for k, v in sorted(self._used.items())}}, stream, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, self.path)

    def _prune_expired(self) -> None:
        now = time.time()
        expired = [key for key, stamp in self._used.items() if now - stamp > self.ttl_seconds]
        for key in expired:
            del self._used[key]

    def _enforce_cap(self) -> None:
        while len(self._used) > self.max_entries:
            oldest = min(self._used, key=self._used.get)
            del self._used[oldest]

    def check(self, request_id: str, nonce: str) -> bool:
        """Return True if the request id or nonce was already used."""
        with self._lock:
            self._prune_expired()
            if request_id in self._used or nonce in self._used:
                return True
            return False

    def record(self, request_id: str, nonce: str) -> None:
        with self._lock:
            self._prune_expired()
            self._used[request_id] = time.time()
            self._used[nonce] = time.time()
            self._enforce_cap()
            self._save()

    def record_if_new(self, request_id: str, nonce: str) -> bool:
        """Atomically record a request id and nonce. Return False if already used."""
        with self._lock:
            self._prune_expired()
            if request_id in self._used or nonce in self._used:
                return False
            self._used[request_id] = time.time()
            self._used[nonce] = time.time()
            self._enforce_cap()
            self._save()
            return True
