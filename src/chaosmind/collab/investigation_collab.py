"""Service methods for Phase 13 investigation collaboration."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .base import ROLE_RANK, _max_role
from .errors import ForbiddenError, NotFoundError, ValidationError
from .security import clean_text

INVESTIGATION_MEMBER_ROLES = ("viewer", "contributor", "admin")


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
