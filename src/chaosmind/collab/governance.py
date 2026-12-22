"""Knowledge governance and cross-project review workflows."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .errors import ForbiddenError, NotFoundError, ValidationError
from .security import clean_text
from .base import ROLE_RANK

REVIEW_TYPES = ("clarify", "challenge", "support", "revalidate",
                "reject_recommendation", "deprecation_recommendation")
REVIEW_STATUSES = ("open", "responded", "escalated", "resolved", "withdrawn")
EVIDENCE_TYPES = ("supporting", "contradictory")
GOVERNANCE_DECISIONS = ("confirm", "request_revalidation", "accept_recommendation",
                        "reject_recommendation", "deprecate", "supersede")


class KnowledgeGovernanceMixin:

    def _review_row(self, conn: Any, review_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM knowledge_reviews WHERE id = ?", (review_id,)).fetchone()

    def _knowledge_review_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        asset = conn.execute(
            "SELECT * FROM knowledge_assets WHERE id = ?", (row["knowledge_id"],)).fetchone()
        source_project = self._project_row(conn, asset["source_project_id"]) if asset else None
        receiving_project = self._project_row(conn, row["receiving_project_id"]) if row["receiving_project_id"] else None
        return {
            "id": row["id"],
            "knowledge_id": row["knowledge_id"],
            "source_knowledge_version": row["source_knowledge_version"],
            "knowledge": ({"id": asset["id"], "title": asset["title"],
                           "validation_status": asset["validation_status"]}
                          if asset else None),
            "source_project": ({"id": source_project["id"], "slug": source_project["slug"],
                                "name": source_project["name"]}
                               if source_project else None),
            "receiving_project": ({"id": receiving_project["id"],
                                   "slug": receiving_project["slug"],
                                   "name": receiving_project["name"]}
                                  if receiving_project else None),
            "receiving_investigation_id": row["receiving_investigation_id"],
            "reviewer": self._user_brief(conn, row["reviewer_id"]),
            "review_type": row["review_type"],
            "status": row["status"],
            "summary": row["summary"],
            "resolution": row["resolution"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "resolved_at": row["resolved_at"],
        }

    def _can_view_review(self, conn: Any, review: Any,
                         actor_id: Optional[str]) -> bool:
        asset = conn.execute(
            "SELECT * FROM knowledge_assets WHERE id = ?", (review["knowledge_id"],)).fetchone()
        if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
            return False
        if review["receiving_project_id"]:
            project = self._project_row(conn, review["receiving_project_id"])
            if project is not None and not self._can_view_project(conn, project, actor_id):
                return False
        return True

    def submit_knowledge_review(self, actor_id: Optional[str],
                                knowledge_id: str,
                                review_type: str,
                                summary: str,
                                receiving_project_reference: Optional[str] = None,
                                receiving_investigation_reference: Optional[str] = None,
                                source_version: Optional[int] = None) -> Dict[str, Any]:
        if review_type not in REVIEW_TYPES:
            raise ValidationError("invalid review type")
        summary = clean_text(summary, "summary", max_length=4000)
        if len(summary) < 3:
            raise ValidationError("review summary is too short")
        with self.db.transaction() as conn:
            asset = conn.execute(
                "SELECT * FROM knowledge_assets WHERE id = ?", (knowledge_id,)).fetchone()
            if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
                raise NotFoundError("knowledge asset not found")
            receiving_project_id = None
            if receiving_project_reference is not None:
                project = self._require_project_role(conn, receiving_project_reference,
                                                    actor_id, "contributor")
                receiving_project_id = project["id"]
            receiving_investigation_id = None
            if receiving_investigation_reference is not None:
                inv = conn.execute(
                    "SELECT * FROM investigations WHERE id = ?", (receiving_investigation_reference,)).fetchone()
                if inv is None or (receiving_project_id and inv["project_id"] != receiving_project_id):
                    raise ValidationError("investigation does not belong to this project")
                receiving_investigation_id = inv["id"]
            if source_version is None:
                source_version = asset["source_version"]
            review_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO knowledge_reviews(id, knowledge_id, source_knowledge_version, "
                "receiving_project_id, receiving_investigation_id, reviewer_id, review_type, "
                "status, summary, resolution, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, '', ?, ?)",
                (review_id, knowledge_id, source_version, receiving_project_id,
                 receiving_investigation_id, actor_id, review_type, summary, now, now),
            )
            conn.execute(
                "INSERT INTO knowledge_review_events(id, review_id, event_type, actor_id, "
                "from_status, to_status, note, created_at) VALUES (?, ?, 'submitted', ?, NULL, 'open', ?, ?)",
                (self.new_id(), review_id, actor_id, summary, now),
            )
            # notify source project owner/admin
            source_project = self._project_row(conn, asset["source_project_id"])
            if source_project is not None and source_project["owner_id"] != actor_id:
                self._notify(conn, source_project["owner_id"], actor_id, "knowledge_review",
                             "New review submitted for knowledge: " + asset["title"],
                             project_id=source_project["id"])
            self._activity(conn, actor_id, "knowledge.review_submitted",
                           project_id=source_project["id"] if source_project else None,
                           target_type="knowledge_review", target_id=review_id,
                           summary="submitted %s review" % review_type)
            row = self._review_row(conn, review_id)
            return self._knowledge_review_dict(conn, row)

    def list_knowledge_reviews(self, actor_id: Optional[str],
                               knowledge_id: Optional[str] = None,
                               project_reference: Optional[str] = None,
                               status: Optional[str] = None,
                               limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        if status is not None and status not in REVIEW_STATUSES:
            raise ValidationError("invalid review status")
        with self.db.transaction() as conn:
            clauses = []
            params: List[Any] = []
            if knowledge_id is not None:
                asset = conn.execute(
                    "SELECT * FROM knowledge_assets WHERE id = ?", (knowledge_id,)).fetchone()
                if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
                    raise NotFoundError("knowledge asset not found")
                clauses.append("knowledge_id = ?")
                params.append(knowledge_id)
            if project_reference is not None:
                project = self._require_project_view(conn, project_reference, actor_id)
                clauses.append("receiving_project_id = ?")
                params.append(project["id"])
            if status is not None:
                clauses.append("status = ?")
                params.append(status)
            where = " AND ".join(clauses) if clauses else "1=1"
            rows = conn.execute(
                "SELECT * FROM knowledge_reviews WHERE " + where +
                " ORDER BY created_at DESC", params,
            ).fetchall()
            items = []
            for row in rows:
                if not self._can_view_review(conn, row, actor_id):
                    continue
                items.append(self._knowledge_review_dict(conn, row))
            total = len(items)
            return {"reviews": items[offset:offset + limit], "total": total,
                    "limit": limit, "offset": offset}

    def get_knowledge_review(self, actor_id: Optional[str],
                             review_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._review_row(conn, review_id)
            if row is None or not self._can_view_review(conn, row, actor_id):
                raise NotFoundError("review not found")
            data = self._knowledge_review_dict(conn, row)
            # evidence
            ev_rows = conn.execute(
                "SELECT * FROM knowledge_review_evidence WHERE review_id = ?",
                (review_id,)).fetchall()
            data["evidence"] = [self._review_evidence_dict(r) for r in ev_rows]
            return data

    def _review_evidence_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "evidence_type": row["evidence_type"],
            "entity": {"type": row["entity_type"], "id": row["entity_id"]},
            "note": row["note"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
        }

    def add_review_response(self, actor_id: Optional[str],
                            review_id: str,
                            message: str,
                            status: Optional[str] = None) -> Dict[str, Any]:
        message = clean_text(message, "message", max_length=4000)
        if len(message) < 1:
            raise ValidationError("response message is required")
        if status is not None and status not in REVIEW_STATUSES:
            raise ValidationError("invalid review status")
        with self.db.transaction() as conn:
            row = self._review_row(conn, review_id)
            if row is None or not self._can_view_review(conn, row, actor_id):
                raise NotFoundError("review not found")
            asset = conn.execute(
                "SELECT * FROM knowledge_assets WHERE id = ?", (row["knowledge_id"],)).fetchone()
            source_project = self._project_row(conn, asset["source_project_id"]) if asset else None
            is_source_admin = False
            if source_project is not None:
                try:
                    self._require_project_role(conn, source_project["id"], actor_id, "admin")
                    is_source_admin = True
                except Exception:
                    is_source_admin = False
            is_reviewer = row["reviewer_id"] == actor_id
            if status == "withdrawn" and not (is_reviewer or is_source_admin):
                raise ForbiddenError("insufficient permission")
            if status in ("resolved", "escalated") and not is_source_admin:
                raise ForbiddenError("insufficient permission")
            if status is None:
                status = "responded"
            from_status = row["status"]
            now = self.now_iso()
            conn.execute(
                "UPDATE knowledge_reviews SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, review_id),
            )
            if status == "resolved":
                conn.execute(
                    "UPDATE knowledge_reviews SET resolved_at = ?, resolution = ? WHERE id = ?",
                    (now, message, review_id),
                )
            conn.execute(
                "INSERT INTO knowledge_review_events(id, review_id, event_type, actor_id, "
                "from_status, to_status, note, created_at) VALUES (?, ?, 'response', ?, ?, ?, ?, ?)",
                (self.new_id(), review_id, actor_id, from_status, status, message, now),
            )
            if row["reviewer_id"] != actor_id:
                self._notify(conn, row["reviewer_id"], actor_id, "knowledge_review_response",
                             "Response received for your review", project_id=row["receiving_project_id"])
            self._activity(conn, actor_id, "knowledge.review_responded",
                           target_type="knowledge_review", target_id=review_id,
                           summary="responded to review")
            updated = self._review_row(conn, review_id)
            return self._knowledge_review_dict(conn, updated)

    def add_review_evidence(self, actor_id: Optional[str],
                            review_id: str,
                            evidence_type: str,
                            entity_type: str,
                            entity_id: str,
                            note: str = "") -> Dict[str, Any]:
        if evidence_type not in EVIDENCE_TYPES:
            raise ValidationError("invalid evidence type")
        if entity_type not in ("project", "investigation", "knowledge", "artifact"):
            raise ValidationError("invalid entity type")
        note = clean_text(note, "note", max_length=2000, allow_empty=True)
        with self.db.transaction() as conn:
            review = self._review_row(conn, review_id)
            if review is None or not self._can_view_review(conn, review, actor_id):
                raise NotFoundError("review not found")
            # view entity
            if entity_type == "project":
                ent = self._project_row(conn, entity_id)
                if ent is None or not self._can_view_project(conn, ent, actor_id):
                    raise NotFoundError("entity not found")
            elif entity_type == "investigation":
                ent = conn.execute("SELECT * FROM investigations WHERE id = ?", (entity_id,)).fetchone()
                if ent is None:
                    raise NotFoundError("entity not found")
                proj = self._project_row(conn, ent["project_id"])
                if proj is None or not self._can_view_project(conn, proj, actor_id):
                    raise NotFoundError("entity not found")
            elif entity_type == "knowledge":
                ent = conn.execute("SELECT * FROM knowledge_assets WHERE id = ?", (entity_id,)).fetchone()
                if ent is None or not self._can_view_knowledge(conn, ent, actor_id):
                    raise NotFoundError("entity not found")
            elif entity_type == "artifact":
                ent = conn.execute("SELECT * FROM artifacts WHERE id = ? AND deleted_at IS NULL", (entity_id,)).fetchone()
                if ent is None:
                    raise NotFoundError("entity not found")
                proj = self._project_row(conn, ent["project_id"])
                if proj is None or not self._can_view_project(conn, proj, actor_id):
                    raise NotFoundError("entity not found")
            eid = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO knowledge_review_evidence(id, review_id, evidence_type, "
                "entity_type, entity_id, note, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (eid, review_id, evidence_type, entity_type, entity_id, note, actor_id, now),
            )
            conn.execute(
                "INSERT INTO knowledge_review_events(id, review_id, event_type, actor_id, "
                "from_status, to_status, note, created_at) VALUES (?, ?, 'evidence_added', ?, ?, ?, ?, ?)",
                (self.new_id(), review_id, actor_id, review["status"], review["status"],
                 evidence_type + " evidence added", now),
            )
            self._activity(conn, actor_id, "knowledge.review_evidence_added",
                           target_type="knowledge_review", target_id=review_id,
                           summary="added %s evidence" % evidence_type)
            row = conn.execute(
                "SELECT * FROM knowledge_review_evidence WHERE id = ?", (eid,)).fetchone()
            return self._review_evidence_dict(row)

    def escalate_review(self, actor_id: Optional[str],
                        review_id: str, note: str = "") -> Dict[str, Any]:
        note = clean_text(note, "note", max_length=2000, allow_empty=True)
        with self.db.transaction() as conn:
            row = self._review_row(conn, review_id)
            if row is None or not self._can_view_review(conn, row, actor_id):
                raise NotFoundError("review not found")
            asset = conn.execute(
                "SELECT * FROM knowledge_assets WHERE id = ?", (row["knowledge_id"],)).fetchone()
            source_project = self._project_row(conn, asset["source_project_id"]) if asset else None
            # any participant can escalate; source admin not required
            from_status = row["status"]
            now = self.now_iso()
            conn.execute(
                "UPDATE knowledge_reviews SET status = 'escalated', updated_at = ? WHERE id = ?",
                (now, review_id),
            )
            conn.execute(
                "INSERT INTO knowledge_review_events(id, review_id, event_type, actor_id, "
                "from_status, to_status, note, created_at) VALUES (?, ?, 'escalated', ?, ?, 'escalated', ?, ?)",
                (self.new_id(), review_id, actor_id, from_status, note, now),
            )
            if source_project is not None and source_project["owner_id"] != actor_id:
                self._notify(conn, source_project["owner_id"], actor_id, "knowledge_review_escalated",
                             "Review escalated for knowledge: " + (asset["title"] if asset else ""),
                             project_id=source_project["id"])
            self._activity(conn, actor_id, "knowledge.review_escalated",
                           target_type="knowledge_review", target_id=review_id,
                           summary="escalated review")
            updated = self._review_row(conn, review_id)
            return self._knowledge_review_dict(conn, updated)

    def resolve_review(self, actor_id: Optional[str],
                       review_id: str, resolution: str,
                       status: str = "resolved") -> Dict[str, Any]:
        if status not in ("resolved", "withdrawn"):
            raise ValidationError("invalid resolution status")
        resolution = clean_text(resolution, "resolution", max_length=4000)
        with self.db.transaction() as conn:
            row = self._review_row(conn, review_id)
            if row is None or not self._can_view_review(conn, row, actor_id):
                raise NotFoundError("review not found")
            asset = conn.execute(
                "SELECT * FROM knowledge_assets WHERE id = ?", (row["knowledge_id"],)).fetchone()
            source_project = self._project_row(conn, asset["source_project_id"]) if asset else None
            if source_project is None:
                raise NotFoundError("knowledge asset not found")
            self._require_project_role(conn, source_project["id"], actor_id, "admin")
            from_status = row["status"]
            now = self.now_iso()
            conn.execute(
                "UPDATE knowledge_reviews SET status = ?, resolution = ?, updated_at = ?, "
                "resolved_at = ? WHERE id = ?",
                (status, resolution, now, now, review_id),
            )
            conn.execute(
                "INSERT INTO knowledge_review_events(id, review_id, event_type, actor_id, "
                "from_status, to_status, note, created_at) VALUES (?, ?, 'resolved', ?, ?, ?, ?, ?)",
                (self.new_id(), review_id, actor_id, from_status, status, resolution, now),
            )
            if row["reviewer_id"] != actor_id:
                self._notify(conn, row["reviewer_id"], actor_id, "knowledge_review_resolved",
                             "Your review was resolved", project_id=row["receiving_project_id"])
            self._activity(conn, actor_id, "knowledge.review_resolved",
                           target_type="knowledge_review", target_id=review_id,
                           summary="resolved review")
            updated = self._review_row(conn, review_id)
            return self._knowledge_review_dict(conn, updated)

    def record_governance_decision(self, actor_id: Optional[str],
                                   knowledge_id: str,
                                   review_id: Optional[str] = None,
                                   decision_type: str = "confirm",
                                   rationale: str = "",
                                   new_validation_status: Optional[str] = None) -> Dict[str, Any]:
        if decision_type not in GOVERNANCE_DECISIONS:
            raise ValidationError("invalid decision type")
        rationale = clean_text(rationale, "rationale", max_length=4000)
        if len(rationale) < 1:
            raise ValidationError("rationale is required")
        if new_validation_status is not None and new_validation_status not in VALIDATION_STATUSES:
            raise ValidationError("invalid validation status")
        with self.db.transaction() as conn:
            asset = conn.execute(
                "SELECT * FROM knowledge_assets WHERE id = ?", (knowledge_id,)).fetchone()
            if asset is None:
                raise NotFoundError("knowledge asset not found")
            source_project = self._project_row(conn, asset["source_project_id"])
            if source_project is None:
                raise NotFoundError("knowledge asset not found")
            self._require_project_role(conn, source_project["id"], actor_id, "admin")
            if new_validation_status is not None:
                # enforce AI-generated rule
                if bool(asset["ai_generated"]) and new_validation_status in (
                        "experimentally_evaluated", "independently_validated"):
                    raise ValidationError(
                        "AI-generated assets cannot be marked as experimentally evaluated "
                        "or independently validated without human verification")
            review = None
            if review_id is not None:
                review = self._review_row(conn, review_id)
                if review is None or review["knowledge_id"] != knowledge_id:
                    raise ValidationError("review does not match knowledge asset")
            previous_status = asset["validation_status"]
            decision_id = self.new_id()
            now = self.now_iso()
            knowledge_version = asset["source_version"] if asset["source_version"] is not None else (asset["version"] if "version" in asset.keys() else 1)
            conn.execute(
                "INSERT INTO knowledge_governance_decisions(id, review_id, knowledge_id, "
                "knowledge_version, decision_maker_id, decision_type, previous_status, "
                "new_status, rationale, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (decision_id, review_id, knowledge_id, knowledge_version, actor_id,
                 decision_type, previous_status, new_validation_status, rationale, now),
            )
            if new_validation_status is not None and new_validation_status != previous_status:
                conn.execute(
                    "UPDATE knowledge_assets SET validation_status = ?, updated_at = ? WHERE id = ?",
                    (new_validation_status, now, knowledge_id),
                )
                self._record_validation_event(conn, knowledge_id, previous_status,
                                             new_validation_status, actor_id, [], rationale)
            # event on review if linked
            if review is not None:
                conn.execute(
                    "INSERT INTO knowledge_review_events(id, review_id, event_type, actor_id, "
                    "from_status, to_status, note, created_at) VALUES (?, ?, 'governance_decision', ?, ?, ?, ?, ?)",
                    (self.new_id(), review_id, actor_id, review["status"], review["status"], decision_type, now),
                )
            self._activity(conn, actor_id, "knowledge.governance_decision",
                           project_id=source_project["id"], org_id=(source_project["org_id"] if "org_id" in source_project.keys() else None),
                           target_type="knowledge_governance_decision", target_id=decision_id,
                           summary="recorded %s governance decision" % decision_type)
            if review is not None and review["reviewer_id"] != actor_id:
                self._notify(conn, review["reviewer_id"], actor_id, "knowledge_governance_decision",
                             "Governance decision recorded for reviewed knowledge",
                             project_id=review["receiving_project_id"])
            row = conn.execute(
                "SELECT * FROM knowledge_governance_decisions WHERE id = ?", (decision_id,)).fetchone()
            return self._governance_decision_dict(conn, row)

    def _governance_decision_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "review_id": row["review_id"],
            "knowledge_id": row["knowledge_id"],
            "knowledge_version": row["knowledge_version"],
            "decision_maker": self._user_brief(conn, row["decision_maker_id"]),
            "decision_type": row["decision_type"],
            "previous_status": row["previous_status"],
            "new_status": row["new_status"],
            "rationale": row["rationale"],
            "created_at": row["created_at"],
        }

    def list_governance_decisions(self, actor_id: Optional[str],
                                  knowledge_id: Optional[str] = None,
                                  review_id: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            clauses = []
            params: List[Any] = []
            if knowledge_id is not None:
                asset = conn.execute(
                    "SELECT * FROM knowledge_assets WHERE id = ?", (knowledge_id,)).fetchone()
                if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
                    raise NotFoundError("knowledge asset not found")
                clauses.append("knowledge_id = ?")
                params.append(knowledge_id)
            if review_id is not None:
                review = self._review_row(conn, review_id)
                if review is None or not self._can_view_review(conn, review, actor_id):
                    raise NotFoundError("review not found")
                clauses.append("review_id = ?")
                params.append(review_id)
            where = " AND ".join(clauses) if clauses else "1=1"
            rows = conn.execute(
                "SELECT * FROM knowledge_governance_decisions WHERE " + where +
                " ORDER BY created_at DESC", params,
            ).fetchall()
            items = [self._governance_decision_dict(conn, r) for r in rows]
            return {"decisions": items, "total": len(items)}

    def list_review_events(self, actor_id: Optional[str],
                           review_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            review = self._review_row(conn, review_id)
            if review is None or not self._can_view_review(conn, review, actor_id):
                raise NotFoundError("review not found")
            rows = conn.execute(
                "SELECT * FROM knowledge_review_events WHERE review_id = ? "
                "ORDER BY created_at ASC", (review_id,)).fetchall()
            events = [{
                "id": r["id"],
                "event_type": r["event_type"],
                "actor": self._user_brief(conn, r["actor_id"]),
                "from_status": r["from_status"],
                "to_status": r["to_status"],
                "note": r["note"],
                "created_at": r["created_at"],
            } for r in rows]
            return {"review_id": review_id, "events": events}


# import VALIDATION_STATUSES from knowledge module
from .knowledge import VALIDATION_STATUSES
