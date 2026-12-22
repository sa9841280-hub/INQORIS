"""Reusable knowledge assets with provenance and validation status."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .errors import ForbiddenError, NotFoundError, ValidationError
from .security import clean_text, MAX_TEXT_CHARS

KNOWLEDGE_ASSET_TYPES = (
    "validated_experiment", "problem_spec", "evidence_record",
    "research_finding", "reproducible_config", "investigation_report",
    "domain_knowledge", "other",
)
VALIDATION_STATUSES = ("ai_generated", "human_authored",
                       "experimentally_evaluated", "independently_validated")


class KnowledgeMixin:

    def _knowledge_row(self, conn: Any, asset_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM knowledge_assets WHERE id = ?", (asset_id,)
        ).fetchone()

    def _knowledge_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        source_project = self._project_row(conn, row["source_project_id"])
        return {
            "id": row["id"],
            "source_project": ({"id": source_project["id"], "slug": source_project["slug"],
                                "name": source_project["name"]}
                               if source_project else None),
            "source_artifact_id": row["source_artifact_id"],
            "source_investigation_id": row["source_investigation_id"],
            "source_version": row["source_version"],
            "asset_type": row["asset_type"],
            "title": row["title"],
            "description": row["description"],
            "content_text": row["content_text"],
            "metadata": self._json_load(row["metadata_json"], {}),
            "author": self._user_brief(conn, row["author_id"]),
            "validation_status": row["validation_status"],
            "ai_generated": bool(row["ai_generated"]),
            "visibility": row["visibility"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "evolution_status": (row["evolution_status"] if "evolution_status" in row.keys() else "proposed"),
            "confidence": (row["confidence"] if "confidence" in row.keys() else None),
            "applicability": (row["applicability"] if "applicability" in row.keys() else ""),
            "limitations": (row["limitations"] if "limitations" in row.keys() else ""),
            "version": (row["version"] if "version" in row.keys() else 1),
        }

    def _can_view_knowledge(self, conn: Any, row: Any,
                            actor_id: Optional[str]) -> bool:
        if row["visibility"] == "public":
            return True
        project = self._project_row(conn, row["source_project_id"])
        if project is None:
            return False
        return self._can_view_project(conn, project, actor_id)

    def publish_knowledge(self, actor_id: Optional[str],
                          source_project_reference: str,
                          asset_type: str, title: str, description: str = "",
                          content_text: Optional[str] = None,
                          source_artifact_id: Optional[str] = None,
                          source_investigation_id: Optional[str] = None,
                          source_version: Optional[int] = None,
                          validation_status: str = "human_authored",
                          ai_generated: bool = False,
                          metadata: Any = None,
                          visibility: Optional[str] = None) -> Dict[str, Any]:
        if asset_type not in KNOWLEDGE_ASSET_TYPES:
            raise ValidationError("invalid knowledge asset type")
        if validation_status not in VALIDATION_STATUSES:
            raise ValidationError("invalid validation status")
        if not isinstance(ai_generated, bool):
            raise ValidationError("ai_generated must be a boolean")
        # Never represent AI-generated content as experimentally proven.
        if ai_generated and validation_status in ("experimentally_evaluated",
                                                  "independently_validated"):
            raise ValidationError(
                "AI-generated assets cannot be marked as experimentally evaluated "
                "or independently validated without human verification")
        title = clean_text(title, "title", max_length=200)
        description = clean_text(description, "description", max_length=4000, allow_empty=True)
        if content_text is not None:
            if not isinstance(content_text, str):
                raise ValidationError("content_text must be a string")
            if "\x00" in content_text:
                raise ValidationError("content_text contains a null byte")
            if len(content_text) > MAX_TEXT_CHARS:
                raise ValidationError("content_text is too large")
        metadata_json = self._metadata_json(metadata) if metadata is not None else "{}"
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, source_project_reference,
                                                 actor_id, "admin")
            if source_artifact_id is not None:
                artifact = conn.execute(
                    "SELECT * FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                    (source_artifact_id,),
                ).fetchone()
                if artifact is None or artifact["project_id"] != project["id"]:
                    raise ValidationError("source artifact does not belong to this project")
                if source_version is None:
                    source_version = int(artifact["current_version"])
            if source_investigation_id is not None:
                inv = conn.execute("SELECT * FROM investigations WHERE id = ?",
                                   (source_investigation_id,)).fetchone()
                if inv is None or inv["project_id"] != project["id"]:
                    raise ValidationError("source investigation does not belong to this project")
            if visibility is None:
                visibility = "public" if project["visibility"] == "public" else "project"
            if visibility not in ("public", "project"):
                raise ValidationError("visibility must be public or project")
            if visibility == "public" and project["visibility"] != "public":
                raise ValidationError("only public projects can publish public knowledge")
            asset_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO knowledge_assets(id, source_project_id, source_artifact_id, "
                "source_investigation_id, source_version, asset_type, title, description, "
                "content_text, metadata_json, author_id, validation_status, ai_generated, "
                "visibility, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (asset_id, project["id"], source_artifact_id, source_investigation_id,
                 source_version, asset_type, title, description, content_text,
                 metadata_json, actor_id, validation_status, 1 if ai_generated else 0,
                 visibility, now, now),
            )
            self._activity(conn, actor_id, "knowledge.published",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="knowledge_asset", target_id=asset_id,
                           summary="published reusable knowledge: " + title,
                           metadata={"asset_type": asset_type,
                                     "validation_status": validation_status,
                                     "ai_generated": ai_generated})
            row = self._knowledge_row(conn, asset_id)
            return self._knowledge_dict(conn, row)

    def list_knowledge(self, actor_id: Optional[str] = None,
                       q: Optional[str] = None,
                       asset_type: Optional[str] = None,
                       validation_status: Optional[str] = None,
                       source_project: Optional[str] = None,
                       limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        if asset_type is not None and asset_type not in KNOWLEDGE_ASSET_TYPES:
            raise ValidationError("invalid asset type filter")
        if validation_status is not None and validation_status not in VALIDATION_STATUSES:
            raise ValidationError("invalid validation status filter")
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        clauses = []
        params: List[Any] = []
        # Visibility filtering: public assets always; project assets only if viewer.
        # We'll handle in Python for simplicity with permission checks.
        with self.db.transaction() as conn:
            # Build base query for public assets OR project-visible.
            # First collect candidate rows with filters.
            if source_project:
                sp = self._project_row(conn, source_project)
                if sp is None:
                    raise NotFoundError("project not found")
                clauses.append("source_project_id = ?")
                params.append(sp["id"])
            if asset_type:
                clauses.append("asset_type = ?")
                params.append(asset_type)
            if validation_status:
                clauses.append("validation_status = ?")
                params.append(validation_status)
            if q:
                like = "%" + q.strip() + "%"
                clauses.append(
                    "(LOWER(title) LIKE LOWER(?) OR LOWER(description) LIKE LOWER(?) "
                    "OR LOWER(COALESCE(content_text, '')) LIKE LOWER(?))"
                )
                params.extend([like, like, like])
            where = " AND ".join(clauses) if clauses else "1=1"
            rows = conn.execute(
                "SELECT * FROM knowledge_assets WHERE " + where +
                " ORDER BY created_at DESC", params,
            ).fetchall()
            items = []
            for row in rows:
                if not self._can_view_knowledge(conn, row, actor_id):
                    continue
                # For anonymous/public discovery, only public visibility.
                if actor_id is None and row["visibility"] != "public":
                    continue
                items.append(self._knowledge_dict(conn, row))
            total = len(items)
            return {
                "assets": items[offset:offset + limit],
                "total": total, "limit": limit, "offset": offset,
            }

    def get_knowledge(self, actor_id: Optional[str], asset_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._knowledge_row(conn, asset_id)
            if row is None or not self._can_view_knowledge(conn, row, actor_id):
                raise NotFoundError("knowledge asset not found")
            return self._knowledge_dict(conn, row)

    def update_knowledge(self, actor_id: Optional[str], asset_id: str,
                         title: Optional[str] = None,
                         description: Optional[str] = None,
                         content_text: Optional[str] = None,
                         validation_status: Optional[str] = None,
                         metadata: Any = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._knowledge_row(conn, asset_id)
            if row is None:
                raise NotFoundError("knowledge asset not found")
            project = self._project_row(conn, row["source_project_id"])
            if project is None:
                raise NotFoundError("knowledge asset not found")
            self._require_project_role(conn, project["id"], actor_id, "admin")
            if validation_status is not None:
                if validation_status not in VALIDATION_STATUSES:
                    raise ValidationError("invalid validation status")
                if bool(row["ai_generated"]) and validation_status in (
                        "experimentally_evaluated", "independently_validated"):
                    raise ValidationError(
                        "AI-generated assets cannot be marked as experimentally evaluated "
                        "or independently validated without human verification")
            updates = []
            params = []
            if title is not None:
                updates.append("title = ?")
                params.append(clean_text(title, "title", max_length=200))
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(description, "description", max_length=4000, allow_empty=True))
            if content_text is not None:
                if not isinstance(content_text, str):
                    raise ValidationError("content_text must be a string")
                if "\x00" in content_text:
                    raise ValidationError("content_text contains a null byte")
                if len(content_text) > MAX_TEXT_CHARS:
                    raise ValidationError("content_text is too large")
                updates.append("content_text = ?")
                params.append(content_text)
            if validation_status is not None:
                updates.append("validation_status = ?")
                params.append(validation_status)
            if metadata is not None:
                updates.append("metadata_json = ?")
                params.append(self._metadata_json(metadata))
            if not updates:
                raise ValidationError("no knowledge fields supplied")
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(asset_id)
            conn.execute("UPDATE knowledge_assets SET " + ", ".join(updates) + " WHERE id = ?", params)
            self._activity(conn, actor_id, "knowledge.updated",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="knowledge_asset", target_id=asset_id,
                           summary="updated reusable knowledge")
            updated = self._knowledge_row(conn, asset_id)
            return self._knowledge_dict(conn, updated)
