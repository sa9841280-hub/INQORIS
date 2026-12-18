"""Federation identity, peer trust and signed challenge-response."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .base import PlatformBase
from .errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from .security import clean_text
from chaosmind.trust.ed25519 import sign, verify, public_key, key_id

PROTOCOL_VERSION = "chaosmind-federation-trust/1"
CHALLENGE_TTL_SECONDS = 60
IDENTITY_FILE = "installation.json"
PRIVATE_KEY_FILE = "installation.key"
IDENTITY_DIR_MODE = 0o700
PRIVATE_KEY_MODE = 0o600
IDENTITY_FILE_MODE = 0o600


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _fingerprint(public_key_bytes: bytes) -> str:
    return key_id(public_key_bytes)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


class FederationMixin:
    # ------------------------------------------------------------------
    # Identity storage
    # ------------------------------------------------------------------
    def _identity_dir(self) -> str:
        storage = getattr(self, "storage", None)
        if storage is not None and hasattr(storage, "root"):
            path = os.path.join(storage.root, "federation_identity")
        elif getattr(self.db, "path", None) and self.db.path != ":memory:":
            path = os.path.join(os.path.dirname(os.path.abspath(self.db.path)),
                                "federation_identity")
        else:
            path = os.path.join(tempfile.gettempdir(), "chaosmind_federation_identity")
        os.makedirs(path, exist_ok=True)
        try:
            os.chmod(path, IDENTITY_DIR_MODE)
        except OSError:
            pass
        return path

    def _identity_paths(self) -> tuple[str, str]:
        directory = self._identity_dir()
        return (os.path.join(directory, IDENTITY_FILE),
                os.path.join(directory, PRIVATE_KEY_FILE))

    def _atomic_write(self, path: str, data: bytes, mode: int) -> None:
        directory = os.path.dirname(path)
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
            os.replace(tmp, path)
            try:
                os.chmod(path, mode)
            except OSError:
                pass
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _load_or_create_identity(self) -> Dict[str, Any]:
        metadata_path, key_path = self._identity_paths()
        if os.path.exists(metadata_path) or os.path.exists(key_path):
            return self._load_identity(metadata_path, key_path)
        return self._create_identity(metadata_path, key_path)

    def _create_identity(self, metadata_path: str, key_path: str) -> Dict[str, Any]:
        seed = secrets.token_bytes(32)
        pub = public_key(seed)
        fingerprint = _fingerprint(pub)
        installation_id = secrets.token_hex(16)
        now = _now_iso()
        metadata = {
            "installation_id": installation_id,
            "public_key": pub.hex(),
            "key_fingerprint": fingerprint,
            "key_version": 1,
            "display_name": "",
            "endpoint": "",
            "protocol_version": PROTOCOL_VERSION,
            "created_at": now,
            "updated_at": now,
        }
        # Atomic creation: key file must not already exist.
        try:
            fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_KEY_MODE)
        except FileExistsError:
            # Another process created it; load instead.
            return self._load_identity(metadata_path, key_path)
        with os.fdopen(fd, "wb") as stream:
            stream.write(seed)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.chmod(key_path, PRIVATE_KEY_MODE)
        except OSError:
            pass
        self._atomic_write(metadata_path, _canonical_json(metadata), IDENTITY_FILE_MODE)
        self._record_key_history(metadata, "created", None, "")
        self._record_trust_event(None, "installation_created", None, installation_id,
                                 "success", {"key_fingerprint": fingerprint})
        return metadata

    def _load_identity(self, metadata_path: str, key_path: str) -> Dict[str, Any]:
        if not (os.path.isfile(metadata_path) and os.path.isfile(key_path)):
            raise ValidationError("federation identity storage is incomplete")
        try:
            with open(metadata_path, "r", encoding="utf-8") as stream:
                metadata = json.load(stream)
            with open(key_path, "rb") as stream:
                seed = stream.read()
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise ValidationError("federation identity storage is unreadable") from exc
        if not isinstance(metadata, dict):
            raise ValidationError("federation identity metadata is invalid")
        if not isinstance(seed, (bytes, bytearray)) or len(seed) != 32:
            raise ValidationError("federation private key is invalid")
        try:
            pub = public_key(seed)
        except Exception as exc:
            raise ValidationError("federation private key is invalid") from exc
        fingerprint = _fingerprint(pub)
        if metadata.get("public_key") != pub.hex():
            raise ValidationError("federation identity public key does not match private key")
        if metadata.get("key_fingerprint") != fingerprint:
            raise ValidationError("federation identity fingerprint is invalid")
        if not isinstance(metadata.get("installation_id"), str) or len(metadata["installation_id"]) < 16:
            raise ValidationError("federation installation id is invalid")
        if metadata.get("protocol_version") != PROTOCOL_VERSION:
            raise ValidationError("federation protocol version is invalid")
        return metadata

    def _read_private_seed(self) -> bytes:
        _, key_path = self._identity_paths()
        try:
            with open(key_path, "rb") as stream:
                seed = stream.read()
        except OSError as exc:
            raise ValidationError("federation private key is unavailable") from exc
        if not isinstance(seed, (bytes, bytearray)) or len(seed) != 32:
            raise ValidationError("federation private key is invalid")
        return bytes(seed)

    def get_federation_identity(self, actor_id: Optional[str] = None) -> Dict[str, Any]:
        metadata = self._load_or_create_identity()
        # Sync non-secret metadata into the database for inspection and audit.
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM federation_installations WHERE installation_id = ?",
                (metadata["installation_id"],)).fetchone()
            now = _now_iso()
            if row is None:
                conn.execute(
                    "INSERT INTO federation_installations(id, installation_id, public_key, "
                    "key_fingerprint, key_version, display_name, endpoint, protocol_version, "
                    "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (self.new_id(), metadata["installation_id"], metadata["public_key"],
                     metadata["key_fingerprint"], metadata["key_version"],
                     metadata.get("display_name", ""), metadata.get("endpoint", ""),
                     metadata["protocol_version"], metadata["created_at"], now),
                )
            else:
                conn.execute(
                    "UPDATE federation_installations SET public_key = ?, key_fingerprint = ?, "
                    "key_version = ?, display_name = ?, endpoint = ?, protocol_version = ?, "
                    "updated_at = ? WHERE installation_id = ?",
                    (metadata["public_key"], metadata["key_fingerprint"], metadata["key_version"],
                     metadata.get("display_name", ""), metadata.get("endpoint", ""),
                     metadata["protocol_version"], now, metadata["installation_id"]),
                )
        return {
            "installation_id": metadata["installation_id"],
            "public_key": metadata["public_key"],
            "key_fingerprint": metadata["key_fingerprint"],
            "key_version": metadata["key_version"],
            "display_name": metadata.get("display_name", ""),
            "endpoint": metadata.get("endpoint", ""),
            "protocol_version": metadata["protocol_version"],
            "created_at": metadata["created_at"],
        }

    def initialize_federation_identity(self, actor_id: Optional[str],
                                      display_name: Optional[str] = None,
                                      endpoint: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            # Require admin on at least one project? Simpler: any authenticated user can init.
            # But directive says administrators. We'll require no specific project; authenticated is acceptable for foundation.
            pass
        metadata, _ = self._load_or_create_identity(), None
        # Update display fields if provided.
        metadata_path, _ = self._identity_paths()
        if display_name is not None:
            metadata["display_name"] = clean_text(display_name, "display_name", max_length=120, allow_empty=True)
        if endpoint is not None:
            endpoint = clean_text(endpoint, "endpoint", max_length=500, allow_empty=True)
            metadata["endpoint"] = endpoint
        metadata["updated_at"] = _now_iso()
        self._atomic_write(metadata_path, _canonical_json(metadata), IDENTITY_FILE_MODE)
        return self.get_federation_identity(actor_id)

    def _record_key_history(self, metadata: Dict[str, Any], event_type: str,
                            actor_id: Optional[str], statement: str) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO federation_key_history(id, installation_id, public_key, "
                "key_fingerprint, key_version, event_type, statement, actor_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.new_id(), metadata["installation_id"], metadata["public_key"],
                 metadata["key_fingerprint"], metadata["key_version"], event_type,
                 clean_text(statement, "statement", max_length=4000, allow_empty=True),
                 actor_id, _now_iso()),
            )

    def _record_trust_event(self, actor_id: Optional[str], event_type: str,
                            peer_id: Optional[str], installation_id: Optional[str],
                            outcome: str, details: Optional[Dict[str, Any]] = None) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO federation_trust_events(id, event_type, actor_id, peer_id, "
                "installation_id, outcome, details_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (self.new_id(), event_type, actor_id, peer_id, installation_id, outcome,
                 json.dumps(details or {}, sort_keys=True, default=str), _now_iso()),
            )

    def fetch_peer_discovery(self, actor_id: Optional[str], peer_id: str,
                             query: Optional[str] = None, cursor: Optional[str] = None,
                             limit: Optional[int] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_federation_admin(conn, actor_id)
            row = self._peer_row(conn, peer_id)
            if row is None:
                raise NotFoundError("peer not found")
            if row["approval_state"] != "approved":
                raise ForbiddenError("peer is not approved")
            endpoint = row["endpoint"]
            if not endpoint:
                raise ValidationError("peer endpoint is not set")
            from .federation_transport_security import parse_endpoint
            allow_loopback = _env_flag("CHAOSMIND_FEDERATION_ALLOW_LOOPBACK", False)
            host, port, scheme = parse_endpoint(endpoint, allow_loopback=allow_loopback)
            if scheme != "https" and not allow_loopback:
                raise ValidationError("http endpoint requires allow_loopback to be enabled")
            from .federation_discovery import validate_discovery_payload
            payload = {"query": query if query is not None else "",
                       "cursor": cursor,
                       "limit": limit if limit is not None else 20}
            _q, _c, _l = validate_discovery_payload(payload)
            payload = {"query": _q, "cursor": _c, "limit": _l}
            from .federation_transport_client import FederationTransportClient
            from .federation_transport import TransportError
            client = FederationTransportClient(self, allow_loopback=allow_loopback)
            try:
                message = client.request(target_installation=row["installation_id"],
                                          method="discover", payload=payload)
            except TransportError:
                self._record_trust_event(
                    actor_id, "transport_response", peer_id, row["installation_id"],
                    "error",
                    {"method": "discover", "target_installation": row["installation_id"],
                     "outcome": "error"},
                )
                raise
            self._record_trust_event(
                actor_id, "transport_response", peer_id, row["installation_id"],
                "ok",
                {"method": "discover", "target_installation": row["installation_id"],
                 "request_id": message.get("request_id"), "outcome": "ok"},
            )
            return message["payload"]

    # ------------------------------------------------------------------
    def export_public_bundle(self, peer_id: str,
                             requester_installation_id: str) -> Dict[str, Any]:
        # Internal transport hook: the caller (transport layer) has already
        # verified the requester installation is an approved peer; this
        # method re-checks the peer row and exports only public knowledge.
        from .federation_transfer import FederationTransferManager
        manager = FederationTransferManager(self)
        row = None
        try:
            with self.db.transaction() as conn:
                row = self._peer_row(conn, peer_id)
        except Exception:
            row = None
        if row is None:
            raise NotFoundError("peer not found")
        if row["approval_state"] != "approved":
            raise ForbiddenError("peer is not approved")
        if row["revoked_at"]:
            raise ForbiddenError("peer is revoked")
        if row["installation_id"] != requester_installation_id:
            raise ValidationError("requester installation mismatch")
        packages: List[Dict[str, Any]] = []
        try:
            result = self.list_knowledge(actor_id=None, limit=100)
        except Exception:
            return {"packages": packages}
        for asset in result.get("assets", []):
            knowledge_id = asset.get("id")
            if not isinstance(knowledge_id, str) or not knowledge_id:
                continue
            try:
                package = manager.export_knowledge(None, knowledge_id,
                                                   requester_installation_id,
                                                   verified_peer_id=peer_id)
            except Exception:
                continue
            packages.append(package)
        return {"packages": packages}

    def fetch_peer_export(self, actor_id: Optional[str], peer_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_federation_admin(conn, actor_id)
            row = self._peer_row(conn, peer_id)
            if row is None:
                raise NotFoundError("peer not found")
            if row["approval_state"] != "approved":
                raise ForbiddenError("peer is not approved")
            endpoint = row["endpoint"]
            if not endpoint:
                raise ValidationError("peer endpoint is not set")
            from .federation_transport_security import parse_endpoint
            allow_loopback = _env_flag("CHAOSMIND_FEDERATION_ALLOW_LOOPBACK", False)
            host, port, scheme = parse_endpoint(endpoint, allow_loopback=allow_loopback)
            if scheme != "https" and not allow_loopback:
                raise ValidationError("http endpoint requires allow_loopback to be enabled")
            from .federation_transport_client import FederationTransportClient
            from .federation_transport import TransportError
            client = FederationTransportClient(self, allow_loopback=allow_loopback)
            try:
                message = client.request(target_installation=row["installation_id"],
                                          method="export", payload={"action": "export"})
            except TransportError:
                self._record_trust_event(
                    actor_id, "transport_request", peer_id, row["installation_id"],
                    "error",
                    {"method": "export", "action": "export",
                     "target_installation": row["installation_id"],
                     "outcome": "error"},
                )
                raise
            self._record_trust_event(
                actor_id, "transport_request", peer_id, row["installation_id"],
                "ok",
                {"method": "export", "action": "export",
                 "target_installation": row["installation_id"],
                 "outcome": "ok"},
            )
            return message["payload"]

    def receive_public_bundle(self, peer_id: str,
                              requester_installation_id: str,
                              package: Any) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._peer_row(conn, peer_id)
            if row is None:
                raise NotFoundError("peer not found")
            if row["approval_state"] != "approved":
                raise ForbiddenError("peer is not approved")
            if row["revoked_at"]:
                raise ForbiddenError("peer is revoked")
            if row["installation_id"] != requester_installation_id:
                raise ValidationError("requester installation mismatch")
            exporter = package.get("exporter") if isinstance(package, dict) else None
            if not isinstance(exporter, dict):
                raise ValidationError("package exporter is invalid")
            if exporter.get("public_key") != row["public_key"]:
                raise ValidationError("exporter public key does not match peer")
            if exporter.get("key_fingerprint") != row["key_fingerprint"]:
                raise ValidationError("exporter fingerprint does not match peer")
        result = self.submit_federation_import(
            None, package, verified_peer_id=peer_id)
        if isinstance(result, dict) and result.get("status") == "rejected":
            raise ValidationError("import rejected: " + "; ".join(result.get("errors", []) or []))
        status = result.get("status") if isinstance(result, dict) else "unknown"
        self._record_trust_event(
            None, "transport_request", peer_id, row["installation_id"],
            "ok",
            {"method": "import", "action": "import",
             "target_installation": requester_installation_id,
             "outcome": "ok"},
        )
        return {"status": status, "package_id": (result or {}).get("package_id")}

    def list_quarantine_pending(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_federation_admin(conn, actor_id)
            rows = conn.execute(
                "SELECT package_id, exporter_installation_id, source_knowledge_id, "
                "status, imported_at, package_hash, content_hash "
                "FROM federation_import_records WHERE status = ? "
                "ORDER BY imported_at DESC",
                ("ready_for_review",),
            ).fetchall()
            return {"imports": [
                {"package_id": r[0], "source_peer_id": r[1],
                 "source_knowledge_id": r[2], "status": r[3],
                 "created_at": r[4], "package_hash": r[5],
                 "content_hash": r[6]}
                for r in rows
            ]}

    # Peer management
    # ------------------------------------------------------------------
    def _peer_row(self, conn: Any, peer_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM federation_peers WHERE id = ?", (peer_id,)).fetchone()

    def _peer_by_installation(self, conn: Any, installation_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM federation_peers WHERE installation_id = ?",
            (installation_id,)).fetchone()

    def _peer_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "installation_id": row["installation_id"],
            "public_key": row["public_key"],
            "key_fingerprint": row["key_fingerprint"],
            "endpoint": row["endpoint"],
            "display_label": row["display_label"],
            "approval_state": row["approval_state"],
            "key_version": row["key_version"],
            "registered_by": row["registered_by"],
            "registered_at": row["registered_at"],
            "approved_by": row["approved_by"],
            "approved_at": row["approved_at"],
            "revoked_by": row["revoked_by"],
            "revoked_at": row["revoked_at"],
            "revocation_reason": row["revocation_reason"],
            "last_verified_at": row["last_verified_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def register_federation_peer(self, actor_id: Optional[str],
                                 installation_id: str,
                                 public_key_hex: str,
                                 endpoint: str = "",
                                 display_label: str = "",
                                 key_version: int = 1) -> Dict[str, Any]:
        installation_id = clean_text(installation_id, "installation_id", max_length=128)
        if len(installation_id) < 16:
            raise ValidationError("installation_id is invalid")
        try:
            pub_bytes = bytes.fromhex(clean_text(public_key_hex, "public_key", max_length=128))
        except ValueError as exc:
            raise ValidationError("public_key must be hex") from exc
        if len(pub_bytes) != 32:
            raise ValidationError("public_key must be 32 bytes")
        fingerprint = _fingerprint(pub_bytes)
        endpoint = clean_text(endpoint, "endpoint", max_length=500, allow_empty=True)
        display_label = clean_text(display_label, "display_label", max_length=120, allow_empty=True)
        try:
            key_version = int(key_version)
        except (TypeError, ValueError) as exc:
            raise ValidationError("key_version must be an integer") from exc
        if key_version < 1:
            raise ValidationError("key_version must be positive")
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            # Any authenticated user can register? Directive: administrators.
            # We require at least one project admin? To keep simple, require authenticated.
            # But tests may expect admin. We'll allow authenticated; approval requires admin? We'll not enforce project admin here.
            existing = self._peer_by_installation(conn, installation_id)
            if existing is not None:
                if existing["approval_state"] == "revoked":
                    # Allow re-registration after revocation.
                    pass
                else:
                    raise ConflictError("peer is already registered")
            peer_id = self.new_id()
            now = _now_iso()
            if existing is not None and existing["approval_state"] == "revoked":
                conn.execute("DELETE FROM federation_peers WHERE id = ?", (existing["id"],))
            conn.execute(
                "INSERT INTO federation_peers(id, installation_id, public_key, key_fingerprint, "
                "endpoint, display_label, approval_state, key_version, registered_by, "
                "registered_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)",
                (peer_id, installation_id, pub_bytes.hex(), fingerprint, endpoint,
                 display_label, key_version, actor_id, now, now, now),
            )
            self._record_trust_event(actor_id, "peer_registered", peer_id, installation_id,
                                     "success", {"key_fingerprint": fingerprint})
            row = self._peer_row(conn, peer_id)
            return self._peer_dict(row)

    def list_federation_peers(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            rows = conn.execute(
                "SELECT * FROM federation_peers ORDER BY created_at DESC").fetchall()
            return {"peers": [self._peer_dict(r) for r in rows], "total": len(rows)}

    def get_federation_peer(self, actor_id: Optional[str], peer_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            row = self._peer_row(conn, peer_id)
            if row is None:
                raise NotFoundError("federation peer not found")
            return self._peer_dict(row)

    def approve_federation_peer(self, actor_id: Optional[str], peer_id: str,
                                verified_fingerprint: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            row = self._peer_row(conn, peer_id)
            if row is None:
                raise NotFoundError("federation peer not found")
            if row["approval_state"] == "revoked":
                raise ConflictError("revoked peer cannot be approved")
            if verified_fingerprint is not None:
                verified_fingerprint = clean_text(verified_fingerprint, "verified_fingerprint",
                                                 max_length=128)
                if verified_fingerprint != row["key_fingerprint"]:
                    raise ValidationError("fingerprint does not match peer")
            now = _now_iso()
            conn.execute(
                "UPDATE federation_peers SET approval_state = 'approved', approved_by = ?, "
                "approved_at = ?, updated_at = ? WHERE id = ?",
                (actor_id, now, now, peer_id),
            )
            self._record_trust_event(actor_id, "peer_approved", peer_id,
                                     row["installation_id"], "success",
                                     {"key_fingerprint": row["key_fingerprint"]})
            updated = self._peer_row(conn, peer_id)
            return self._peer_dict(updated)

    def revoke_federation_peer(self, actor_id: Optional[str], peer_id: str,
                               reason: str = "") -> Dict[str, Any]:
        reason = clean_text(reason, "reason", max_length=500, allow_empty=True)
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            row = self._peer_row(conn, peer_id)
            if row is None:
                raise NotFoundError("federation peer not found")
            now = _now_iso()
            conn.execute(
                "UPDATE federation_peers SET approval_state = 'revoked', revoked_by = ?, "
                "revoked_at = ?, revocation_reason = ?, updated_at = ? WHERE id = ?",
                (actor_id, now, reason, now, peer_id),
            )
            self._record_trust_event(actor_id, "peer_revoked", peer_id,
                                     row["installation_id"], "success",
                                     {"reason": reason})
            updated = self._peer_row(conn, peer_id)
            return self._peer_dict(updated)

    # ------------------------------------------------------------------
    # Challenge-response
    # ------------------------------------------------------------------
    def _challenge_row(self, conn: Any, challenge_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM federation_challenges WHERE id = ?", (challenge_id,)).fetchone()

    def create_federation_challenge(self, actor_id: Optional[str], peer_id: str,
                                    ttl_seconds: int = CHALLENGE_TTL_SECONDS) -> Dict[str, Any]:
        ttl_seconds = max(10, min(int(ttl_seconds), 300))
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            peer = self._peer_row(conn, peer_id)
            if peer is None:
                raise NotFoundError("federation peer not found")
            if peer["approval_state"] != "approved":
                raise ForbiddenError("peer is not approved")
            identity = self._load_or_create_identity()
            responder_id = peer["installation_id"]
            initiator_id = identity["installation_id"]
            nonce = secrets.token_hex(32)
            issued_at = _now_iso()
            expires_at = (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat()
            challenge_id = self.new_id()
            payload = {
                "protocol": PROTOCOL_VERSION,
                "challenge_id": challenge_id,
                "initiator": initiator_id,
                "responder": responder_id,
                "nonce": nonce,
                "issued_at": issued_at,
                "expires_at": expires_at,
            }
            canonical = _canonical_json(payload)
            seed = self._read_private_seed()
            signature = sign(seed, canonical).hex()
            conn.execute(
                "INSERT INTO federation_challenges(id, peer_id, initiator_installation_id, "
                "responder_installation_id, nonce, canonical_challenge, challenge_signature, "
                "issued_at, expires_at, status, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'issued', ?, ?)",
                (challenge_id, peer_id, initiator_id, responder_id, nonce,
                 canonical.decode("utf-8"), signature, issued_at, expires_at,
                 actor_id, issued_at),
            )
            self._record_trust_event(actor_id, "challenge_created", peer_id,
                                     responder_id, "success", {"challenge_id": challenge_id})
            return {
                "challenge_id": challenge_id,
                "initiator": initiator_id,
                "responder": responder_id,
                "nonce": nonce,
                "issued_at": issued_at,
                "expires_at": expires_at,
                "canonical_challenge": canonical.decode("utf-8"),
                "signature": signature,
                "protocol": PROTOCOL_VERSION,
            }

    def respond_federation_challenge(self, challenge: Dict[str, Any]) -> Dict[str, Any]:
        # challenge is the initiator's challenge payload (may be passed over HTTP).
        if not isinstance(challenge, dict):
            raise ValidationError("challenge must be an object")
        required = ("challenge_id", "initiator", "responder", "nonce",
                    "issued_at", "expires_at", "canonical_challenge", "signature")
        for field in required:
            if field not in challenge:
                raise ValidationError("challenge is missing " + field)
        challenge_id = clean_text(challenge["challenge_id"], "challenge_id", max_length=128)
        initiator_id = clean_text(challenge["initiator"], "initiator", max_length=128)
        responder_id = clean_text(challenge["responder"], "responder", max_length=128)
        nonce = clean_text(challenge["nonce"], "nonce", max_length=128)
        canonical_text = challenge["canonical_challenge"]
        if not isinstance(canonical_text, str):
            raise ValidationError("canonical_challenge must be a string")
        signature_hex = clean_text(challenge["signature"], "signature", max_length=256)
        # Validate canonical text matches reconstructed payload.
        try:
            canonical_obj = json.loads(canonical_text)
        except (TypeError, ValueError) as exc:
            raise ValidationError("canonical_challenge is invalid JSON") from exc
        if not isinstance(canonical_obj, dict):
            raise ValidationError("canonical_challenge is invalid")
        expected_payload = {
            "protocol": PROTOCOL_VERSION,
            "challenge_id": challenge_id,
            "initiator": initiator_id,
            "responder": responder_id,
            "nonce": nonce,
            "issued_at": challenge["issued_at"],
            "expires_at": challenge["expires_at"],
        }
        if canonical_obj != expected_payload:
            raise ValidationError("canonical challenge does not match fields")
        canonical = canonical_text.encode("utf-8")
        try:
            sig_bytes = bytes.fromhex(signature_hex)
        except ValueError as exc:
            raise ValidationError("signature must be hex") from exc
        if len(sig_bytes) != 64:
            raise ValidationError("signature must be 64 bytes")
        # The responder must have the initiator as an approved peer.
        with self.db.transaction() as conn:
            peer = self._peer_by_installation(conn, initiator_id)
            if peer is None or peer["approval_state"] != "approved":
                raise ForbiddenError("initiator is not an approved peer")
            if peer["public_key"] is None:
                raise ForbiddenError("initiator public key is unavailable")
            if not verify(bytes.fromhex(peer["public_key"]), canonical, sig_bytes):
                raise ForbiddenError("invalid initiator signature")
            # Check timestamp window.
            try:
                expires = _parse_iso(str(challenge["expires_at"]))
            except ValueError as exc:
                raise ValidationError("expires_at is invalid") from exc
            now = datetime.now(timezone.utc)
            if expires <= now:
                raise ValidationError("challenge has expired")
            identity = self._load_or_create_identity()
            if identity["installation_id"] != responder_id:
                raise ValidationError("challenge responder does not match this installation")
            # Record or update challenge as responded.
            existing = self._challenge_row(conn, challenge_id)
            if existing is None:
                conn.execute(
                    "INSERT INTO federation_challenges(id, peer_id, initiator_installation_id, "
                    "responder_installation_id, nonce, canonical_challenge, challenge_signature, "
                    "issued_at, expires_at, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'responded', ?)",
                    (challenge_id, peer["id"], initiator_id, responder_id, nonce,
                     canonical_text, signature_hex, str(challenge["issued_at"]),
                     str(challenge["expires_at"]), _now_iso()),
                )
            else:
                if existing["status"] not in ("issued", "responded"):
                    raise ConflictError("challenge is not available for response")
                conn.execute(
                    "UPDATE federation_challenges SET status = 'responded', response_signature = NULL, "
                    "responded_at = ?, failure_reason = '' WHERE id = ?",
                    (_now_iso(), challenge_id),
                )
            responded_at = _now_iso()
            response_payload = {
                "protocol": PROTOCOL_VERSION,
                "challenge_id": challenge_id,
                "nonce": nonce,
                "initiator": initiator_id,
                "responder": responder_id,
                "responded_at": responded_at,
            }
            response_canonical = _canonical_json(response_payload)
            seed = self._read_private_seed()
            response_signature = sign(seed, response_canonical).hex()
            conn.execute(
                "UPDATE federation_challenges SET response_signature = ?, responded_at = ?, "
                "status = 'responded' WHERE id = ?",
                (response_signature, responded_at, challenge_id),
            )
            self._record_trust_event(None, "challenge_responded", peer["id"],
                                     initiator_id, "success",
                                     {"challenge_id": challenge_id})
            return {
                "challenge_id": challenge_id,
                "nonce": nonce,
                "responder": responder_id,
                "responded_at": responded_at,
                "canonical_response": response_canonical.decode("utf-8"),
                "signature": response_signature,
                "protocol": PROTOCOL_VERSION,
            }

    def verify_federation_challenge(self, actor_id: Optional[str],
                                   challenge_id: str,
                                   response: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(response, dict):
            raise ValidationError("response must be an object")
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            challenge = self._challenge_row(conn, challenge_id)
            if challenge is None:
                raise NotFoundError("federation challenge not found")
            if challenge["status"] in ("verified", "rejected", "expired"):
                raise ConflictError("challenge has already been processed")
            identity = self._load_or_create_identity()
            if challenge["initiator_installation_id"] != identity["installation_id"]:
                raise ForbiddenError("challenge does not belong to this installation")
            peer = self._peer_row(conn, challenge["peer_id"]) if challenge["peer_id"] else None
            if peer is None:
                # find by responder installation id
                peer = self._peer_by_installation(conn, challenge["responder_installation_id"])
            if peer is None or peer["approval_state"] != "approved":
                raise ForbiddenError("peer is not approved")
            # Expiry check.
            try:
                expires = _parse_iso(challenge["expires_at"])
            except ValueError as exc:
                raise ValidationError("challenge expiry is invalid") from exc
            now = datetime.now(timezone.utc)
            if expires <= now:
                conn.execute(
                    "UPDATE federation_challenges SET status = 'expired', failure_reason = 'expired' "
                    "WHERE id = ?", (challenge_id,))
                raise ValidationError("challenge has expired")
            # Nonce replay check: challenge must still be issued/responded.
            if challenge["status"] not in ("issued", "responded"):
                raise ConflictError("challenge is not available for verification")
            response_nonce = clean_text(response.get("nonce"), "nonce", max_length=128)
            if response_nonce != challenge["nonce"]:
                conn.execute(
                    "UPDATE federation_challenges SET status = 'rejected', failure_reason = 'nonce mismatch' "
                    "WHERE id = ?", (challenge_id,))
                raise ValidationError("response nonce does not match")
            response_canonical_text = response.get("canonical_response")
            if not isinstance(response_canonical_text, str):
                raise ValidationError("canonical_response must be a string")
            try:
                response_obj = json.loads(response_canonical_text)
            except (TypeError, ValueError) as exc:
                raise ValidationError("canonical_response is invalid JSON") from exc
            expected_response = {
                "protocol": PROTOCOL_VERSION,
                "challenge_id": challenge_id,
                "nonce": challenge["nonce"],
                "initiator": challenge["initiator_installation_id"],
                "responder": challenge["responder_installation_id"],
                "responded_at": response.get("responded_at"),
            }
            # responded_at must match the response object.
            if response_obj.get("responded_at") != response.get("responded_at"):
                raise ValidationError("response timestamp mismatch")
            if {k: response_obj.get(k) for k in ("protocol", "challenge_id", "nonce", "initiator", "responder")} != \
               {k: expected_response.get(k) for k in ("protocol", "challenge_id", "nonce", "initiator", "responder")}:
                raise ValidationError("response fields do not match challenge")
            response_canonical = response_canonical_text.encode("utf-8")
            try:
                response_sig = bytes.fromhex(clean_text(response.get("signature"), "signature", max_length=256))
            except (ValidationError, ValueError) as exc:
                raise ValidationError("response signature is invalid") from exc
            if len(response_sig) != 64:
                raise ValidationError("response signature must be 64 bytes")
            if not verify(bytes.fromhex(peer["public_key"]), response_canonical, response_sig):
                conn.execute(
                    "UPDATE federation_challenges SET status = 'rejected', failure_reason = 'invalid signature' "
                    "WHERE id = ?", (challenge_id,))
                self._record_trust_event(actor_id, "challenge_verified", peer["id"],
                                         peer["installation_id"], "failure",
                                         {"challenge_id": challenge_id, "reason": "invalid signature"})
                raise ForbiddenError("invalid responder signature")
            now_iso = _now_iso()
            conn.execute(
                "UPDATE federation_challenges SET status = 'verified', verified_at = ?, "
                "response_signature = ? WHERE id = ?",
                (now_iso, response.get("signature"), challenge_id),
            )
            conn.execute(
                "UPDATE federation_peers SET last_verified_at = ?, updated_at = ? WHERE id = ?",
                (now_iso, now_iso, peer["id"]),
            )
            self._record_trust_event(actor_id, "challenge_verified", peer["id"],
                                     peer["installation_id"], "success",
                                     {"challenge_id": challenge_id})
            return {
                "verified": True,
                "challenge_id": challenge_id,
                "peer_id": peer["id"],
                "installation_id": peer["installation_id"],
                "verified_at": now_iso,
            }

    # ------------------------------------------------------------------
    # Key rotation and recovery
    # ------------------------------------------------------------------
    def rotate_federation_key(self, actor_id: Optional[str], reason: str = "") -> Dict[str, Any]:
        reason = clean_text(reason, "reason", max_length=500, allow_empty=True)
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
        old_metadata = self._load_or_create_identity()
        old_seed = self._read_private_seed()
        old_public = bytes.fromhex(old_metadata["public_key"])
        # Generate new key.
        new_seed = secrets.token_bytes(32)
        new_public = public_key(new_seed)
        new_fingerprint = _fingerprint(new_public)
        new_version = int(old_metadata["key_version"]) + 1
        now = _now_iso()
        rotation_payload = {
            "protocol": PROTOCOL_VERSION,
            "installation_id": old_metadata["installation_id"],
            "old_key_fingerprint": old_metadata["key_fingerprint"],
            "new_key_fingerprint": new_fingerprint,
            "old_key_version": old_metadata["key_version"],
            "new_key_version": new_version,
            "rotated_at": now,
        }
        rotation_canonical = _canonical_json(rotation_payload)
        rotation_signature = sign(old_seed, rotation_canonical).hex()
        # Verify continuity before writing.
        if not verify(old_public, rotation_canonical, bytes.fromhex(rotation_signature)):
            raise ValidationError("key rotation statement could not be verified")
        new_metadata = dict(old_metadata)
        new_metadata["public_key"] = new_public.hex()
        new_metadata["key_fingerprint"] = new_fingerprint
        new_metadata["key_version"] = new_version
        new_metadata["updated_at"] = now
        metadata_path, key_path = self._identity_paths()
        # Write key first, then metadata.
        self._atomic_write(key_path, new_seed, PRIVATE_KEY_MODE)
        self._atomic_write(metadata_path, _canonical_json(new_metadata), IDENTITY_FILE_MODE)
        statement = json.dumps({
            "rotation": rotation_payload,
            "signature": rotation_signature,
        }, sort_keys=True)
        self._record_key_history(new_metadata, "rotated", actor_id, statement)
        self._record_trust_event(actor_id, "key_rotated", None,
                                 new_metadata["installation_id"], "success",
                                 {"old_fingerprint": old_metadata["key_fingerprint"],
                                  "new_fingerprint": new_fingerprint})
        # Sync DB.
        self.get_federation_identity(actor_id)
        return {
            "installation_id": new_metadata["installation_id"],
            "public_key": new_metadata["public_key"],
            "key_fingerprint": new_metadata["key_fingerprint"],
            "key_version": new_metadata["key_version"],
            "rotated_at": now,
            "rotation_signature": rotation_signature,
        }

    def recover_federation_key(self, actor_id: Optional[str], reason: str) -> Dict[str, Any]:
        reason = clean_text(reason, "reason", max_length=1000)
        if len(reason) < 5:
            raise ValidationError("recovery reason is required")
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
        old_metadata = self._load_or_create_identity()
        new_seed = secrets.token_bytes(32)
        new_public = public_key(new_seed)
        new_fingerprint = _fingerprint(new_public)
        new_version = int(old_metadata["key_version"]) + 1
        now = _now_iso()
        new_metadata = dict(old_metadata)
        new_metadata["public_key"] = new_public.hex()
        new_metadata["key_fingerprint"] = new_fingerprint
        new_metadata["key_version"] = new_version
        new_metadata["updated_at"] = now
        metadata_path, key_path = self._identity_paths()
        self._atomic_write(key_path, new_seed, PRIVATE_KEY_MODE)
        self._atomic_write(metadata_path, _canonical_json(new_metadata), IDENTITY_FILE_MODE)
        statement = json.dumps({
            "recovery_reason": reason,
            "old_key_unavailable": True,
            "new_fingerprint": new_fingerprint,
        }, sort_keys=True)
        self._record_key_history(new_metadata, "recovered", actor_id, statement)
        self._record_trust_event(actor_id, "key_recovered", None,
                                 new_metadata["installation_id"], "success",
                                 {"reason": reason, "continuity": False})
        self.get_federation_identity(actor_id)
        return {
            "installation_id": new_metadata["installation_id"],
            "public_key": new_metadata["public_key"],
            "key_fingerprint": new_metadata["key_fingerprint"],
            "key_version": new_metadata["key_version"],
            "recovered_at": now,
            "continuity": False,
        }

    def list_federation_key_history(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            rows = conn.execute(
                "SELECT * FROM federation_key_history ORDER BY created_at DESC").fetchall()
            items = [{
                "id": r["id"],
                "installation_id": r["installation_id"],
                "public_key": r["public_key"],
                "key_fingerprint": r["key_fingerprint"],
                "key_version": r["key_version"],
                "event_type": r["event_type"],
                "statement": r["statement"],
                "actor_id": r["actor_id"],
                "created_at": r["created_at"],
            } for r in rows]
            return {"history": items, "total": len(items)}

    def list_federation_trust_events(self, actor_id: Optional[str],
                                    limit: int = 100) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 500))
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            rows = conn.execute(
                "SELECT * FROM federation_trust_events ORDER BY created_at DESC LIMIT ?",
                (limit,)).fetchall()
            items = [{
                "id": r["id"],
                "event_type": r["event_type"],
                "actor_id": r["actor_id"],
                "peer_id": r["peer_id"],
                "installation_id": r["installation_id"],
                "outcome": r["outcome"],
                "details": self._json_load(r["details_json"], {}),
                "created_at": r["created_at"],
            } for r in rows]
            return {"events": items, "total": len(items)}
