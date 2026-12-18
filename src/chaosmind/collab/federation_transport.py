"""Core federation transport request and response logic."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from chaosmind.collab.federation_transport_protocol import (
    ALLOWED_METHODS,
    TRANSPORT_PATH,
    PROTOCOL_NAME,
    PROTOCOL_VERSION,
    canonical_json,
    check_message_shape,
    new_nonce,
    new_request_id,
    now_iso,
    sha256_hex,
)
from chaosmind.collab.federation_transport_security import ReplayStore
from chaosmind.trust.ed25519 import sign, verify

MAX_RESPONSE_BYTES = 1024 * 1024


class TransportError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _signed_fields(message: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in message.items() if key != "signature"}


def _verify_signature(message: Dict[str, Any], public_key_hex: str) -> bool:
    try:
        public_key = bytes.fromhex(public_key_hex)
        signature = bytes.fromhex(message["signature"])
    except (KeyError, ValueError, TypeError):
        return False
    if len(public_key) != 32 or len(signature) != 64:
        return False
    return verify(public_key, canonical_json(_signed_fields(message)), signature)


def _peer_by_installation(service: Any, installation_id: str) -> Optional[Dict[str, Any]]:
    with service.db.transaction() as conn:
        row = service._peer_by_installation(conn, installation_id)
    if row is None:
        return None
    return service._peer_dict(row)


def _require_approved_peer(service: Any, installation_id: str) -> Dict[str, Any]:
    row = _peer_by_installation(service, installation_id)
    if row is None:
        raise TransportError("unknown installation", 404)
    if row["approval_state"] != "approved":
        raise TransportError("peer is not approved", 403)
    from chaosmind.trust.ed25519 import key_id
    expected = key_id(bytes.fromhex(row["public_key"]))
    if row["key_fingerprint"] != expected:
        raise TransportError("peer key fingerprint mismatch", 403)
    return row


class FederationTransport:
    def __init__(self, service: Any, allow_loopback: bool = False):
        self.service = service
        self.allow_loopback = allow_loopback
        root = getattr(getattr(service, "storage", None), "root", None)
        if root is None:
            root = os.path.dirname(os.path.abspath(service.db.path)) if getattr(service.db, "path", None) else "."
        self.replay_store = ReplayStore(os.path.join(root, "federation_transport_replay.json"))

    def local_identity(self) -> Dict[str, Any]:
        return self.service.get_federation_identity(None)

    def peer_by_installation(self, installation_id: str) -> Optional[Dict[str, Any]]:
        return _peer_by_installation(self.service, installation_id)

    def _verify_message_signature(self, message: Dict[str, Any], public_key_hex: str) -> bool:
        return _verify_signature(message, public_key_hex)

    def require_approved_peer(self, installation_id: str) -> Dict[str, Any]:
        return _require_approved_peer(self.service, installation_id)

    def _export_handler(self, message: Dict[str, Any]) -> Dict[str, Any]:
        target = message["from_installation"]
        export_method = getattr(self.service, "export_public_bundle", None)
        if export_method is None:
            raise TransportError("export handler not configured", 501)
        peer = self.peer_by_installation(target)
        if peer is None:
            raise TransportError("requester peer not found", 404)
        return export_method(peer["id"], target)

    def _import_handler(self, message: Dict[str, Any]) -> Dict[str, Any]:
        target = message["from_installation"]
        payload = message["payload"]
        if not isinstance(payload, dict) or not isinstance(payload.get("package"), dict):
            raise TransportError("import payload must contain a package object", 400)
        package = payload["package"]
        receive_method = getattr(self.service, "receive_public_bundle", None)
        if receive_method is None:
            raise TransportError("import handler not configured", 501)
        peer = self.peer_by_installation(target)
        if peer is None:
            raise TransportError("requester peer not found", 404)
        try:
            return receive_method(peer["id"], target, package)
        except Exception as exc:
            raise TransportError("import failed: " + str(exc), 502) from exc

    def build_request(self, target_installation: str, method: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if method not in ALLOWED_METHODS:
            raise TransportError("unsupported method", 404)
        identity = self.local_identity()
        request: Dict[str, Any] = {
            "protocol": PROTOCOL_NAME,
            "version": PROTOCOL_VERSION,
            "request_id": new_request_id(),
            "from_installation": identity["installation_id"],
            "target_installation": target_installation,
            "method": method,
            "path": TRANSPORT_PATH,
            "timestamp": now_iso(),
            "nonce": new_nonce(),
            "content_type": "application/json",
            "payload": payload,
        }
        request["payload_hash"] = sha256_hex(canonical_json(payload))
        request["key_fingerprint"] = identity["key_fingerprint"]
        signed = _signed_fields(request)
        signature = sign(self.service._read_private_seed(), canonical_json(signed))
        request["signature"] = signature.hex()
        return request

    def build_response(self, request: Dict[str, Any], payload: Dict[str, Any], status: str = "ok") -> Dict[str, Any]:
        identity = self.local_identity()
        response: Dict[str, Any] = {
            "protocol": PROTOCOL_NAME,
            "version": PROTOCOL_VERSION,
            "request_id": request["request_id"],
            "from_installation": identity["installation_id"],
            "target_installation": request["from_installation"],
            "method": request["method"],
            "timestamp": now_iso(),
            "nonce": request["nonce"],
            "status": status,
            "payload": payload,
        }
        response["payload_hash"] = sha256_hex(canonical_json(payload))
        signed = _signed_fields(response)
        signature = sign(self.service._read_private_seed(), canonical_json(signed))
        response["signature"] = signature.hex()
        return response

    def handle_request(self, message: Any) -> Dict[str, Any]:
        try:
            check_message_shape(message, "request")
        except ValueError as exc:
            raise TransportError(str(exc), 400) from exc
        if not self.replay_store.record_if_new(message["request_id"], message["nonce"]):
            raise TransportError("duplicate request", 409)
        local_id = self.local_identity()["installation_id"]
        if message["target_installation"] != local_id:
            raise TransportError("wrong target installation", 400)
        row = _require_approved_peer(self.service, message["from_installation"])
        if row["key_fingerprint"] != message["key_fingerprint"]:
            raise TransportError("key fingerprint mismatch", 403)
        if not _verify_signature(message, row["public_key"]):
            raise TransportError("invalid signature", 401)
        if message["method"] == "ping":
            payload = {"ok": True, "message": "pong"}
        elif message["method"] == "status":
            payload = {"ok": True, "protocol": PROTOCOL_NAME}
        elif message["method"] == "discover":
            from chaosmind.collab.federation_discovery import discover_items
            items, next_cursor = discover_items(self.service, message["payload"])
            payload = {"items": items, "next_cursor": next_cursor}
            if len(canonical_json(payload)) > MAX_RESPONSE_BYTES:
                raise TransportError("discover response exceeds maximum size", 413)
        elif message["method"] == "export":
            if not isinstance(message["payload"], dict) or message["payload"].get("action") != "export":
                raise TransportError("export payload action must be export", 400)
            payload = self._export_handler(message)
            if len(canonical_json(payload)) > MAX_RESPONSE_BYTES:
                raise TransportError("export response exceeds maximum size", 413)
        elif message["method"] == "import":
            if not isinstance(message["payload"], dict) or not isinstance(message["payload"].get("package"), dict):
                raise TransportError("import payload must contain a package object", 400)
            payload = self._import_handler(message)
        else:
            raise TransportError("unsupported method", 404)
        response = self.build_response(message, payload)
        return response
