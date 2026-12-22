"""Project artifacts, version history, comparisons and secure file storage."""

from __future__ import annotations

import difflib
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple

from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    TooLargeError,
    ValidationError,
    VersionConflictError,
)
from .security import (
    MAX_TEXT_CHARS,
    clean_text,
    content_type_for,
    sanitize_filename,
)

ARTIFACT_TYPES = (
    "document",
    "research_note",
    "source_ref",
    "file",
    "dataset",
    "experimental_result",
    "problem_spec",
    "hypothesis",
    "evidence",
    "report",
    "ai_result",
    "validation_record",
    "design_doc",
    "link",
)


class ArtifactMixin:

    def _store_file(self, conn: Any, project_id: str, actor_id: str,
                    filename: str, content_bytes: bytes,
                    content_type: Optional[str] = None) -> Dict[str, Any]:
        filename = sanitize_filename(filename)
        if not isinstance(content_bytes, (bytes, bytearray)):
            raise ValidationError("file content must be bytes")
        data = bytes(content_bytes)
        if not data:
            raise ValidationError("uploaded file is empty")
        if len(data) > self.max_upload_bytes:
            raise TooLargeError("file exceeds maximum upload size of %d bytes"
                                % self.max_upload_bytes)
        if content_type is not None:
            content_type = clean_text(content_type, "content_type", max_length=100,
                                      allow_empty=True) or content_type_for(filename)
        else:
            content_type = content_type_for(filename)
        extension = "." + filename.rsplit(".", 1)[1].lower()
        file_id = self.new_id()
        storage_key = "%s/%s%s" % (project_id, file_id, extension)
        checksum = hashlib.sha256(data).hexdigest()
        self.storage.put(storage_key, data)
        try:
            conn.execute(
                "INSERT INTO files(id, project_id, filename, content_type, size_bytes, "
                "sha256, storage_key, uploaded_by, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (file_id, project_id, filename, content_type, len(data), checksum,
                 storage_key, actor_id, self.now_iso()),
            )
        except Exception:
            self.storage.delete(storage_key)
            raise
        return {"id": file_id, "filename": filename, "content_type": content_type,
                "size_bytes": len(data), "sha256": checksum, "storage_key": storage_key}

    @staticmethod
    def _file_public(row: Any) -> Optional[Dict[str, Any]]:
        if row is None:
            return None
        return {
            "id": row["id"],
            "filename": row["filename"],
            "content_type": row["content_type"],
            "size_bytes": row["size_bytes"],
            "sha256": row["sha256"],
        }

    def _require_artifact_view(self, conn: Any, artifact_id: str,
                               actor_id: Optional[str]) -> Tuple[Any, Any]:
        artifact = conn.execute(
            "SELECT * FROM artifacts WHERE id = ? AND deleted_at IS NULL",
            (artifact_id,),
        ).fetchone()
        if artifact is None:
            raise NotFoundError("artifact not found")
        project = self._project_row(conn, artifact["project_id"])
        if project is None or not self._can_view_project(conn, project, actor_id):
            raise NotFoundError("artifact not found")
        return artifact, project

    def _require_artifact_write(self, conn: Any, artifact_id: str,
                                actor_id: Optional[str],
                                minimum: str = "contributor") -> Tuple[Any, Any]:
        artifact = conn.execute(
            "SELECT * FROM artifacts WHERE id = ? AND deleted_at IS NULL",
            (artifact_id,),
        ).fetchone()
        if artifact is None:
            raise NotFoundError("artifact not found")
        project = self._project_row(conn, artifact["project_id"])
        if project is None:
            raise NotFoundError("artifact not found")
        self._require_project_role(conn, project["id"], actor_id, minimum)
        return artifact, project

    def _artifact_version_row(self, conn: Any, artifact_id: str,
                              version: int) -> Optional[Any]:
        return conn.execute(
            "SELECT * FROM artifact_versions WHERE artifact_id = ? AND version = ?",
            (artifact_id, version),
        ).fetchone()

    def _version_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        file_row = None
        if row["file_id"]:
            file_row = conn.execute("SELECT * FROM files WHERE id = ?",
                                    (row["file_id"],)).fetchone()
        return {
            "version": row["version"],
            "author": self._user_brief(conn, row["author_id"]),
            "created_at": row["created_at"],
            "title": row["title"],
            "description": row["description"],
            "content_text": row["content_text"],
            "metadata": self._json_load(row["metadata_json"], {}),
            "file": self._file_public(file_row),
            "filename": row["filename"],
            "checksum": row["checksum"],
            "size_bytes": row["size_bytes"],
            "change_message": row["change_message"],
        }

    def _artifact_summary(self, conn: Any, artifact: Any) -> Dict[str, Any]:
        current = self._artifact_version_row(conn, artifact["id"],
                                             artifact["current_version"])
        return {
            "id": artifact["id"],
            "project_id": artifact["project_id"],
            "artifact_type": artifact["artifact_type"],
            "title": artifact["title"],
            "description": artifact["description"],
            "metadata": self._json_load(artifact["metadata_json"], {}),
            "current_version": artifact["current_version"],
            "author": self._user_brief(conn, artifact["author_id"]),
            "created_at": artifact["created_at"],
            "updated_at": artifact["updated_at"],
            "file": self._file_public(
                conn.execute("SELECT * FROM files WHERE id = ?",
                             (current["file_id"],)).fetchone()
                if current is not None and current["file_id"] else None),
            "checksum": current["checksum"] if current is not None else None,
            "size_bytes": current["size_bytes"] if current is not None else 0,
        }

    def _artifact_detail(self, conn: Any, artifact: Any,
                         actor_id: Optional[str]) -> Dict[str, Any]:
        data = self._artifact_summary(conn, artifact)
        current = self._artifact_version_row(conn, artifact["id"],
                                             artifact["current_version"])
        data["current"] = self._version_dict(conn, current) if current else None
        project = self._project_row(conn, artifact["project_id"])
        if project is not None:
            access = self.project_access(conn, project, actor_id)
            data["permissions"] = {
                "can_contribute": access["can_contribute"],
                "can_manage": access["can_manage"],
                "is_author": bool(actor_id and actor_id == artifact["author_id"]),
            }
        return data

    def create_artifact(self, actor_id: Optional[str], project_reference: str,
                        artifact_type: str, title: str, description: str = "",
                        content_text: Optional[str] = None,
                        filename: Optional[str] = None,
                        content_bytes: Optional[bytes] = None,
                        content_type: Optional[str] = None,
                        metadata: Any = None,
                        change_message: str = "") -> Dict[str, Any]:
        if artifact_type not in ARTIFACT_TYPES:
            raise ValidationError("invalid artifact_type")
        title = clean_text(title, "title", max_length=200)
        description = clean_text(description, "description", max_length=4000,
                                 allow_empty=True)
        change_message = clean_text(change_message, "change_message", max_length=500,
                                    allow_empty=True)
        metadata_json = self._metadata_json(metadata)
        if content_text is not None:
            if not isinstance(content_text, str):
                raise ValidationError("content_text must be a string")
            if "\x00" in content_text:
                raise ValidationError("content_text contains a null byte")
            if len(content_text) > MAX_TEXT_CHARS:
                raise ValidationError("content_text is too large")
        if (filename is None) != (content_bytes is None):
            raise ValidationError("filename and file content must be supplied together")
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "contributor")
            file_row = None
            if content_bytes is not None:
                file_row = self._store_file(conn, project["id"], actor_id,
                                            filename, content_bytes, content_type)
            artifact_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO artifacts(id, project_id, author_id, artifact_type, "
                "title, description, metadata_json, current_version, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                (artifact_id, project["id"], actor_id, artifact_type, title,
                 description, metadata_json, now, now),
            )
            conn.execute(
                "INSERT INTO artifact_versions(id, artifact_id, version, author_id, "
                "created_at, title, description, content_text, metadata_json, "
                "file_id, filename, checksum, size_bytes, change_message) "
                "VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.new_id(), artifact_id, actor_id, now, title, description,
                 content_text, metadata_json,
                 file_row["id"] if file_row else None,
                 file_row["filename"] if file_row else None,
                 file_row["sha256"] if file_row else None,
                 file_row["size_bytes"] if file_row else 0,
                 change_message or "initial version"),
            )
            self._activity(conn, actor_id, "artifact.created",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="artifact", target_id=artifact_id,
                           summary="created %s artifact: %s" % (artifact_type, title))
            artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?",
                                    (artifact_id,)).fetchone()
            return self._artifact_detail(conn, artifact, actor_id)

    def list_artifacts(self, actor_id: Optional[str], project_reference: str,
                       artifact_type: Optional[str] = None,
                       limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        if artifact_type is not None and artifact_type not in ARTIFACT_TYPES:
            raise ValidationError("invalid artifact_type filter")
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            clauses = ["project_id = ?", "deleted_at IS NULL"]
            params: List[Any] = [project["id"]]
            if artifact_type:
                clauses.append("artifact_type = ?")
                params.append(artifact_type)
            where = " AND ".join(clauses)
            total = conn.execute(
                "SELECT COUNT(*) AS n FROM artifacts WHERE " + where, params
            ).fetchone()["n"]
            rows = conn.execute(
                "SELECT * FROM artifacts WHERE " + where +
                " ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
            return {
                "project_id": project["id"],
                "artifacts": [self._artifact_summary(conn, a) for a in rows],
                "total": total, "limit": limit, "offset": offset,
            }

    def get_artifact(self, actor_id: Optional[str],
                     artifact_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            artifact, _project = self._require_artifact_view(conn, artifact_id, actor_id)
            return self._artifact_detail(conn, artifact, actor_id)

    def update_artifact(self, actor_id: Optional[str], artifact_id: str,
                        base_version: Any, title: Optional[str] = None,
                        description: Optional[str] = None,
                        content_text: Optional[str] = None,
                        filename: Optional[str] = None,
                        content_bytes: Optional[bytes] = None,
                        content_type: Optional[str] = None,
                        metadata: Any = None,
                        change_message: str = "") -> Dict[str, Any]:
        if isinstance(base_version, bool) or not isinstance(base_version, int):
            raise ValidationError("base_version is required and must be an integer")
        if (filename is None) != (content_bytes is None):
            raise ValidationError("filename and file content must be supplied together")
        if content_text is not None:
            if not isinstance(content_text, str):
                raise ValidationError("content_text must be a string")
            if "\x00" in content_text:
                raise ValidationError("content_text contains a null byte")
            if len(content_text) > MAX_TEXT_CHARS:
                raise ValidationError("content_text is too large")
        change_message = clean_text(change_message, "change_message", max_length=500,
                                    allow_empty=True)
        if all(value is None for value in (title, description, content_text,
                                           filename, content_bytes, metadata)):
            raise ValidationError("no artifact fields supplied")
        new_metadata_json = self._metadata_json(metadata) if metadata is not None else None
        with self.db.transaction() as conn:
            artifact, project = self._require_artifact_write(conn, artifact_id,
                                                             actor_id, "contributor")
            current_version = int(artifact["current_version"])
            if base_version != current_version:
                raise VersionConflictError(
                    "artifact was modified by another update",
                    details={"current_version": current_version,
                             "base_version": base_version},
                )
            current = self._artifact_version_row(conn, artifact_id, current_version)
            new_title = clean_text(title, "title", max_length=200) \
                if title is not None else current["title"]
            new_description = clean_text(description, "description", max_length=4000,
                                         allow_empty=True) \
                if description is not None else current["description"]
            new_content = content_text if content_text is not None else current["content_text"]
            new_metadata_json = new_metadata_json if new_metadata_json is not None \
                else current["metadata_json"]
            file_id = current["file_id"]
            file_name = current["filename"]
            checksum = current["checksum"]
            size_bytes = current["size_bytes"]
            if content_bytes is not None:
                file_row = self._store_file(conn, project["id"], actor_id,
                                            filename, content_bytes, content_type)
                file_id = file_row["id"]
                file_name = file_row["filename"]
                checksum = file_row["sha256"]
                size_bytes = file_row["size_bytes"]
            new_version = current_version + 1
            now = self.now_iso()
            conn.execute(
                "INSERT INTO artifact_versions(id, artifact_id, version, author_id, "
                "created_at, title, description, content_text, metadata_json, "
                "file_id, filename, checksum, size_bytes, change_message) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.new_id(), artifact_id, new_version, actor_id, now,
                 new_title, new_description, new_content, new_metadata_json,
                 file_id, file_name, checksum, size_bytes, change_message),
            )
            conn.execute(
                "UPDATE artifacts SET title = ?, description = ?, metadata_json = ?, "
                "current_version = ?, updated_at = ? WHERE id = ?",
                (new_title, new_description, new_metadata_json, new_version, now,
                 artifact_id),
            )
            self._activity(conn, actor_id, "artifact.version_created",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="artifact", target_id=artifact_id,
                           summary="created version %d of %s" % (new_version, new_title),
                           metadata={"version": new_version,
                                     "base_version": base_version})
            updated = conn.execute("SELECT * FROM artifacts WHERE id = ?",
                                   (artifact_id,)).fetchone()
            return self._artifact_detail(conn, updated, actor_id)

    def list_artifact_versions(self, actor_id: Optional[str],
                               artifact_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            artifact, _project = self._require_artifact_view(conn, artifact_id, actor_id)
            rows = conn.execute(
                "SELECT * FROM artifact_versions WHERE artifact_id = ? "
                "ORDER BY version DESC", (artifact["id"],),
            ).fetchall()
            return {
                "artifact_id": artifact["id"],
                "current_version": artifact["current_version"],
                "versions": [self._version_dict(conn, r) for r in rows],
            }

    def compare_artifact_versions(self, actor_id: Optional[str], artifact_id: str,
                                  version_a: Any, version_b: Any) -> Dict[str, Any]:
        try:
            va, vb = int(version_a), int(version_b)
        except (TypeError, ValueError) as exc:
            raise ValidationError("version numbers must be integers") from exc
        with self.db.transaction() as conn:
            artifact, _project = self._require_artifact_view(conn, artifact_id, actor_id)
            row_a = self._artifact_version_row(conn, artifact["id"], va)
            row_b = self._artifact_version_row(conn, artifact["id"], vb)
            if row_a is None or row_b is None:
                raise NotFoundError("artifact version not found")
            text_a = row_a["content_text"] or ""
            text_b = row_b["content_text"] or ""
            diff = list(difflib.unified_diff(
                text_a.splitlines(keepends=True),
                text_b.splitlines(keepends=True),
                fromfile="v%d" % va, tofile="v%d" % vb,
            ))
            meta_a = self._json_load(row_a["metadata_json"], {})
            meta_b = self._json_load(row_b["metadata_json"], {})
            metadata_changes = {}
            for key in sorted(set(meta_a) | set(meta_b)):
                if meta_a.get(key) != meta_b.get(key):
                    metadata_changes[key] = {"from": meta_a.get(key),
                                             "to": meta_b.get(key)}
            return {
                "artifact_id": artifact["id"],
                "from_version": self._version_dict(conn, row_a),
                "to_version": self._version_dict(conn, row_b),
                "title_changed": row_a["title"] != row_b["title"],
                "description_changed": row_a["description"] != row_b["description"],
                "text_changed": text_a != text_b,
                "file_changed": (row_a["file_id"] != row_b["file_id"]),
                "metadata_changes": metadata_changes,
                "text_diff": "".join(diff),
                "identical": (row_a["title"] == row_b["title"]
                              and row_a["description"] == row_b["description"]
                              and text_a == text_b
                              and meta_a == meta_b
                              and row_a["file_id"] == row_b["file_id"]),
            }

    def restore_artifact_version(self, actor_id: Optional[str], artifact_id: str,
                                 version: Any, base_version: Any,
                                 change_message: str = "") -> Dict[str, Any]:
        try:
            target_version = int(version)
        except (TypeError, ValueError) as exc:
            raise ValidationError("version must be an integer") from exc
        if isinstance(base_version, bool) or not isinstance(base_version, int):
            raise ValidationError("base_version is required and must be an integer")
        change_message = clean_text(change_message, "change_message", max_length=500,
                                    allow_empty=True) or ("restored from version %d"
                                                          % target_version)
        with self.db.transaction() as conn:
            artifact, project = self._require_artifact_write(conn, artifact_id,
                                                             actor_id, "contributor")
            current_version = int(artifact["current_version"])
            if base_version != current_version:
                raise VersionConflictError(
                    "artifact was modified by another update",
                    details={"current_version": current_version,
                             "base_version": base_version},
                )
            target = self._artifact_version_row(conn, artifact_id, target_version)
            if target is None:
                raise NotFoundError("artifact version not found")
            if target_version == current_version:
                raise ConflictError("this version is already current")
            new_version = current_version + 1
            now = self.now_iso()
            conn.execute(
                "INSERT INTO artifact_versions(id, artifact_id, version, author_id, "
                "created_at, title, description, content_text, metadata_json, "
                "file_id, filename, checksum, size_bytes, change_message) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.new_id(), artifact_id, new_version, actor_id, now,
                 target["title"], target["description"], target["content_text"],
                 target["metadata_json"], target["file_id"], target["filename"],
                 target["checksum"], target["size_bytes"], change_message),
            )
            conn.execute(
                "UPDATE artifacts SET title = ?, description = ?, metadata_json = ?, "
                "current_version = ?, updated_at = ? WHERE id = ?",
                (target["title"], target["description"], target["metadata_json"],
                 new_version, now, artifact_id),
            )
            self._activity(conn, actor_id, "artifact.version_restored",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="artifact", target_id=artifact_id,
                           summary="restored version %d as version %d"
                           % (target_version, new_version),
                           metadata={"restored_from": target_version,
                                     "new_version": new_version})
            updated = conn.execute("SELECT * FROM artifacts WHERE id = ?",
                                   (artifact_id,)).fetchone()
            return self._artifact_detail(conn, updated, actor_id)

    def delete_artifact(self, actor_id: Optional[str],
                        artifact_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            artifact, project = self._require_artifact_write(conn, artifact_id,
                                                             actor_id, "contributor")
            role = self._project_role(conn, project, actor_id)
            if artifact["author_id"] != actor_id and role not in ("admin", "owner"):
                raise ForbiddenError("only the author or a project manager can delete this artifact")
            now = self.now_iso()
            conn.execute(
                "UPDATE artifacts SET deleted_at = ?, deleted_by = ?, updated_at = ? "
                "WHERE id = ?", (now, actor_id, now, artifact_id),
            )
            self._activity(conn, actor_id, "artifact.deleted",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="artifact", target_id=artifact_id,
                           summary="deleted artifact " + artifact["title"])
            return {"deleted": True, "artifact_id": artifact_id}

    def download_file(self, actor_id: Optional[str], file_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            file_row = conn.execute("SELECT * FROM files WHERE id = ?",
                                    (file_id,)).fetchone()
            if file_row is None:
                raise NotFoundError("file not found")
            project = self._project_row(conn, file_row["project_id"])
            if project is None or not self._can_view_project(conn, project, actor_id):
                raise NotFoundError("file not found")
            live = conn.execute(
                "SELECT a.id FROM artifact_versions v JOIN artifacts a "
                "ON a.id = v.artifact_id WHERE v.file_id = ? AND a.deleted_at IS NULL "
                "LIMIT 1", (file_id,),
            ).fetchone()
            if live is None:
                role = self._project_role(conn, project, actor_id)
                if role not in ("admin", "owner"):
                    raise NotFoundError("file not found")
            try:
                data = self.storage.get(file_row["storage_key"])
            except KeyError as exc:
                raise NotFoundError("file content is unavailable") from exc
            return {
                "id": file_row["id"],
                "filename": file_row["filename"],
                "content_type": file_row["content_type"],
                "size_bytes": file_row["size_bytes"],
                "sha256": file_row["sha256"],
                "content": data,
            }
