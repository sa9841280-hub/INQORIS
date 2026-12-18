"""Controlled knowledge export and import for federation."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from .security import clean_text
from chaosmind.trust.ed25519 import sign, verify

TRANSFER_FORMAT = "chaosmind-knowledge-transfer/1"
MAX_PACKAGE_BYTES = 1_000_000
MAX_FIELD_CHARS = 200_000


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_id(value: str) -> str:
    if not isinstance(value, str):
        raise ValidationError("id must be a string")
    value = value.strip()
    if not value or len(value) > 128:
        raise ValidationError("id is invalid")
    if not all(c.isalnum() or c in "-_" for c in value):
        raise ValidationError("id contains unsafe characters")
    return value


class FederationTransferManager:
    """Isolated export/import helper. It does not modify platform databases."""

    def __init__(self, service: Any = None, quarantine_root: Optional[str] = None):
        self.service = service
        if quarantine_root is None:
            if service is not None and getattr(service, "storage", None) is not None and hasattr(service.storage, "root"):
                quarantine_root = os.path.join(service.storage.root, "federation_quarantine")
            elif service is not None and getattr(service.db, "path", None) and service.db.path != ":memory:":
                quarantine_root = os.path.join(os.path.dirname(os.path.abspath(service.db.path)), "federation_quarantine")
            else:
                quarantine_root = os.path.join(tempfile.gettempdir(), "chaosmind_federation_quarantine")
        self.quarantine_root = quarantine_root
        os.makedirs(self.quarantine_root, exist_ok=True)
        self._index_path = os.path.join(self.quarantine_root, "quarantine_index.json")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _identity_dir(self) -> str:
        if self.service is not None:
            storage = getattr(self.service, "storage", None)
            if storage is not None and hasattr(storage, "root"):
                return os.path.join(storage.root, "federation_identity")
            if getattr(self.service.db, "path", None) and self.service.db.path != ":memory:":
                return os.path.join(os.path.dirname(os.path.abspath(self.service.db.path)), "federation_identity")
        return os.path.join(tempfile.gettempdir(), "chaosmind_federation_identity")

    def _read_seed(self) -> bytes:
        key_path = os.path.join(self._identity_dir(), "installation.key")
        try:
            with open(key_path, "rb") as stream:
                seed = stream.read()
        except OSError as exc:
            raise ValidationError("federation private key is unavailable") from exc
        if not isinstance(seed, (bytes, bytearray)) or len(seed) != 32:
            raise ValidationError("federation private key is invalid")
        return bytes(seed)

    def _load_index(self) -> List[Dict[str, Any]]:
        if not os.path.isfile(self._index_path):
            return []
        try:
            with open(self._index_path, "r", encoding="utf-8") as stream:
                data = json.load(stream)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise ValidationError("quarantine index is unreadable") from exc
        if not isinstance(data, list):
            raise ValidationError("quarantine index is invalid")
        return data

    def _save_index(self, records: List[Dict[str, Any]]) -> None:
        directory = os.path.dirname(self._index_path)
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(records, stream, sort_keys=True, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, self._index_path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _peer_by_installation(self, installation_id: str,
                              actor_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if self.service is None:
            return None
        try:
            peers = self.service.list_federation_peers(actor_id).get("peers", [])
        except Exception:
            return None
        for peer in peers:
            if peer.get("installation_id") == installation_id:
                return peer
        return None

    def _peer_row_by_id(self, peer_id: str):
        if self.service is None:
            return None
        try:
            with self.service.db.transaction() as conn:
                return self.service._peer_row(conn, peer_id)
        except Exception:
            return None

    def _peer_dict(self, row: Any) -> Optional[Dict[str, Any]]:
        if row is None:
            return None
        if self.service is not None and hasattr(self.service, "_peer_dict"):
            try:
                return self.service._peer_dict(row)
            except Exception:
                pass
        return dict(row)

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    def export_knowledge(self, actor_id: str, knowledge_id: str,
                         target_peer_installation_id: str,
                         verified_peer_id: Optional[str] = None) -> Dict[str, Any]:
        if self.service is None:
            raise ValidationError("service is required for export")
        knowledge = self.service.get_knowledge(actor_id, knowledge_id)
        if not isinstance(knowledge, dict):
            raise ValidationError("knowledge record is invalid")
        provenance = self.service.get_knowledge_provenance(actor_id, knowledge_id)
        try:
            relationships = self.service.list_knowledge_relationships(actor_id, knowledge_id).get("relationships", [])
        except Exception:
            relationships = provenance.get("relationships", [])
        if verified_peer_id is not None:
            row = self._peer_row_by_id(verified_peer_id)
            if row is None:
                raise NotFoundError("target peer is not registered")
            if row["approval_state"] != "approved":
                raise ForbiddenError("target peer is not approved")
            if row["revoked_at"]:
                raise ForbiddenError("target peer is revoked")
            if row["installation_id"] != target_peer_installation_id:
                raise ValidationError("verified requester installation mismatch")
            peer = self._peer_dict(row)
        else:
            peer = self._peer_by_installation(target_peer_installation_id, actor_id)
            if peer is None:
                raise NotFoundError("target peer is not registered")
            if peer.get("approval_state") != "approved":
                raise ForbiddenError("target peer is not approved")
        identity = self.service.get_federation_identity(actor_id)
        warnings: List[str] = []
        if not knowledge.get("source_project"):
            warnings.append("missing_source_project")
        if not knowledge.get("author"):
            warnings.append("missing_author")
        if knowledge.get("source_version") is None:
            warnings.append("missing_source_version")
        # Provenance check.
        if not provenance.get("versions"):
            warnings.append("missing_version_history")
        package_id = secrets.token_hex(16)
        created_at = _now_iso()
        content_obj = {
            "knowledge": knowledge,
            "provenance": provenance,
            "relationships": relationships,
        }
        content_canonical = _canonical_json(content_obj)
        content_hash = _sha256_bytes(content_canonical)
        package = {
            "format": TRANSFER_FORMAT,
            "package_id": package_id,
            "created_at": created_at,
            "exporter": {
                "installation_id": identity["installation_id"],
                "public_key": identity["public_key"],
                "key_fingerprint": identity["key_fingerprint"],
                "key_version": identity["key_version"],
            },
            "target_peer": {
                "installation_id": target_peer_installation_id,
            },
            "source": {
                "knowledge_id": knowledge.get("id"),
                "source_project_id": (knowledge.get("source_project") or {}).get("id"),
                "source_version": knowledge.get("source_version"),
                "validation_status": knowledge.get("validation_status"),
            },
            "content_hash": content_hash,
            "knowledge": knowledge,
            "provenance": provenance,
            "relationships": relationships,
            "warnings": warnings,
        }
        hash_fields = {"signature", "package_hash", "integrity"}
        package_canonical = _canonical_json({k: v for k, v in package.items() if k not in hash_fields})
        package["package_hash"] = _sha256_bytes(package_canonical)
        package["integrity"] = {
            "content_hash": content_hash,
            "package_hash": package["package_hash"],
            "algorithm": "sha256",
        }
        seed = self._read_seed()
        if identity["installation_id"] != self.service.get_federation_identity(actor_id)["installation_id"]:
            raise ValidationError("identity mismatch")
        signature = sign(seed, package_canonical).hex()
        package["signature"] = signature
        return package

    # ------------------------------------------------------------------
    # Import / quarantine
    # ------------------------------------------------------------------
    def import_package(self, actor_id: str, package: Any,
                       verified_peer_id: Optional[str] = None) -> Dict[str, Any]:
        imported_at = _now_iso()
        errors: List[str] = []
        warnings: List[str] = []
        status = "accepted_quarantine"
        duplicate_package = False
        duplicate_source = False
        version_conflict = False
        package_id = None
        source_installation_id = None
        source_knowledge_id = None
        source_version = None

        # Basic structure.
        if not isinstance(package, dict):
            return self._reject(imported_at, "package must be an object", [])
        if package.get("format") != TRANSFER_FORMAT:
            return self._reject(imported_at, "unsupported package format", [])
        try:
            package_id = _safe_id(package.get("package_id"))
        except ValidationError as exc:
            return self._reject(imported_at, str(exc), [])
        # Size check.
        serialized = _canonical_json(package)
        if len(serialized) > MAX_PACKAGE_BYTES:
            return self._reject(imported_at, "package exceeds size limit", [])
        # Required fields.
        for field in ("created_at", "exporter", "target_peer", "source", "knowledge", "provenance",
                      "content_hash", "package_hash", "signature"):
            if field not in package:
                errors.append("missing field: " + field)
        if errors:
            return self._reject(imported_at, "; ".join(errors), errors)

        exporter = package.get("exporter")
        if not isinstance(exporter, dict):
            return self._reject(imported_at, "exporter must be an object", [])
        target_peer = package.get("target_peer")
        if not isinstance(target_peer, dict):
            return self._reject(imported_at, "target_peer must be an object", [])
        target_installation_id = target_peer.get("installation_id")
        try:
            target_installation_id = clean_text(target_installation_id, "target_installation_id", max_length=128)
        except ValidationError as exc:
            return self._reject(imported_at, str(exc), [])
        if len(target_installation_id) < 16:
            return self._reject(imported_at, "target installation id is invalid", [])
        source = package.get("source")
        if not isinstance(source, dict):
            return self._reject(imported_at, "source must be an object", [])
        knowledge = package.get("knowledge")
        if not isinstance(knowledge, dict):
            return self._reject(imported_at, "knowledge must be an object", [])

        source_installation_id = exporter.get("installation_id")
        if not isinstance(source_installation_id, str):
            return self._reject(imported_at, "exporter installation id is invalid", [])
        # Target installation binding: verify against trusted local identity.
        if verified_peer_id is not None:
            try:
                with self.service.db.transaction() as conn:
                    ident_row = conn.execute(
                        "SELECT installation_id FROM federation_installations LIMIT 1").fetchone()
            except Exception:
                ident_row = None
            if ident_row is None:
                return self._reject(imported_at, "local installation identity is unavailable", [])
            local_identity = {"installation_id": ident_row[0]}
        else:
            try:
                local_identity = self.service.get_federation_identity(actor_id)
            except Exception:
                return self._reject(imported_at, "local installation identity is unavailable", [])
        if not isinstance(local_identity, dict) or not isinstance(local_identity.get("installation_id"), str):
            return self._reject(imported_at, "local installation identity is invalid", [])
        if local_identity["installation_id"] != target_installation_id:
            return self._reject(imported_at, "package is not intended for this installation", [])
        source_knowledge_id = source.get("source_knowledge_id") or knowledge.get("id")
        source_version = source.get("source_version")
        if source_version is None:
            source_version = knowledge.get("source_version")

        # Integrity checks.
        hash_fields = {"signature", "package_hash", "integrity"}
        package_without_signature = {k: v for k, v in package.items() if k not in hash_fields}
        canonical = _canonical_json(package_without_signature)
        computed_package_hash = _sha256_bytes(canonical)
        if computed_package_hash != package.get("package_hash"):
            errors.append("package hash mismatch")
        # content hash
        content_obj = {
            "knowledge": knowledge,
            "provenance": package.get("provenance"),
            "relationships": package.get("relationships", []),
        }
        computed_content_hash = _sha256_bytes(_canonical_json(content_obj))
        if computed_content_hash != package.get("content_hash"):
            errors.append("content hash mismatch")

        # Peer trust checks.
        if verified_peer_id is not None:
            row = self._peer_row_by_id(verified_peer_id)
            if row is None:
                errors.append("exporter is not a registered peer")
                peer = None
            else:
                peer = self._peer_dict(row)
                if peer["approval_state"] != "approved":
                    errors.append("exporter peer is not approved")
                if peer["revoked_at"]:
                    errors.append("exporter peer is revoked")
                if peer["installation_id"] != source_installation_id:
                    errors.append("exporter peer installation mismatch")
                if peer.get("public_key") != exporter.get("public_key"):
                    errors.append("exporter public key does not match registered peer")
                if peer.get("key_fingerprint") != exporter.get("key_fingerprint"):
                    errors.append("exporter fingerprint does not match registered peer")
        else:
            peer = self._peer_by_installation(source_installation_id, actor_id)
            if peer is None:
                errors.append("exporter is not a registered peer")
            else:
                if peer.get("approval_state") != "approved":
                    errors.append("exporter peer is not approved")
                if peer.get("revoked_at"):
                    errors.append("exporter peer is revoked")
                if peer.get("public_key") != exporter.get("public_key"):
                    errors.append("exporter public key does not match registered peer")
                if peer.get("key_fingerprint") != exporter.get("key_fingerprint"):
                    errors.append("exporter fingerprint does not match registered peer")

        # Signature verification.
        try:
            signature = bytes.fromhex(clean_text(package.get("signature"), "signature", max_length=256))
        except Exception:
            errors.append("signature is invalid")
            signature = None
        if signature is not None and len(signature) != 64:
            errors.append("signature length is invalid")
        if peer is not None and signature is not None and len(signature) == 64:
            pub_hex = peer.get("public_key")
            if not pub_hex:
                errors.append("peer public key is unavailable")
            else:
                try:
                    pub_bytes = bytes.fromhex(pub_hex)
                except ValueError:
                    errors.append("peer public key is invalid")
                    pub_bytes = None
                if pub_bytes is not None and not verify(pub_bytes, canonical, signature):
                    errors.append("signature verification failed")

        # Duplicate detection.
        index = self._load_index()
        for record in index:
            if record.get("package_id") == package_id:
                duplicate_package = True
                warnings.append("duplicate package id")
            if (record.get("source_installation_id") == source_installation_id and
                    record.get("source_knowledge_id") == source_knowledge_id):
                duplicate_source = True
                if record.get("source_version") == source_version:
                    warnings.append("duplicate source knowledge and version")
                else:
                    version_conflict = True
                    warnings.append("source version conflict")

        # Provenance warnings.
        if not package.get("provenance"):
            warnings.append("missing provenance")
        if not (knowledge.get("source_project")):
            warnings.append("missing source project")
        if knowledge.get("source_version") is None:
            warnings.append("missing source version")

        if errors:
            status = "rejected"
        elif warnings:
            status = "valid_with_warnings"
        else:
            status = "accepted_quarantine"

        # Store package and report if not rejected.
        report = {
            "package_id": package_id,
            "imported_at": imported_at,
            "status": status,
            "warnings": warnings,
            "errors": errors,
            "duplicate_package": duplicate_package,
            "duplicate_source": duplicate_source,
            "version_conflict": version_conflict,
            "exporter_installation_id": source_installation_id,
            "source_knowledge_id": source_knowledge_id,
            "source_version": source_version,
            "source_validation_status": source.get("validation_status"),
        }

        if status != "rejected" and not duplicate_package:
            # Write package to quarantine storage.
            safe_name = package_id + ".json"
            target_path = os.path.join(self.quarantine_root, safe_name)
            # Ensure path stays inside root.
            real_root = os.path.realpath(self.quarantine_root)
            real_target = os.path.realpath(target_path)
            if os.path.commonpath([real_root, real_target]) != real_root:
                return self._reject(imported_at, "unsafe quarantine path", ["unsafe path"])
            fd, tmp = tempfile.mkstemp(dir=self.quarantine_root, prefix=".tmp-")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump(package, stream, sort_keys=True)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(tmp, target_path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                return self._reject(imported_at, "failed to store quarantined package", ["storage failure"])
            # Update index.
            record = {
                "package_id": package_id,
                "stored_path": safe_name,
                "imported_at": imported_at,
                "status": status,
                "source_installation_id": source_installation_id,
                "source_knowledge_id": source_knowledge_id,
                "source_version": source_version,
                "duplicate_package": duplicate_package,
                "duplicate_source": duplicate_source,
                "version_conflict": version_conflict,
                "warnings": warnings,
            }
            index.append(record)
            self._save_index(index)

        # Audit record in quarantine (JSONL).
        audit_path = os.path.join(self.quarantine_root, "import_audit.jsonl")
        try:
            with open(audit_path, "a", encoding="utf-8") as stream:
                stream.write(json.dumps(report, sort_keys=True) + "\n")
        except OSError:
            warnings.append("audit write failed")

        return report

    def _reject(self, imported_at: str, message: str, errors: List[str]) -> Dict[str, Any]:
        return {
            "package_id": None,
            "imported_at": imported_at,
            "status": "rejected",
            "warnings": [],
            "errors": errors if errors else [message],
            "duplicate_package": False,
            "duplicate_source": False,
            "version_conflict": False,
            "exporter_installation_id": None,
            "source_knowledge_id": None,
            "source_version": None,
            "source_validation_status": None,
        }

    # ------------------------------------------------------------------
    # Inspection helpers
    # ------------------------------------------------------------------
    def list_quarantined(self) -> List[Dict[str, Any]]:
        return self._load_index()

    def get_quarantined_package(self, package_id: str) -> Dict[str, Any]:
        package_id = _safe_id(package_id)
        path = os.path.join(self.quarantine_root, package_id + ".json")
        real_root = os.path.realpath(self.quarantine_root)
        real_path = os.path.realpath(path)
        if os.path.commonpath([real_root, real_path]) != real_root:
            raise ValidationError("unsafe path")
        if not os.path.isfile(path):
            raise NotFoundError("quarantined package not found")
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
        if not isinstance(data, dict):
            raise ValidationError("quarantined package is invalid")
        return data
