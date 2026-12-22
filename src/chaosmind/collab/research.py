"""Organization-scale research operations: programmes, relationships,
cross-project investigations, milestones, workflows and dashboards."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from .security import clean_text


RELATION_TYPES = ("depends_on", "related", "prerequisite", "extends",
                  "conflicts_with", "reuses")
INV_LINK_TYPES = ("related", "extends", "contradicts", "reuses_evidence",
                  "shared_hypothesis", "depends_on")
MILESTONE_STATUSES = ("open", "in_progress", "completed", "blocked", "cancelled")
PROGRAMME_STATUSES = ("active", "paused", "completed", "archived")


class ResearchMixin:

    # ------------------------------------------------------------------
    # Research programmes
    # ------------------------------------------------------------------
    def _programme_row(self, conn: Any, org_id: str, reference: str) -> Any:
        return conn.execute(
            "SELECT * FROM research_programmes WHERE org_id = ? AND (id = ? OR slug = ? COLLATE NOCASE)",
            (org_id, reference, reference),
        ).fetchone()

    def _programme_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        project_count = conn.execute(
            "SELECT COUNT(*) AS n FROM projects WHERE programme_id = ?",
            (row["id"],),
        ).fetchone()["n"]
        return {
            "id": row["id"],
            "org_id": row["org_id"],
            "slug": row["slug"],
            "name": row["name"],
            "description": row["description"],
            "discipline": row["discipline"],
            "objective": row["objective"],
            "status": row["status"],
            "owner": self._user_brief(conn, row["owner_id"]),
            "project_count": project_count,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_research_programme(self, actor_id: Optional[str],
                                  org_reference: str, name: str,
                                  slug: Optional[str] = None,
                                  description: str = "",
                                  discipline: Optional[str] = None,
                                  objective: Optional[str] = None,
                                  status: str = "active") -> Dict[str, Any]:
        name = clean_text(name, "name", max_length=120)
        if len(name) < 2:
            raise ValidationError("programme name is too short")
        description = clean_text(description, "description", max_length=4000,
                                 allow_empty=True)
        if discipline is not None:
            discipline = clean_text(discipline, "discipline", max_length=80,
                                    allow_empty=True) or None
        if objective is not None:
            objective = clean_text(objective, "objective", max_length=2000,
                                  allow_empty=True) or None
        if status not in PROGRAMME_STATUSES:
            raise ValidationError("invalid programme status")
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "admin")
            if slug is not None:
                from .security import validate_slug
                slug = validate_slug(slug)
                existing = conn.execute(
                    "SELECT 1 FROM research_programmes WHERE org_id = ? AND slug = ? COLLATE NOCASE",
                    (org["id"], slug),
                ).fetchone()
                if existing is not None:
                    raise ConflictError("programme slug is already in use")
            else:
                from .security import slugify
                base = slugify(name, "programme")
                slug = self._unique_slug(conn, "research_programmes", base,
                                         scope_column="org_id", scope_value=org["id"])
            programme_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO research_programmes(id, org_id, slug, name, description, "
                "discipline, objective, status, owner_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (programme_id, org["id"], slug, name, description, discipline,
                 objective, status, actor_id, now, now),
            )
            self._activity(conn, actor_id, "research_programme.created",
                           org_id=org["id"], target_type="research_programme",
                           target_id=programme_id,
                           summary="created research programme " + name)
            row = conn.execute("SELECT * FROM research_programmes WHERE id = ?",
                               (programme_id,)).fetchone()
            return self._programme_dict(conn, row)

    def list_research_programmes(self, actor_id: Optional[str],
                                 org_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM research_programmes WHERE org_id = ? ORDER BY created_at ASC",
                (org["id"],),
            ).fetchall()
            return {"organization_id": org["id"],
                    "programmes": [self._programme_dict(conn, r) for r in rows]}

    def get_research_programme(self, actor_id: Optional[str],
                               org_reference: str,
                               programme_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "viewer")
            row = self._programme_row(conn, org["id"], programme_reference)
            if row is None:
                raise NotFoundError("research programme not found")
            return self._programme_dict(conn, row)

    def update_research_programme(self, actor_id: Optional[str],
                                  org_reference: str,
                                  programme_reference: str,
                                  name: Optional[str] = None,
                                  description: Optional[str] = None,
                                  discipline: Optional[str] = None,
                                  objective: Optional[str] = None,
                                  status: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "admin")
            row = self._programme_row(conn, org["id"], programme_reference)
            if row is None:
                raise NotFoundError("research programme not found")
            updates = []
            params: List[Any] = []
            if name is not None:
                clean = clean_text(name, "name", max_length=120)
                if len(clean) < 2:
                    raise ValidationError("programme name is too short")
                updates.append("name = ?")
                params.append(clean)
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(description, "description", max_length=4000,
                                         allow_empty=True))
            if discipline is not None:
                updates.append("discipline = ?")
                params.append(clean_text(discipline, "discipline", max_length=80,
                                         allow_empty=True) or None)
            if objective is not None:
                updates.append("objective = ?")
                params.append(clean_text(objective, "objective", max_length=2000,
                                         allow_empty=True) or None)
            if status is not None:
                if status not in PROGRAMME_STATUSES:
                    raise ValidationError("invalid programme status")
                updates.append("status = ?")
                params.append(status)
            if not updates:
                raise ValidationError("no programme fields supplied")
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(row["id"])
            conn.execute("UPDATE research_programmes SET " + ", ".join(updates) +
                         " WHERE id = ?", params)
            self._activity(conn, actor_id, "research_programme.updated",
                           org_id=org["id"], target_type="research_programme",
                           target_id=row["id"], summary="updated research programme")
            updated = conn.execute("SELECT * FROM research_programmes WHERE id = ?",
                                  (row["id"],)).fetchone()
            return self._programme_dict(conn, updated)

    def assign_project_programme(self, actor_id: Optional[str],
                                project_reference: str,
                                programme_reference: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id, "admin")
            if programme_reference is None:
                conn.execute("UPDATE projects SET programme_id = NULL, updated_at = ? WHERE id = ?",
                             (self.now_iso(), project["id"]))
                self._activity(conn, actor_id, "project.programme_cleared",
                               project_id=project["id"], org_id=project["org_id"],
                               target_type="project", target_id=project["id"],
                               summary="cleared research programme")
                return self._project_detail(conn, self._project_row(conn, project["id"]), actor_id)
            org_id = project["org_id"]
            if org_id is None:
                raise ValidationError("project must belong to an organization to join a programme")
            prog = self._programme_row(conn, org_id, programme_reference)
            if prog is None:
                raise NotFoundError("research programme not found")
            # actor must be admin in programme org
            self._require_org_role(conn, org_id, actor_id, "admin")
            conn.execute("UPDATE projects SET programme_id = ?, updated_at = ? WHERE id = ?",
                         (prog["id"], self.now_iso(), project["id"]))
            self._activity(conn, actor_id, "project.programme_assigned",
                           project_id=project["id"], org_id=org_id,
                           target_type="project", target_id=project["id"],
                           summary="assigned project to programme " + prog["name"],
                           metadata={"programme_id": prog["id"]})
            return self._project_detail(conn, self._project_row(conn, project["id"]), actor_id)

    # ------------------------------------------------------------------
    # Project relationships
    # ------------------------------------------------------------------
    def create_project_relationship(self, actor_id: Optional[str],
                                   source_project_reference: str,
                                   target_project_reference: str,
                                   relation_type: str = "related") -> Dict[str, Any]:
        if relation_type not in RELATION_TYPES:
            raise ValidationError("invalid project relation type")
        with self.db.transaction() as conn:
            source = self._require_project_role(conn, source_project_reference, actor_id, "contributor")
            target = self._require_project_role(conn, target_project_reference, actor_id, "contributor")
            if source["id"] == target["id"]:
                raise ValidationError("a project cannot relate to itself")
            existing = conn.execute(
                "SELECT id FROM project_relationships WHERE source_project_id = ? "
                "AND target_project_id = ? AND relation_type = ?",
                (source["id"], target["id"], relation_type),
            ).fetchone()
            if existing is not None:
                raise ConflictError("this project relationship already exists")
            rel_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO project_relationships(id, source_project_id, target_project_id, "
                "relation_type, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (rel_id, source["id"], target["id"], relation_type, actor_id, now),
            )
            self._activity(conn, actor_id, "project.relationship_created",
                           project_id=source["id"], org_id=source["org_id"],
                           target_type="project", target_id=target["id"],
                           summary="related project %s as %s" % (target["name"], relation_type),
                           metadata={"relation_type": relation_type,
                                     "target_project_id": target["id"]})
            return {
                "id": rel_id,
                "source_project_id": source["id"],
                "target_project_id": target["id"],
                "relation_type": relation_type,
                "created_by": self._user_brief(conn, actor_id),
                "created_at": now,
            }

    def list_project_relationships(self, actor_id: Optional[str],
                                   project_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            outgoing = conn.execute(
                "SELECT * FROM project_relationships WHERE source_project_id = ?",
                (project["id"],),
            ).fetchall()
            incoming = conn.execute(
                "SELECT * FROM project_relationships WHERE target_project_id = ?",
                (project["id"],),
            ).fetchall()
            def _row_to_dict(r):
                sp = self._project_row(conn, r["source_project_id"])
                tp = self._project_row(conn, r["target_project_id"])
                return {
                    "id": r["id"],
                    "source_project": self._project_summary(conn, sp) if sp else None,
                    "target_project": self._project_summary(conn, tp) if tp else None,
                    "relation_type": r["relation_type"],
                    "created_by": self._user_brief(conn, r["created_by"]),
                    "created_at": r["created_at"],
                }
            return {
                "project_id": project["id"],
                "outgoing": [_row_to_dict(r) for r in outgoing],
                "incoming": [_row_to_dict(r) for r in incoming],
            }

    # ------------------------------------------------------------------
    # Investigation links (cross-project)
    # ------------------------------------------------------------------
    def _investigation_project(self, conn: Any, investigation_id: str) -> Any:
        row = conn.execute("SELECT * FROM investigations WHERE id = ?",
                           (investigation_id,)).fetchone()
        if row is None:
            return None, None
        project = self._project_row(conn, row["project_id"])
        return row, project

    def link_investigations(self, actor_id: Optional[str],
                            source_investigation_id: str,
                            target_investigation_id: str,
                            relation_type: str = "related") -> Dict[str, Any]:
        if relation_type not in INV_LINK_TYPES:
            raise ValidationError("invalid investigation link type")
        if source_investigation_id == target_investigation_id:
            raise ValidationError("an investigation cannot link to itself")
        with self.db.transaction() as conn:
            src_row, src_project = self._investigation_project(conn, source_investigation_id)
            tgt_row, tgt_project = self._investigation_project(conn, target_investigation_id)
            if src_row is None or tgt_row is None or src_project is None or tgt_project is None:
                raise NotFoundError("investigation not found")
            # permission: contributor in both projects
            self._require_project_role(conn, src_project["id"], actor_id, "contributor")
            self._require_project_role(conn, tgt_project["id"], actor_id, "contributor")
            existing = conn.execute(
                "SELECT id FROM investigation_links WHERE source_investigation_id = ? "
                "AND target_investigation_id = ? AND relation_type = ?",
                (source_investigation_id, target_investigation_id, relation_type),
            ).fetchone()
            if existing is not None:
                raise ConflictError("this investigation link already exists")
            link_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO investigation_links(id, source_investigation_id, "
                "target_investigation_id, relation_type, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (link_id, source_investigation_id, target_investigation_id,
                 relation_type, actor_id, now),
            )
            self._activity(conn, actor_id, "investigation.linked",
                           project_id=src_project["id"], org_id=src_project["org_id"],
                           target_type="investigation", target_id=target_investigation_id,
                           summary="linked investigation %s (%s)" % (
                               target_investigation_id, relation_type),
                           metadata={"relation_type": relation_type,
                                     "source_investigation_id": source_investigation_id,
                                     "target_investigation_id": target_investigation_id})
            return {
                "id": link_id,
                "source_investigation_id": source_investigation_id,
                "target_investigation_id": target_investigation_id,
                "relation_type": relation_type,
                "created_by": self._user_brief(conn, actor_id),
                "created_at": now,
            }

    def list_investigation_links(self, actor_id: Optional[str],
                                 investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row, project = self._investigation_project(conn, investigation_id)
            if row is None or project is None:
                raise NotFoundError("investigation not found")
            self._require_project_role(conn, project["id"], actor_id, "viewer")
            outgoing = conn.execute(
                "SELECT * FROM investigation_links WHERE source_investigation_id = ?",
                (investigation_id,),
            ).fetchall()
            incoming = conn.execute(
                "SELECT * FROM investigation_links WHERE target_investigation_id = ?",
                (investigation_id,),
            ).fetchall()
            def _enrich(r, other_id):
                other_row, other_project = self._investigation_project(conn, other_id)
                return {
                    "id": r["id"],
                    "other_investigation": (self._investigation_summary(conn, other_row)
                                            if other_row is not None else None),
                    "other_project": (self._project_summary(conn, other_project)
                                      if other_project is not None else None),
                    "relation_type": r["relation_type"],
                    "created_by": self._user_brief(conn, r["created_by"]),
                    "created_at": r["created_at"],
                }
            return {
                "investigation_id": investigation_id,
                "outgoing": [_enrich(r, r["target_investigation_id"]) for r in outgoing],
                "incoming": [_enrich(r, r["source_investigation_id"]) for r in incoming],
            }

    def recommend_related_investigations(self, actor_id: Optional[str],
                                         investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row, project = self._investigation_project(conn, investigation_id)
            if row is None or project is None:
                raise NotFoundError("investigation not found")
            self._require_project_role(conn, project["id"], actor_id, "viewer")
            org_id = project["org_id"]
            # candidate investigations in same org (or globally public shared)
            candidates = []
            if org_id:
                proj_rows = conn.execute(
                    "SELECT id FROM projects WHERE org_id = ?", (org_id,),
                ).fetchall()
                project_ids = [p["id"] for p in proj_rows]
            else:
                project_ids = [project["id"]]
            # filter viewable
            viewable_projects = []
            for pid in project_ids:
                p = self._project_row(conn, pid)
                if p is not None and self._can_view_project(conn, p, actor_id):
                    viewable_projects.append(pid)
            if not viewable_projects:
                viewable_projects = [project["id"]]
            placeholders = ",".join("?" for _ in viewable_projects)
            rows = conn.execute(
                "SELECT * FROM investigations WHERE project_id IN (%s) AND id != ?" % placeholders,
                viewable_projects + [investigation_id],
            ).fetchall()
            source_result = self._json_load(row["result_json"], {})
            source_final = source_result.get("final", {}) or {}
            source_best = source_final.get("best") or {}
            recommendations = []
            contradictions = []
            for r in rows:
                rproj = self._project_row(conn, r["project_id"])
                if rproj is None or not self._can_view_project(conn, rproj, actor_id):
                    continue
                reason = None
                if r["domain"] == row["domain"]:
                    reason = "same_domain"
                r_result = self._json_load(r["result_json"], {})
                r_best = (r_result.get("final", {}) or {}).get("best") or {}
                # shared knowledge
                src_ka = set(self._json_load(row["config_json"], {}).get("knowledge_asset_ids", []))
                tgt_ka = set(self._json_load(r["config_json"], {}).get("knowledge_asset_ids", []))
                if src_ka and src_ka & tgt_ka:
                    reason = "shared_knowledge"
                if reason:
                    recommendations.append({
                        "investigation": self._investigation_summary(conn, r),
                        "project": self._project_summary(conn, rproj),
                        "reason": reason,
                        "advisory": True,
                    })
                # potential contradiction: same domain but different best feasibility
                if r["domain"] == row["domain"]:
                    if bool(source_best.get("feasible")) != bool(r_best.get("feasible")):
                        contradictions.append({
                            "investigation_id": r["id"],
                            "source_feasible": source_best.get("feasible"),
                            "other_feasible": r_best.get("feasible"),
                            "note": "Potential conflicting feasibility outcome; requires human review.",
                        })
            return {
                "investigation_id": investigation_id,
                "recommendations": recommendations,
                "potential_contradictions": contradictions,
                "authority": "advisory",
                "measured": False,
            }

    def consolidate_investigations(self, actor_id: Optional[str],
                                   investigation_ids: List[str]) -> Dict[str, Any]:
        if not isinstance(investigation_ids, list) or not investigation_ids:
            raise ValidationError("investigation_ids must be a non-empty list")
        unique = []
        seen = set()
        for iid in investigation_ids:
            if not isinstance(iid, str):
                raise ValidationError("investigation ids must be strings")
            if iid in seen:
                continue
            seen.add(iid)
            unique.append(iid)
        with self.db.transaction() as conn:
            investigations = []
            projects = []
            project_ids = set()
            domains = set()
            knowledge_ids = set()
            for iid in unique:
                row = conn.execute("SELECT * FROM investigations WHERE id = ?", (iid,)).fetchone()
                if row is None:
                    raise NotFoundError("investigation not found: " + iid)
                project = self._project_row(conn, row["project_id"])
                if project is None or not self._can_view_project(conn, project, actor_id):
                    raise NotFoundError("investigation not found: " + iid)
                # require at least viewer; cross-project read allowed if viewable
                self._require_project_role(conn, project["id"], actor_id, "viewer")
                investigations.append(self._investigation_summary(conn, row))
                if project["id"] not in project_ids:
                    project_ids.add(project["id"])
                    projects.append(self._project_summary(conn, project))
                domains.add(row["domain"])
                cfg = self._json_load(row["config_json"], {})
                for kid in cfg.get("knowledge_asset_ids", []) or []:
                    knowledge_ids.add(kid)
            # knowledge assets viewable
            knowledge_assets = []
            for kid in knowledge_ids:
                krow = conn.execute("SELECT * FROM knowledge_assets WHERE id = ?", (kid,)).fetchone()
                if krow is not None and self._can_view_knowledge(conn, krow, actor_id):
                    knowledge_assets.append(self._knowledge_dict(conn, krow))
            # contradictions heuristic
            contradictions = []
            feasible_map = {}
            for inv in investigations:
                # reload result
                pass
            # Build consolidated report text (advisory)
            report = {
                "title": "Consolidated research report",
                "investigation_count": len(investigations),
                "project_count": len(projects),
                "domains": sorted(domains),
                "investigations": investigations,
                "projects": projects,
                "knowledge_assets": knowledge_assets,
                "cross_project": len(projects) > 1,
                "advisory": True,
                "authority": "advisory",
                "note": ("Consolidated view preserves source identity and provenance; "
                         "AI summaries are advisory and not authoritative."),
            }
            return report

    # ------------------------------------------------------------------
    # Milestones
    # ------------------------------------------------------------------
    def _milestone_row(self, conn: Any, milestone_id: str) -> Any:
        return conn.execute("SELECT * FROM milestones WHERE id = ?", (milestone_id,)).fetchone()

    def _milestone_permission(self, conn: Any, milestone: Any, actor_id: Optional[str],
                              minimum: str = "viewer") -> None:
        if milestone["project_id"]:
            self._require_project_role(conn, milestone["project_id"], actor_id, minimum)
        elif milestone["org_id"]:
            self._require_org_role(conn, milestone["org_id"], actor_id, minimum)
        else:
            raise NotFoundError("milestone not found")

    def _milestone_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        project = self._project_row(conn, row["project_id"]) if row["project_id"] else None
        org = self._org_row(conn, row["org_id"]) if row["org_id"] else None
        task_count = conn.execute(
            "SELECT COUNT(*) AS n FROM tasks WHERE milestone_id = ?", (row["id"],),
        ).fetchone()["n"]
        done_count = conn.execute(
            "SELECT COUNT(*) AS n FROM tasks WHERE milestone_id = ? AND status = 'done'",
            (row["id"],),
        ).fetchone()["n"]
        return {
            "id": row["id"],
            "project": ({"id": project["id"], "slug": project["slug"], "name": project["name"]}
                        if project else None),
            "organization": ({"id": org["id"], "slug": org["slug"], "name": org["name"]}
                             if org else None),
            "title": row["title"],
            "description": row["description"],
            "status": row["status"],
            "due_date": row["due_date"],
            "assignee": self._user_brief(conn, row["assignee_id"]),
            "created_by": self._user_brief(conn, row["created_by"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "task_count": task_count,
            "completed_task_count": done_count,
        }

    def create_milestone(self, actor_id: Optional[str],
                         title: str, description: str = "",
                         project_reference: Optional[str] = None,
                         org_reference: Optional[str] = None,
                         status: str = "open",
                         due_date: Optional[str] = None,
                         assignee_id: Optional[str] = None) -> Dict[str, Any]:
        title = clean_text(title, "title", max_length=200)
        if len(title) < 1:
            raise ValidationError("milestone title is required")
        description = clean_text(description, "description", max_length=4000, allow_empty=True)
        if status not in MILESTONE_STATUSES:
            raise ValidationError("invalid milestone status")
        if project_reference is None and org_reference is None:
            raise ValidationError("milestone requires a project or organization")
        with self.db.transaction() as conn:
            project_id = None
            org_id = None
            if project_reference is not None:
                project = self._require_project_role(conn, project_reference, actor_id, "admin")
                project_id = project["id"]
                org_id = project["org_id"]
            if org_reference is not None:
                org = self._require_org_role(conn, org_reference, actor_id, "admin")
                org_id = org["id"]
            if assignee_id is not None:
                self._require_actor(conn, assignee_id)
            milestone_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO milestones(id, project_id, org_id, title, description, status, "
                "due_date, assignee_id, created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (milestone_id, project_id, org_id, title, description, status,
                 due_date, assignee_id, actor_id, now, now),
            )
            if assignee_id and assignee_id != actor_id:
                self._notify(conn, assignee_id, actor_id, "milestone",
                             "You were assigned a milestone: " + title,
                             project_id=project_id,
                             link=("/projects/" + project["slug"]) if project_id else "/organizations")
            self._activity(conn, actor_id, "milestone.created",
                           project_id=project_id, org_id=org_id,
                           target_type="milestone", target_id=milestone_id,
                           summary="created milestone " + title)
            row = self._milestone_row(conn, milestone_id)
            return self._milestone_dict(conn, row)

    def list_milestones(self, actor_id: Optional[str],
                        project_reference: Optional[str] = None,
                        org_reference: Optional[str] = None,
                        status: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            if project_reference is not None:
                project = self._require_project_view(conn, project_reference, actor_id)
                clauses = ["project_id = ?"]
                params: List[Any] = [project["id"]]
            elif org_reference is not None:
                org = self._require_org_role(conn, org_reference, actor_id, "viewer")
                clauses = ["org_id = ?"]
                params = [org["id"]]
            else:
                raise ValidationError("project or organization is required")
            if status is not None:
                if status not in MILESTONE_STATUSES:
                    raise ValidationError("invalid milestone status")
                clauses.append("status = ?")
                params.append(status)
            rows = conn.execute(
                "SELECT * FROM milestones WHERE " + " AND ".join(clauses) +
                " ORDER BY created_at ASC", params,
            ).fetchall()
            return {"milestones": [self._milestone_dict(conn, r) for r in rows]}

    def update_milestone(self, actor_id: Optional[str], milestone_id: str,
                         title: Optional[str] = None,
                         description: Optional[str] = None,
                         status: Optional[str] = None,
                         due_date: Optional[str] = None,
                         assignee_id: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._milestone_row(conn, milestone_id)
            if row is None:
                raise NotFoundError("milestone not found")
            self._milestone_permission(conn, row, actor_id, "admin")
            updates = []
            params: List[Any] = []
            if title is not None:
                updates.append("title = ?")
                params.append(clean_text(title, "title", max_length=200))
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(description, "description", max_length=4000,
                                         allow_empty=True))
            if status is not None:
                if status not in MILESTONE_STATUSES:
                    raise ValidationError("invalid milestone status")
                updates.append("status = ?")
                params.append(status)
            if due_date is not None:
                updates.append("due_date = ?")
                params.append(due_date)
            if assignee_id is not None:
                if assignee_id == "":
                    assignee_id = None
                else:
                    self._require_actor(conn, assignee_id)
                updates.append("assignee_id = ?")
                params.append(assignee_id)
            if not updates:
                raise ValidationError("no milestone fields supplied")
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(milestone_id)
            conn.execute("UPDATE milestones SET " + ", ".join(updates) +
                         " WHERE id = ?", params)
            self._activity(conn, actor_id, "milestone.updated",
                           project_id=row["project_id"], org_id=row["org_id"],
                           target_type="milestone", target_id=milestone_id,
                           summary="updated milestone")
            updated = self._milestone_row(conn, milestone_id)
            return self._milestone_dict(conn, updated)

    # ------------------------------------------------------------------
    # Task dependencies
    # ------------------------------------------------------------------
    def _task_row(self, conn: Any, task_id: str) -> Any:
        return conn.execute("SELECT * FROM tasks WHERE id = ? AND deleted_at IS NULL",
                            (task_id,)).fetchone()

    def add_task_dependency(self, actor_id: Optional[str], task_id: str,
                            depends_on_task_id: str) -> Dict[str, Any]:
        if task_id == depends_on_task_id:
            raise ValidationError("a task cannot depend on itself")
        with self.db.transaction() as conn:
            task = self._task_row(conn, task_id)
            dep = self._task_row(conn, depends_on_task_id)
            if task is None or dep is None:
                raise NotFoundError("task not found")
            if task["project_id"] != dep["project_id"]:
                raise ValidationError("task dependencies must be in the same project")
            self._require_project_role(conn, task["project_id"], actor_id, "contributor")
            # cycle detection
            # build adjacency
            rows = conn.execute(
                "SELECT task_id, depends_on_task_id FROM task_dependencies",
            ).fetchall()
            adj = {}
            for r in rows:
                adj.setdefault(r["task_id"], []).append(r["depends_on_task_id"])
            # check if adding edge task->dep creates cycle: dep -> ... -> task?
            visited = set()
            stack = [depends_on_task_id]
            while stack:
                cur = stack.pop()
                if cur == task_id:
                    raise ValidationError("task dependency would create a cycle")
                if cur in visited:
                    continue
                visited.add(cur)
                for nxt in adj.get(cur, []):
                    stack.append(nxt)
            existing = conn.execute(
                "SELECT 1 FROM task_dependencies WHERE task_id = ? AND depends_on_task_id = ?",
                (task_id, depends_on_task_id),
            ).fetchone()
            if existing is not None:
                raise ConflictError("task dependency already exists")
            now = self.now_iso()
            conn.execute(
                "INSERT INTO task_dependencies(task_id, depends_on_task_id, created_at) "
                "VALUES (?, ?, ?)", (task_id, depends_on_task_id, now),
            )
            self._activity(conn, actor_id, "task.dependency_added",
                           project_id=task["project_id"], target_type="task",
                           target_id=task_id, summary="added task dependency",
                           metadata={"depends_on_task_id": depends_on_task_id})
            return {"task_id": task_id, "depends_on_task_id": depends_on_task_id,
                    "created_at": now}

    def remove_task_dependency(self, actor_id: Optional[str], task_id: str,
                              depends_on_task_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            task = self._task_row(conn, task_id)
            if task is None:
                raise NotFoundError("task not found")
            self._require_project_role(conn, task["project_id"], actor_id, "contributor")
            conn.execute(
                "DELETE FROM task_dependencies WHERE task_id = ? AND depends_on_task_id = ?",
                (task_id, depends_on_task_id),
            )
            self._activity(conn, actor_id, "task.dependency_removed",
                           project_id=task["project_id"], target_type="task",
                           target_id=task_id, summary="removed task dependency",
                           metadata={"depends_on_task_id": depends_on_task_id})
            return {"removed": True, "task_id": task_id,
                    "depends_on_task_id": depends_on_task_id}

    def list_task_dependencies(self, actor_id: Optional[str],
                               task_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            task = self._task_row(conn, task_id)
            if task is None:
                raise NotFoundError("task not found")
            self._require_project_role(conn, task["project_id"], actor_id, "viewer")
            rows = conn.execute(
                "SELECT depends_on_task_id FROM task_dependencies WHERE task_id = ?",
                (task_id,),
            ).fetchall()
            dep_ids = [r["depends_on_task_id"] for r in rows]
            deps = []
            for did in dep_ids:
                drow = self._task_row(conn, did)
                if drow is not None:
                    deps.append({"id": drow["id"], "title": drow["title"],
                                 "status": drow["status"]})
            # blocked if any dependency not done
            blocked = any(d["status"] != "done" for d in deps)
            return {"task_id": task_id, "dependencies": deps, "blocked": blocked}

    # ------------------------------------------------------------------
    # Organization knowledge library
    # ------------------------------------------------------------------
    def list_organization_knowledge(self, actor_id: Optional[str],
                                    org_reference: str,
                                    q: Optional[str] = None,
                                    asset_type: Optional[str] = None,
                                    validation_status: Optional[str] = None,
                                    limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        if asset_type is not None and asset_type not in (None,):
            from .knowledge import KNOWLEDGE_ASSET_TYPES
            if asset_type not in KNOWLEDGE_ASSET_TYPES:
                raise ValidationError("invalid asset type filter")
        if validation_status is not None:
            from .knowledge import VALIDATION_STATUSES
            if validation_status not in VALIDATION_STATUSES:
                raise ValidationError("invalid validation status filter")
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "viewer")
            project_rows = conn.execute(
                "SELECT id FROM projects WHERE org_id = ?", (org["id"],),
            ).fetchall()
            candidate_assets = []
            for prow in project_rows:
                pid = prow["id"]
                project = self._project_row(conn, pid)
                if project is None or not self._can_view_project(conn, project, actor_id):
                    continue
                # reuse list_knowledge filtering by building query
                clauses = ["source_project_id = ?"]
                params: List[Any] = [pid]
                if asset_type:
                    clauses.append("asset_type = ?")
                    params.append(asset_type)
                if validation_status:
                    clauses.append("validation_status = ?")
                    params.append(validation_status)
                if q:
                    like = "%" + q.strip() + "%"
                    clauses.append("(LOWER(title) LIKE LOWER(?) OR LOWER(description) LIKE LOWER(?) "
                                   "OR LOWER(COALESCE(content_text, '')) LIKE LOWER(?))")
                    params.extend([like, like, like])
                rows = conn.execute(
                    "SELECT * FROM knowledge_assets WHERE " + " AND ".join(clauses),
                    params,
                ).fetchall()
                for r in rows:
                    if self._can_view_knowledge(conn, r, actor_id):
                        candidate_assets.append(r)
            # sort by created_at desc
            candidate_assets.sort(key=lambda r: r["created_at"], reverse=True)
            total = len(candidate_assets)
            items = []
            for r in candidate_assets[offset:offset + limit]:
                items.append(self._knowledge_dict(conn, r))
            return {"organization_id": org["id"], "assets": items,
                    "total": total, "limit": limit, "offset": offset}

    # ------------------------------------------------------------------
    # Organization research workspace / dashboard
    # ------------------------------------------------------------------
    def get_org_research_workspace(self, actor_id: Optional[str],
                                   org_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "viewer")
            org_detail = self._org_detail(conn, org, actor_id)
            programmes = [self._programme_dict(conn, r) for r in conn.execute(
                "SELECT * FROM research_programmes WHERE org_id = ? ORDER BY created_at ASC",
                (org["id"],),
            ).fetchall()]
            # accessible projects in org
            projects = []
            for p in conn.execute(
                    "SELECT * FROM projects WHERE org_id = ? ORDER BY updated_at DESC",
                    (org["id"],),
            ).fetchall():
                if not self._can_view_project(conn, p, actor_id):
                    continue
                item = self._project_summary(conn, p, include_counts=True)
                item["role"] = self._project_role(conn, p, actor_id)
                item["programme_id"] = p["programme_id"] if "programme_id" in p.keys() else None
                projects.append(item)
            # relationships among these projects
            project_ids = [p["id"] for p in projects]
            relationships = []
            if project_ids:
                placeholders = ",".join("?" for _ in project_ids)
                rels = conn.execute(
                    "SELECT * FROM project_relationships WHERE source_project_id IN (%s) "
                    "OR target_project_id IN (%s)" % (placeholders, placeholders),
                    project_ids + project_ids,
                ).fetchall()
                seen = set()
                for r in rels:
                    if r["id"] in seen:
                        continue
                    seen.add(r["id"])
                    relationships.append({
                        "id": r["id"],
                        "source_project_id": r["source_project_id"],
                        "target_project_id": r["target_project_id"],
                        "relation_type": r["relation_type"],
                        "created_at": r["created_at"],
                    })
            # recent activity
            recent_activity = conn.execute(
                "SELECT * FROM activity_events WHERE org_id = ? ORDER BY created_at DESC LIMIT 20",
                (org["id"],),
            ).fetchall()
            activity = [{
                "id": e["id"],
                "actor": self._user_brief(conn, e["actor_id"]),
                "action": e["action"],
                "target_type": e["target_type"],
                "target_id": e["target_id"],
                "summary": e["summary"],
                "created_at": e["created_at"],
            } for e in recent_activity]
            # milestones
            ms_rows = conn.execute(
                "SELECT * FROM milestones WHERE org_id = ?", (org["id"],),
            ).fetchall()
            milestones = [self._milestone_dict(conn, r) for r in ms_rows
                          if (r["project_id"] is None or self._can_view_project(
                              conn, self._project_row(conn, r["project_id"]), actor_id))]
            return {
                "organization": org_detail,
                "programmes": programmes,
                "projects": projects,
                "project_relationships": relationships,
                "milestones": milestones,
                "recent_activity": activity,
                "counts": {
                    "programmes": len(programmes),
                    "projects": len(projects),
                    "milestones": len(milestones),
                    "relationships": len(relationships),
                },
            }

    def get_org_dashboard(self, actor_id: Optional[str],
                          org_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "viewer")
            project_rows = [p for p in conn.execute(
                "SELECT * FROM projects WHERE org_id = ?", (org["id"],),
            ).fetchall() if self._can_view_project(conn, p, actor_id)]
            project_ids = [p["id"] for p in project_rows]
            # investigations
            inv_count = 0
            if project_ids:
                placeholders = ",".join("?" for _ in project_ids)
                inv_count = conn.execute(
                    "SELECT COUNT(*) AS n FROM investigations WHERE project_id IN (%s)" % placeholders,
                    project_ids,
                ).fetchone()["n"]
            # milestones
            ms_rows = conn.execute(
                "SELECT * FROM milestones WHERE org_id = ?", (org["id"],),
            ).fetchall()
            ms_total = len(ms_rows)
            ms_completed = sum(1 for m in ms_rows if m["status"] == "completed")
            ms_blocked = [self._milestone_dict(conn, m) for m in ms_rows
                          if m["status"] == "blocked"]
            # tasks
            task_total = 0
            task_done = 0
            task_blocked = []
            if project_ids:
                placeholders = ",".join("?" for _ in project_ids)
                task_rows = conn.execute(
                    "SELECT * FROM tasks WHERE project_id IN (%s) AND deleted_at IS NULL" % placeholders,
                    project_ids,
                ).fetchall()
                task_total = len(task_rows)
                task_done = sum(1 for t in task_rows if t["status"] == "done")
                for t in task_rows:
                    deps = conn.execute(
                        "SELECT depends_on_task_id FROM task_dependencies WHERE task_id = ?",
                        (t["id"],),
                    ).fetchall()
                    dep_ids = [d["depends_on_task_id"] for d in deps]
                    blocked = False
                    for did in dep_ids:
                        drow = conn.execute(
                            "SELECT status FROM tasks WHERE id = ?", (did,),
                        ).fetchone()
                        if drow is None or drow["status"] != "done":
                            blocked = True
                    if blocked and t["status"] not in ("done", "cancelled"):
                        task_blocked.append({"id": t["id"], "title": t["title"],
                                             "project_id": t["project_id"]})
            # reviews pending
            pending_reviews = 0
            if project_ids:
                placeholders = ",".join("?" for _ in project_ids)
                pending_reviews = conn.execute(
                    "SELECT COUNT(*) AS n FROM reviews WHERE project_id IN (%s) AND status = 'requested'" % placeholders,
                    project_ids,
                ).fetchone()["n"]
            # contributions
            contrib_total = 0
            contrib_open = 0
            if project_ids:
                placeholders = ",".join("?" for _ in project_ids)
                crow = conn.execute(
                    "SELECT status, COUNT(*) AS n FROM contributions WHERE project_id IN (%s) GROUP BY status" % placeholders,
                    project_ids,
                ).fetchall()
                for c in crow:
                    contrib_total += c["n"]
                    if c["status"] in ("open", "changes_requested"):
                        contrib_open += c["n"]
            # knowledge
            knowledge_total = 0
            if project_ids:
                placeholders = ",".join("?" for _ in project_ids)
                knowledge_total = conn.execute(
                    "SELECT COUNT(*) AS n FROM knowledge_assets WHERE source_project_id IN (%s)" % placeholders,
                    project_ids,
                ).fetchone()["n"]
            # programmes
            prog_count = conn.execute(
                "SELECT COUNT(*) AS n FROM research_programmes WHERE org_id = ?", (org["id"],),
            ).fetchone()["n"]
            # recent findings (knowledge)
            recent_knowledge = []
            if project_ids:
                placeholders = ",".join("?" for _ in project_ids)
                krows = conn.execute(
                    "SELECT * FROM knowledge_assets WHERE source_project_id IN (%s) "
                    "ORDER BY created_at DESC LIMIT 10" % placeholders,
                    project_ids,
                ).fetchall()
                for kr in krows:
                    if self._can_view_knowledge(conn, kr, actor_id):
                        recent_knowledge.append(self._knowledge_dict(conn, kr))
            # recent activity
            act_rows = conn.execute(
                "SELECT * FROM activity_events WHERE org_id = ? ORDER BY created_at DESC LIMIT 15",
                (org["id"],),
            ).fetchall()
            recent_activity = [{
                "id": e["id"],
                "actor": self._user_brief(conn, e["actor_id"]),
                "action": e["action"],
                "summary": e["summary"],
                "created_at": e["created_at"],
            } for e in act_rows]
            blocked_workflows = ms_blocked + task_blocked
            return {
                "organization_id": org["id"],
                "metrics_basis": "measured_from_database",
                "ai_authority": "advisory",
                "counts": {
                    "research_programmes": prog_count,
                    "projects": len(project_rows),
                    "active_projects": sum(1 for p in project_rows if p["status"] == "active"),
                    "investigations": inv_count,
                    "milestones": ms_total,
                    "completed_milestones": ms_completed,
                    "tasks": task_total,
                    "completed_tasks": task_done,
                    "pending_reviews": pending_reviews,
                    "contributions": contrib_total,
                    "open_contributions": contrib_open,
                    "knowledge_assets": knowledge_total,
                },
                "progress": {
                    "milestone_completion_ratio": (ms_completed / ms_total) if ms_total else None,
                    "task_completion_ratio": (task_done / task_total) if task_total else None,
                    "measured": True,
                },
                "blocked_workflows": blocked_workflows,
                "recent_findings": recent_knowledge,
                "recent_activity": recent_activity,
                "ai_advisory": [],
            }
