"""Service methods for Phase 13 investigation collaboration."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .base import ROLE_RANK, _max_role
from .errors import ForbiddenError, NotFoundError, ValidationError
from .knowledge import KNOWLEDGE_ASSET_TYPES
from .security import clean_text

INVESTIGATION_MEMBER_ROLES = ("viewer", "contributor", "admin")
INVESTIGATION_REF_TARGET_TYPES = (
    "artifact", "workflow", "knowledge", "decision", "evidence",
    "hypothesis", "experiment", "validation", "external",
)


class InvestigationCollabMixin:
    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _investigation_member_dict(row: Any) -> Dict[str, Any]:
        return {
            "investigation_id": row["investigation_id"],
            "user_id": row["user_id"],
            "role": row["role"],
            "added_by": row["added_by"],
            "joined_at": row["joined_at"],
        }

    def _investigation_member_role(self, conn: Any, investigation_id: str,
                                   user_id: Optional[str]) -> Optional[str]:
        if not user_id:
            return None
        row = conn.execute(
            "SELECT role FROM investigation_members "
            "WHERE investigation_id = ? AND user_id = ?",
            (investigation_id, user_id)).fetchone()
        return row["role"] if row is not None else None

    def _investigation_effective_role(self, conn: Any, row: Any,
                                      actor_id: Optional[str]) -> Optional[str]:
        project = self._project_row(conn, row["project_id"])
        project_role = (self._project_role(conn, project, actor_id)
                        if project is not None else None)
        member_role = self._investigation_member_role(
            conn, row["id"], actor_id)
        return _max_role(project_role, member_role)

    def _investigation_row_for(self, conn: Any, investigation_id: str,
                               actor_id: Optional[str],
                               minimum: str = "viewer") -> Any:
        row = conn.execute(
            "SELECT * FROM investigations WHERE id = ?",
            (investigation_id,)).fetchone()
        if row is None or row["archived_at"] is not None:
            raise NotFoundError("investigation not found")
        role = self._investigation_effective_role(conn, row, actor_id)
        if role is None or ROLE_RANK.get(role, 0) < ROLE_RANK[minimum]:
            project = self._project_row(conn, row["project_id"])
            if (project is not None
                    and self._can_view_project(conn, project, actor_id)):
                raise ForbiddenError("insufficient investigation permission")
            raise NotFoundError("investigation not found")
        return row

    def _require_investigation_collab_admin(self, conn: Any, row: Any,
                                            actor_id: Optional[str]) -> None:
        if actor_id == row["initiator_id"]:
            return
        project = self._project_row(conn, row["project_id"])
        role = (self._project_role(conn, project, actor_id)
                if project is not None else None)
        if ROLE_RANK.get(role or "", 0) < ROLE_RANK["admin"]:
            raise ForbiddenError("insufficient investigation permission")

    # ------------------------------------------------------------------
    # Public methods
    # ------------------------------------------------------------------
    def add_investigation_member(self, actor_id: Optional[str],
                                 investigation_id: str, user_id: str,
                                 role: str = "contributor") -> Dict[str, Any]:
        if role not in INVESTIGATION_MEMBER_ROLES:
            raise ValidationError("role must be viewer, contributor or admin")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._investigation_row_for(
                conn, investigation_id, actor["id"], "viewer")
            self._require_investigation_collab_admin(conn, row, actor["id"])
            target = self._user_row(conn, user_id)
            if target is None or not target["is_active"]:
                raise ValidationError(
                    "user must exist to be added to an investigation")
            project = self._project_row(conn, row["project_id"])
            org_id = project["org_id"] if project is not None else None
            if org_id is None or self._org_role(conn, org_id, user_id) is None:
                raise ValidationError(
                    "user must be a member of the organization that owns "
                    "this investigation")
            existing = conn.execute(
                "SELECT * FROM investigation_members "
                "WHERE investigation_id = ? AND user_id = ?",
                (row["id"], user_id)).fetchone()
            if existing is not None:
                conn.execute(
                    "UPDATE investigation_members SET role = ? "
                    "WHERE investigation_id = ? AND user_id = ?",
                    (role, row["id"], user_id))
            else:
                conn.execute(
                    "INSERT INTO investigation_members(investigation_id, "
                    "user_id, role, added_by, joined_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (row["id"], user_id, role, actor["id"], self.now_iso()))
            self._activity(conn, actor["id"], "investigation.member_added",
                           project_id=project["id"],
                           org_id=project["org_id"],
                           target_type="investigation", target_id=row["id"],
                           summary="added investigation member with role " + role,
                           metadata={"member_user_id": user_id, "role": role})
            member = conn.execute(
                "SELECT * FROM investigation_members "
                "WHERE investigation_id = ? AND user_id = ?",
                (row["id"], user_id)).fetchone()
            return self._investigation_member_dict(member)

    def remove_investigation_member(self, actor_id: Optional[str],
                                    investigation_id: str,
                                    user_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._investigation_row_for(
                conn, investigation_id, actor["id"], "viewer")
            self._require_investigation_collab_admin(conn, row, actor["id"])
            if user_id == row["initiator_id"]:
                raise ValidationError(
                    "the investigation initiator cannot be removed")
            existing = conn.execute(
                "SELECT * FROM investigation_members "
                "WHERE investigation_id = ? AND user_id = ?",
                (row["id"], user_id)).fetchone()
            if existing is None:
                raise NotFoundError("investigation member not found")
            conn.execute(
                "DELETE FROM investigation_members "
                "WHERE investigation_id = ? AND user_id = ?",
                (row["id"], user_id))
            project = self._project_row(conn, row["project_id"])
            org_id = project["org_id"] if project is not None else None
            self._activity(conn, actor["id"], "investigation.member_removed",
                           project_id=row["project_id"], org_id=org_id,
                           target_type="investigation", target_id=row["id"],
                           summary="removed investigation member " + user_id,
                           metadata={"member_user_id": user_id})
            return {"investigation_id": row["id"], "user_id": user_id,
                    "removed": True}

    def list_investigation_members(self, actor_id: Optional[str],
                                   investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_row_for(
                conn, investigation_id, actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM investigation_members "
                "WHERE investigation_id = ? "
                "ORDER BY joined_at ASC, user_id ASC",
                (row["id"],)).fetchall()
            items: List[Dict[str, Any]] = [
                {
                    "user_id": r["user_id"],
                    "role": r["role"],
                    "added_by": r["added_by"],
                    "joined_at": r["joined_at"],
                }
                for r in rows
            ]
            return {"investigation_id": row["id"], "items": items,
                    "total": len(items)}

    # ------------------------------------------------------------------
    # Decisions
    # ------------------------------------------------------------------
    @staticmethod
    def _investigation_decision_dict(row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "investigation_id": row["investigation_id"],
            "summary": row["summary"],
            "rationale": row["rationale"],
            "status": row["status"],
            "decided_by": row["decided_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def record_investigation_decision(self, actor_id: Optional[str],
                                      investigation_id: str, summary: str,
                                      rationale: Optional[str] = None
                                      ) -> Dict[str, Any]:
        summary = clean_text(summary, "summary", max_length=500)
        if rationale is not None:
            rationale = clean_text(
                rationale, "rationale", max_length=4000, allow_empty=True)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._investigation_row_for(
                conn, investigation_id, actor["id"], "contributor")
            decision_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO investigation_decisions(id, investigation_id, "
                "summary, rationale, status, decided_by, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, 'recorded', ?, ?, ?)",
                (decision_id, row["id"], summary, rationale, actor["id"],
                 now, now))
            project = self._project_row(conn, row["project_id"])
            org_id = project["org_id"] if project is not None else None
            self._activity(conn, actor["id"],
                           "investigation.decision_recorded",
                           project_id=row["project_id"], org_id=org_id,
                           target_type="investigation", target_id=row["id"],
                           summary=summary,
                           metadata={"decision_id": decision_id})
            decision = conn.execute(
                "SELECT * FROM investigation_decisions WHERE id = ?",
                (decision_id,)).fetchone()
            return self._investigation_decision_dict(decision)

    def list_investigation_decisions(self, actor_id: Optional[str],
                                     investigation_id: str
                                     ) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_row_for(
                conn, investigation_id, actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM investigation_decisions "
                "WHERE investigation_id = ? ORDER BY created_at ASC, id ASC",
                (row["id"],)).fetchall()
            items: List[Dict[str, Any]] = [
                self._investigation_decision_dict(r) for r in rows]
            return {"investigation_id": row["id"], "items": items,
                    "total": len(items)}

    def get_investigation_decision(self, actor_id: Optional[str],
                                   investigation_id: str, decision_id: str
                                   ) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_row_for(
                conn, investigation_id, actor_id, "viewer")
            decision = conn.execute(
                "SELECT * FROM investigation_decisions "
                "WHERE id = ? AND investigation_id = ?",
                (decision_id, row["id"])).fetchone()
            if decision is None:
                raise NotFoundError("investigation decision not found")
            return self._investigation_decision_dict(decision)

    # ------------------------------------------------------------------
    # Comments for investigation members
    # ------------------------------------------------------------------
    def add_investigation_comment(self, actor_id: Optional[str],
                                  investigation_id: str, body: str,
                                  parent_id: Optional[str] = None
                                  ) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._investigation_row_for(
                conn, investigation_id, actor["id"], "contributor")
            return self._insert_comment_row(
                conn, actor["id"], "investigation", row["id"], body,
                parent_id)

    def list_investigation_comments(self, actor_id: Optional[str],
                                    investigation_id: str
                                    ) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_row_for(
                conn, investigation_id, actor_id, "viewer")
            return {
                "target_type": "investigation",
                "target_id": row["id"],
                "project_id": row["project_id"],
                "comments": self._comments_for(
                    conn, "investigation", row["id"]),
            }

    # ------------------------------------------------------------------
    # References to related work
    # ------------------------------------------------------------------
    @staticmethod
    def _investigation_ref_dict(row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "investigation_id": row["investigation_id"],
            "target_type": row["target_type"],
            "target_id": row["target_id"],
            "label": row["label"],
            "note": row["note"],
            "linked_by": row["linked_by"],
            "created_at": row["created_at"],
        }

    def _check_investigation_ref_target(self, conn: Any, row: Any,
                                        target_type: str,
                                        target_id: str) -> None:
        project_id = row["project_id"]
        if target_type == "artifact":
            target = conn.execute(
                "SELECT id, project_id FROM artifacts WHERE id = ?",
                (target_id,)).fetchone()
            if target is None or target["project_id"] != project_id:
                raise NotFoundError("artifact not found")
        elif target_type == "knowledge":
            target = conn.execute(
                "SELECT id, source_project_id FROM knowledge_assets "
                "WHERE id = ?", (target_id,)).fetchone()
            if target is None or target["source_project_id"] != project_id:
                raise NotFoundError("knowledge asset not found")
        elif target_type == "workflow":
            target = conn.execute(
                "SELECT id, project_id FROM problem_workflows WHERE id = ?",
                (target_id,)).fetchone()
            if target is None or target["project_id"] != project_id:
                raise NotFoundError("problem workflow not found")
        elif target_type == "decision":
            target = conn.execute(
                "SELECT id, investigation_id FROM investigation_decisions "
                "WHERE id = ?", (target_id,)).fetchone()
            if target is None or target["investigation_id"] != row["id"]:
                raise NotFoundError("investigation decision not found")

    def add_investigation_ref(self, actor_id: Optional[str],
                              investigation_id: str, target_type: str,
                              target_id: str, label: Optional[str] = None,
                              note: Optional[str] = None) -> Dict[str, Any]:
        if target_type not in INVESTIGATION_REF_TARGET_TYPES:
            raise ValidationError(
                "target_type must be artifact, workflow, knowledge, "
                "decision, evidence, hypothesis, experiment, validation "
                "or external")
        target_id = clean_text(target_id, "target_id", max_length=2000)
        if label is not None:
            label = clean_text(
                label, "label", max_length=200, allow_empty=True) or None
        if note is not None:
            note = clean_text(
                note, "note", max_length=2000, allow_empty=True) or None
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._investigation_row_for(
                conn, investigation_id, actor["id"], "contributor")
            self._check_investigation_ref_target(
                conn, row, target_type, target_id)
            if target_type == "evidence":
                run_row = conn.execute(
                    "SELECT id FROM experiment_runs WHERE id = ?",
                    (target_id,)).fetchone()
                if run_row is not None:
                    raise ValidationError(
                        "evidence links for experiment runs are append-only; "
                        "use link_run_evidence")
            existing = conn.execute(
                "SELECT * FROM investigation_refs WHERE investigation_id = ? "
                "AND target_type = ? AND target_id = ?",
                (row["id"], target_type, target_id)).fetchone()
            if existing is not None:
                new_label = label if label else existing["label"]
                new_note = note if note else existing["note"]
                conn.execute(
                    "UPDATE investigation_refs SET label = ?, note = ? "
                    "WHERE id = ?",
                    (new_label, new_note, existing["id"]))
                ref = conn.execute(
                    "SELECT * FROM investigation_refs WHERE id = ?",
                    (existing["id"],)).fetchone()
                return self._investigation_ref_dict(ref)
            ref_id = self.new_id()
            conn.execute(
                "INSERT INTO investigation_refs(id, investigation_id, "
                "target_type, target_id, label, note, linked_by, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ref_id, row["id"], target_type, target_id, label, note,
                 actor["id"], self.now_iso()))
            ref = conn.execute(
                "SELECT * FROM investigation_refs WHERE id = ?",
                (ref_id,)).fetchone()
            return self._investigation_ref_dict(ref)

    def remove_investigation_ref(self, actor_id: Optional[str],
                                 investigation_id: str, ref_id: str
                                 ) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._investigation_row_for(
                conn, investigation_id, actor["id"], "contributor")
            ref = conn.execute(
                "SELECT * FROM investigation_refs "
                "WHERE id = ? AND investigation_id = ?",
                (ref_id, row["id"])).fetchone()
            if ref is None:
                raise NotFoundError("investigation ref not found")
            if ref["target_type"] == "evidence":
                run_row = conn.execute(
                    "SELECT id FROM experiment_runs WHERE id = ?",
                    (ref["target_id"],)).fetchone()
                if run_row is not None:
                    raise ValidationError(
                        "evidence links for experiment runs are append-only "
                        "and cannot be removed")
            allowed = actor["id"] == row["initiator_id"]
            if not allowed:
                project = self._project_row(conn, row["project_id"])
                role = (self._project_role(conn, project, actor["id"])
                        if project is not None else None)
                if ROLE_RANK.get(role or "", 0) >= ROLE_RANK["admin"]:
                    allowed = True
            if not allowed and ref["linked_by"] == actor["id"]:
                allowed = True
            if not allowed:
                member_role = self._investigation_member_role(
                    conn, row["id"], actor["id"])
                if member_role == "admin":
                    allowed = True
            if not allowed:
                raise ForbiddenError("insufficient investigation permission")
            conn.execute("DELETE FROM investigation_refs WHERE id = ?",
                         (ref_id,))
            return {"removed": True, "id": ref_id}

    def list_investigation_refs(self, actor_id: Optional[str],
                                investigation_id: str,
                                target_type: Optional[str] = None
                                ) -> Dict[str, Any]:
        if (target_type is not None
                and target_type not in INVESTIGATION_REF_TARGET_TYPES):
            raise ValidationError(
                "target_type must be artifact, workflow, knowledge, "
                "decision, evidence, hypothesis, experiment, validation "
                "or external")
        with self.db.transaction() as conn:
            row = self._investigation_row_for(
                conn, investigation_id, actor_id, "viewer")
            if target_type is None:
                rows = conn.execute(
                    "SELECT * FROM investigation_refs "
                    "WHERE investigation_id = ? "
                    "ORDER BY created_at ASC, id ASC",
                    (row["id"],)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM investigation_refs "
                    "WHERE investigation_id = ? AND target_type = ? "
                    "ORDER BY created_at ASC, id ASC",
                    (row["id"], target_type)).fetchall()
            items: List[Dict[str, Any]] = [
                self._investigation_ref_dict(r) for r in rows]
            return {"investigation_id": row["id"], "items": items,
                    "total": len(items)}

    # ------------------------------------------------------------------
    # Promoting findings to reusable knowledge
    # ------------------------------------------------------------------
    @staticmethod
    def _promotion_validation_status(row: Any) -> str:
        # The knowledge table allows only the four real VALIDATION_STATUSES
        # values; "unvalidated" is not one of them. An automatic evaluator
        # is not independent validation, so promoted findings stay at the
        # weakest honest state.
        if bool(row["ai_assisted"]):
            return "ai_generated"
        return "human_authored"

    def promote_investigation_finding(
            self, actor_id: Optional[str], investigation_id: str,
            title: str, asset_type: str = "research_finding",
            description: str = "", content_text: Optional[str] = None,
            finding_id: Optional[str] = None) -> Dict[str, Any]:
        if asset_type not in KNOWLEDGE_ASSET_TYPES:
            raise ValidationError("invalid knowledge asset type")
        title = clean_text(title, "title", max_length=200)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._investigation_row_for(
                conn, investigation_id, actor["id"], "contributor")
            existing = conn.execute(
                "SELECT * FROM knowledge_assets "
                "WHERE source_investigation_id = ? AND source_project_id = ? "
                "AND title = ? ORDER BY created_at ASC, id ASC LIMIT 1",
                (row["id"], row["project_id"], title)).fetchone()
            if existing is not None:
                asset = self._knowledge_dict(conn, existing)
                asset["created"] = False
                return asset
            validation_status = self._promotion_validation_status(row)
            ai_generated = bool(row["ai_assisted"])
            metadata = {
                "investigation_id": row["id"],
                "execution_id": row["execution_id"],
                "project_id": row["project_id"],
                "artifact_id": row["artifact_id"],
                "finding_id": finding_id,
                "investigation_validation_status": row["validation_status"],
                "derived_from_validation_status": row["validation_status"],
                "promoted_by": actor["id"],
            }
            asset = self.publish_knowledge(
                actor["id"], row["project_id"], asset_type, title,
                description=description, content_text=content_text,
                source_investigation_id=row["id"], source_version=None,
                validation_status=validation_status,
                ai_generated=ai_generated, metadata=metadata,
                visibility="project")
            self.add_investigation_ref(
                actor["id"], row["id"], "knowledge", asset["id"],
                label="promoted finding")
            project = self._project_row(conn, row["project_id"])
            org_id = project["org_id"] if project is not None else None
            self._activity(conn, actor["id"],
                           "investigation.knowledge_promoted",
                           project_id=row["project_id"], org_id=org_id,
                           target_type="investigation", target_id=row["id"],
                           summary="promoted investigation finding to knowledge",
                           metadata={"knowledge_id": asset["id"]})
            asset = dict(asset)
            asset["created"] = True
            return asset

    def list_promoted_investigation_knowledge(self, actor_id: Optional[str],
                                              investigation_id: str
                                              ) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_row_for(
                conn, investigation_id, actor_id, "viewer")
            rows = conn.execute(
                "SELECT DISTINCT k.* FROM knowledge_assets k "
                "LEFT JOIN investigation_refs r ON "
                "r.target_type = 'knowledge' AND r.target_id = k.id "
                "AND r.investigation_id = ? "
                "WHERE r.id IS NOT NULL OR k.source_investigation_id = ? "
                "ORDER BY k.created_at ASC, k.id ASC",
                (row["id"], row["id"])).fetchall()
            items: List[Dict[str, Any]] = []
            for r in rows:
                item: Dict[str, Any] = {
                    "id": r["id"],
                    "title": r["title"],
                    "asset_type": r["asset_type"],
                    "validation_status": r["validation_status"],
                    "visibility": r["visibility"],
                    "created_at": r["created_at"],
                }
                metadata = self._json_load(r["metadata_json"], {})
                if isinstance(metadata, dict):
                    for key in ("investigation_validation_status",
                                "derived_from_validation_status"):
                        if key in metadata:
                            item[key] = metadata[key]
                items.append(item)
            return {"investigation_id": row["id"], "items": items,
                    "total": len(items)}
