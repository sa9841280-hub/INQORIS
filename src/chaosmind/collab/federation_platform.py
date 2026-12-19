"""Platform integration for federation transfer and quarantine review."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from .base import PlatformBase
from .errors import ForbiddenError, NotFoundError, ValidationError
from .federation_transfer import FederationTransferManager
from .knowledge import VALIDATION_STATUSES


class FederationPlatformMixin(PlatformBase):
    def _federation_manager(self) -> FederationTransferManager:
        return FederationTransferManager(self)

    def _is_federation_admin(self, conn: Any, actor_id: Optional[str]) -> bool:
        actor = self._require_actor(conn, actor_id)
        row = conn.execute(
            "SELECT 1 FROM federation_administrators WHERE user_id = ?", (actor["id"],)
        ).fetchone()
        if row is not None:
            return True
        # First-run bootstrap: if no administrators exist, the first authenticated
        # user to initialize federation becomes the installation administrator.
        count = conn.execute("SELECT COUNT(*) AS c FROM federation_administrators").fetchone()["c"]
        if count == 0:
            conn.execute(
                "INSERT INTO federation_administrators(user_id, granted_by, created_at) VALUES (?, ?, ?)",
                (actor["id"], actor["id"], self.now_iso()),
            )
            return True
        return False

    def _require_federation_admin(self, conn: Any, actor_id: Optional[str]) -> Any:
        actor = self._require_actor(conn, actor_id)
        if not self._is_federation_admin(conn, actor["id"]):
            raise ForbiddenError("federation administration is required")
        return actor

    def initialize_federation_identity(self, actor_id: Optional[str] = None,
                                      display_name: str = "",
                                      endpoint: str = "") -> Dict[str, Any]:
        result = self.get_federation_identity(actor_id) if False else None
        # delegate to FederationMixin method
        identity = super().initialize_federation_identity(actor_id, display_name=display_name, endpoint=endpoint)
        conn = self.db.connect()
        try:
            self._require_actor(conn, actor_id)
            self._is_federation_admin(conn, actor_id)
            conn.commit()
        finally:
            conn.commit()
        return identity

    def list_federation_administrators(self, actor_id: str) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
            rows = conn.execute("SELECT * FROM federation_administrators ORDER BY created_at").fetchall()
            return {"administrators": [dict(r) for r in rows]}
        finally:
            conn.commit()

    def grant_federation_admin(self, actor_id: str, user_id: str) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
            target = self._user_row(conn, user_id)
            if target is None or not target["is_active"]:
                raise NotFoundError("user not found")
            conn.execute(
                "INSERT OR IGNORE INTO federation_administrators(user_id, granted_by, created_at) VALUES (?, ?, ?)",
                (user_id, actor_id, self.now_iso()),
            )
            conn.commit()
            return {"user_id": user_id, "granted": True}
        finally:
            conn.commit()

    def revoke_federation_admin(self, actor_id: str, user_id: str) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
            if user_id == actor_id:
                raise ValidationError("cannot revoke your own federation administration")
            conn.execute("DELETE FROM federation_administrators WHERE user_id = ?", (user_id,))
            conn.commit()
            return {"user_id": user_id, "revoked": True}
        finally:
            conn.commit()

    def export_federation_knowledge(self, actor_id: str, knowledge_id: str,
                                   target_peer_installation_id: str) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            self._require_actor(conn, actor_id)
        finally:
            conn.commit()
        package = self._federation_manager().export_knowledge(
            actor_id, knowledge_id, target_peer_installation_id)
        # audit event
        conn = self.db.connect()
        try:
            conn.execute(
                "INSERT INTO federation_import_audit_events(id, import_record_id, event_type, actor_id, outcome, details_json, created_at) VALUES (?, NULL, ?, ?, ?, ?, ?)",
                (self.new_id(), "federation_export_generated", actor_id, "success",
                 json.dumps({"package_id": package["package_id"],
                            "target_peer": target_peer_installation_id}, sort_keys=True),
                 self.now_iso()),
            )
            conn.commit()
        finally:
            conn.commit()
        return package

    def _transport_system_actor_id(self) -> Optional[str]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                "SELECT id FROM users WHERE id = ?",
                ("system:federation-transport",),
            ).fetchone()
            if row is None:
                raise ValidationError("transport system actor is missing")
            return row[0]
        finally:
            conn.commit()

    @staticmethod
    def _import_inspection(report: Dict[str, Any],
                           package: Dict[str, Any]) -> Dict[str, Any]:
        # Backward-compatible inspection payload: keep the report fields at
        # the top level (older readers) and add the inspected knowledge
        # payload under "knowledge".
        inspection: Dict[str, Any] = dict(report)
        inspection["report"] = report
        knowledge = package.get("knowledge") if isinstance(package, dict) else None
        if isinstance(knowledge, dict):
            inspection["knowledge"] = knowledge
        return inspection

    def _import_provenance_metadata(self, knowledge: Any,
                                    rec: Dict[str, Any]) -> Dict[str, Any]:
        # Merge the exported knowledge metadata with the import provenance.
        merged: Dict[str, Any] = {}
        if isinstance(knowledge, dict):
            payload_metadata = knowledge.get("metadata")
            if not isinstance(payload_metadata, dict):
                payload_metadata = knowledge.get("metadata_json")
            if isinstance(payload_metadata, dict):
                merged.update(payload_metadata)
        merged["imported_from_installation"] = rec["exporter_installation_id"]
        merged["source_knowledge_id"] = rec["source_knowledge_id"]
        merged["source_validation_status"] = rec["source_validation_status"]
        merged["import_record_id"] = rec["id"]
        return merged

    def submit_federation_import(self, actor_id: str, package: Any,
                                target_project_reference: Optional[str] = None,
                                *, verified_peer_id: Optional[str] = None) -> Dict[str, Any]:
        if verified_peer_id is None:
            conn = self.db.connect()
            try:
                self._require_actor(conn, actor_id)
            finally:
                conn.commit()

        # Idempotency: if package already recorded, return existing.
        package_id = None
        if isinstance(package, dict):
            package_id = package.get("package_id")
        if package_id:
            conn = self.db.connect()
            try:
                row = conn.execute(
                    "SELECT * FROM federation_import_records WHERE package_id = ?", (package_id,)
                ).fetchone()
                if row is not None:
                    return self._import_record_to_report(dict(row))
            finally:
                conn.commit()

        manager = self._federation_manager()
        report = manager.import_package(
            actor_id, package, verified_peer_id=verified_peer_id)
        if verified_peer_id is not None:
            report["sender_peer_id"] = verified_peer_id

        # Store DB record unless rejected due to malformed package with no id.
        if report.get("package_id") is None:
            conn = self.db.connect()
            try:
                conn.execute(
                    "INSERT INTO federation_import_audit_events(id, import_record_id, event_type, actor_id, outcome, details_json, created_at) VALUES (?, NULL, ?, ?, ?, ?, ?)",
                    (self.new_id(), "federation_import_received", actor_id, "rejected",
                     json.dumps({"errors": report.get("errors", [])}, sort_keys=True), self.now_iso()),
                )
                conn.commit()
            finally:
                conn.commit()
            return report

        status = "ready_for_review" if report["status"] in ("accepted_quarantine", "valid_with_warnings") else "rejected"
        target_project_id = None
        if target_project_reference:
            conn = self.db.connect()
            try:
                proj = self._project_row(conn, target_project_reference)
                if proj is not None:
                    target_project_id = proj["id"]
            finally:
                conn.commit()

        now = self.now_iso()
        conn = self.db.connect()
        try:
            try:
                conn.execute(
                    """INSERT INTO federation_import_records(
                        id, package_id, exporter_installation_id, source_knowledge_id, source_version,
                        source_validation_status, package_hash, content_hash, status, target_project_id,
                        inspection_json, warnings_json, errors_json, quarantine_path, imported_by,
                        imported_at, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        self.new_id(), report["package_id"], report["exporter_installation_id"],
                        report["source_knowledge_id"], str(report["source_version"]) if report["source_version"] is not None else None,
                        report.get("source_validation_status", ""),
                        package.get("package_hash", ""), package.get("content_hash", ""),
                        status, target_project_id,
                        json.dumps(self._import_inspection(report, package), sort_keys=True), json.dumps(report.get("warnings", [])),
                        json.dumps(report.get("errors", [])), report["package_id"] + ".json",
                        (self._transport_system_actor_id() if verified_peer_id is not None else actor_id),
                        report["imported_at"], now, now,
                    ),
                )
            except Exception:
                # Duplicate package race; fetch existing.
                row = conn.execute(
                    "SELECT * FROM federation_import_records WHERE package_id = ?", (report["package_id"],)
                ).fetchone()
                if row is not None:
                    conn.commit()
                    return self._import_record_to_report(dict(row))
                raise
            # audit event
            conn.execute(
                "INSERT INTO federation_import_audit_events(id, import_record_id, event_type, actor_id, outcome, details_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self.new_id(), None, "federation_import_received", actor_id,
                 "success" if status == "ready_for_review" else "rejected",
                 json.dumps({"package_id": report["package_id"], "status": status}, sort_keys=True), now),
            )
            conn.commit()
        finally:
            conn.commit()

        # update audit event with record id
        conn = self.db.connect()
        try:
            row = conn.execute(
                "SELECT id FROM federation_import_records WHERE package_id = ?", (report["package_id"],)
            ).fetchone()
            if row is not None:
                conn.execute(
                    "UPDATE federation_import_audit_events SET import_record_id = ? WHERE import_record_id IS NULL AND event_type = ?",
                    (row["id"], "federation_import_received"),
                )
                conn.commit()
        finally:
            conn.commit()

        report["db_status"] = status
        return report

    def list_federation_imports(self, actor_id: str, status: Optional[str] = None) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
            if status:
                rows = conn.execute(
                    "SELECT * FROM federation_import_records WHERE status = ? ORDER BY imported_at DESC", (status,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM federation_import_records ORDER BY imported_at DESC"
                ).fetchall()
            return {"imports": [self._import_record_to_report(dict(r)) for r in rows]}
        finally:
            conn.commit()

    def get_federation_import(self, actor_id: str, import_id: str) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM federation_import_records WHERE id = ?", (import_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("import record not found")
            return self._import_record_to_report(dict(row))
        finally:
            conn.commit()

    def approve_federation_import(self, actor_id: str, import_id: str,
                                target_project_reference: Optional[str] = None) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            actor = self._require_federation_admin(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM federation_import_records WHERE id = ?", (import_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("import record not found")
            rec = dict(row)
            if rec["status"] not in ("ready_for_review", "quarantined"):
                raise ValidationError("import is not ready for approval")
            # optional local knowledge creation
            local_knowledge_id = rec.get("local_knowledge_id")
            target_project_id = rec.get("target_project_id")
            if target_project_reference:
                proj = self._project_row(conn, target_project_reference)
                if proj is not None:
                    target_project_id = proj["id"]
            if (target_project_id is None
                    and rec.get("imported_by") == "system:federation-transport"):
                raise ValidationError(
                    "target project required to approve transport import")
            if target_project_id is not None:
                project = conn.execute("SELECT * FROM projects WHERE id = ?", (target_project_id,)).fetchone()
                if project is not None and self._project_role(conn, project, actor["id"]) in ("admin", "owner"):
                    # create local imported representation
                    import json as _json
                    inspection = self._json_load(rec.get("inspection_json"), {})
                    knowledge = inspection.get("knowledge", {}) if isinstance(inspection, dict) else {}
                    local_knowledge_id = self.new_id()
                    validation_status = "human_authored"
                    if isinstance(knowledge, dict):
                        candidate = knowledge.get("validation_status")
                        if isinstance(candidate, str) and candidate in VALIDATION_STATUSES:
                            validation_status = candidate
                    conn.execute(
                        """INSERT INTO knowledge_assets(
                            id, source_project_id, source_artifact_id, source_investigation_id,
                            source_version, asset_type, title, description, content_text,
                            metadata_json, author_id, validation_status, ai_generated, visibility,
                            created_at, updated_at)
                           VALUES (?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'project', ?, ?)""",
                        (
                            local_knowledge_id,
                            target_project_id,
                            rec.get("source_version"),
                            knowledge.get("asset_type", "domain_knowledge") if isinstance(knowledge, dict) else "domain_knowledge",
                            (knowledge.get("title", "Imported knowledge") if isinstance(knowledge, dict) else "Imported knowledge"),
                            (knowledge.get("description", "") if isinstance(knowledge, dict) else ""),
                            (knowledge.get("content_text") if isinstance(knowledge, dict) else None),
                            self._metadata_json(self._import_provenance_metadata(knowledge, rec)),
                            actor["id"],
                            validation_status,
                            self.now_iso(),
                            self.now_iso(),
                        ),
                    )
            now = self.now_iso()
            conn.execute(
                """UPDATE federation_import_records
                   SET status = 'approved', approved_by = ?, approved_at = ?,
                       target_project_id = ?, local_knowledge_id = ?, updated_at = ?
                   WHERE id = ?""",
                (actor["id"], now, target_project_id, local_knowledge_id, now, import_id),
            )
            conn.execute(
                "INSERT INTO federation_import_audit_events(id, import_record_id, event_type, actor_id, outcome, details_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self.new_id(), import_id, "federation_import_approved", actor["id"], "success",
                 json.dumps({"local_knowledge_id": local_knowledge_id}, sort_keys=True), now),
            )
            conn.commit()
            return {"import_id": import_id, "status": "approved", "local_knowledge_id": local_knowledge_id}
        finally:
            conn.commit()

    def reject_federation_import(self, actor_id: str, import_id: str,
                                reason: str = "") -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            actor = self._require_federation_admin(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM federation_import_records WHERE id = ?", (import_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("import record not found")
            now = self.now_iso()
            conn.execute(
                """UPDATE federation_import_records
                   SET status = 'rejected', rejected_by = ?, rejected_at = ?, rejection_reason = ?, updated_at = ?
                   WHERE id = ?""",
                (actor["id"], now, reason, now, import_id),
            )
            conn.execute(
                "INSERT INTO federation_import_audit_events(id, import_record_id, event_type, actor_id, outcome, details_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self.new_id(), import_id, "federation_import_rejected", actor["id"], "success",
                 json.dumps({"reason": reason}, sort_keys=True), now),
            )
            conn.commit()
            return {"import_id": import_id, "status": "rejected"}
        finally:
            conn.commit()

    def list_federation_import_audit_events(self, actor_id: str,
                                          import_id: Optional[str] = None) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
            if import_id:
                rows = conn.execute(
                    "SELECT * FROM federation_import_audit_events WHERE import_record_id = ? ORDER BY created_at",
                    (import_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM federation_import_audit_events ORDER BY created_at DESC LIMIT 100"
                ).fetchall()
            return {"events": [dict(r) for r in rows]}
        finally:
            conn.commit()

    def register_federation_peer(self, actor_id=None, installation_id=None,
                                 public_key_hex=None, endpoint="", display_label="",
                                 key_version=1):
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
        finally:
            conn.commit()
        return super().register_federation_peer(actor_id, installation_id, public_key_hex,
                                               endpoint=endpoint, display_label=display_label,
                                               key_version=key_version)

    def approve_federation_peer(self, actor_id=None, peer_id=None,
                               verified_fingerprint=None):
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
        finally:
            conn.commit()
        return super().approve_federation_peer(actor_id, peer_id,
                                               verified_fingerprint=verified_fingerprint)

    def revoke_federation_peer(self, actor_id=None, peer_id=None, reason=""):
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
        finally:
            conn.commit()
        return super().revoke_federation_peer(actor_id, peer_id, reason=reason)

    def rotate_federation_key(self, actor_id=None, reason=""):
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
        finally:
            conn.commit()
        return super().rotate_federation_key(actor_id, reason=reason)

    def recover_federation_key(self, actor_id=None, reason=""):
        conn = self.db.connect()
        try:
            self._require_federation_admin(conn, actor_id)
        finally:
            conn.commit()
        return super().recover_federation_key(actor_id, reason)

    def _import_record_to_report(self, row: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": row.get("id"),
            "package_id": row.get("package_id"),
            "exporter_installation_id": row.get("exporter_installation_id"),
            "source_knowledge_id": row.get("source_knowledge_id"),
            "source_version": row.get("source_version"),
            "source_validation_status": row.get("source_validation_status"),
            "status": row.get("status"),
            "target_project_id": row.get("target_project_id"),
            "local_knowledge_id": row.get("local_knowledge_id"),
            "imported_by": row.get("imported_by"),
            "imported_at": row.get("imported_at"),
            "approved_by": row.get("approved_by"),
            "approved_at": row.get("approved_at"),
            "rejected_by": row.get("rejected_by"),
            "rejected_at": row.get("rejected_at"),
            "rejection_reason": row.get("rejection_reason"),
            "warnings": self._json_load(row.get("warnings_json"), []),
            "errors": self._json_load(row.get("errors_json"), []),
        }
