"""Project workspaces, membership, visibility and public discovery."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from .security import clean_text, slugify, validate_email, validate_slug

VISIBILITIES = ("public", "private", "organization", "team")

# Activity actions that are safe to show on a public project profile.
PUBLIC_ACTIVITY_ACTIONS = {
    "project.created",
    "project.updated",
    "project.archived",
    "project.restored",
    "project.forked",
    "project.fork_created_from",
    "project.relationship_created",
    "artifact.created",
    "artifact.version_created",
    "artifact.version_restored",
    "contribution.submitted",
    "contribution.decided",
    "knowledge.published",
    "knowledge.updated",
}


class ProjectMixin:

    def _project_summary(self, conn: Any, project: Any,
                         include_counts: bool = False) -> Dict[str, Any]:
        org = self._org_row(conn, project["org_id"]) if project["org_id"] else None
        team = self._team_row(conn, project["team_id"]) if project["team_id"] else None
        data: Dict[str, Any] = {
            "id": project["id"],
            "slug": project["slug"],
            "name": project["name"],
            "description": project["description"],
            "owner": self._user_brief(conn, project["owner_id"]),
            "org": ({"id": org["id"], "slug": org["slug"], "name": org["name"]}
                    if org else None),
            "team": ({"id": team["id"], "slug": team["slug"], "name": team["name"]}
                     if team else None),
            "visibility": project["visibility"],
            "status": project["status"],
            "category": project["category"],
            "tags": self._json_load(project["tags_json"], []),
            "created_at": project["created_at"],
            "updated_at": project["updated_at"],
            "archived_at": project["archived_at"],
            "forked_from_project_id": project["forked_from_project_id"] if "forked_from_project_id" in project.keys() else None,
            "forked_by": project["forked_by"] if "forked_by" in project.keys() else None,
            "forked_at": project["forked_at"] if "forked_at" in project.keys() else None,
            "programme_id": project["programme_id"] if "programme_id" in project.keys() else None,
        }
        if include_counts:
            data["artifact_count"] = conn.execute(
                "SELECT COUNT(*) AS n FROM artifacts WHERE project_id = ? "
                "AND deleted_at IS NULL", (project["id"],),
            ).fetchone()["n"]
            data["member_count"] = conn.execute(
                "SELECT COUNT(*) AS n FROM project_members WHERE project_id = ?",
                (project["id"],),
            ).fetchone()["n"]
            data["discussion_count"] = conn.execute(
                "SELECT COUNT(*) AS n FROM discussions WHERE project_id = ? "
                "AND deleted_at IS NULL", (project["id"],),
            ).fetchone()["n"]
            data["task_count"] = conn.execute(
                "SELECT COUNT(*) AS n FROM tasks WHERE project_id = ? AND deleted_at IS NULL",
                (project["id"],),
            ).fetchone()["n"]
            data["investigation_count"] = conn.execute(
                "SELECT COUNT(*) AS n FROM investigations WHERE project_id = ?",
                (project["id"],),
            ).fetchone()["n"]
        return data

    def _project_detail(self, conn: Any, project: Any,
                        actor_id: Optional[str]) -> Dict[str, Any]:
        data = self._project_summary(conn, project, include_counts=True)
        data["permissions"] = self.project_access(conn, project, actor_id)
        return data

    def _resolve_org_for_project(self, conn: Any, org_ref: Optional[str],
                                 actor_id: str, minimum: str) -> Optional[Dict[str, Any]]:
        if org_ref is None:
            return None
        return self._require_org_role(conn, org_ref, actor_id, minimum)

    def create_project(self, actor_id: Optional[str], name: str,
                       description: str = "", visibility: str = "private",
                       org_id: Optional[str] = None,
                       team_id: Optional[str] = None,
                       category: Optional[str] = None,
                       tags: Any = None,
                       slug: Optional[str] = None,
                       programme_id: Optional[str] = None) -> Dict[str, Any]:
        name = clean_text(name, "name", max_length=120)
        description = clean_text(description, "description", max_length=4000,
                                 allow_empty=True)
        category = clean_text(category or "", "category", max_length=60,
                              allow_empty=True) or None
        tags_list = self._tags(tags)
        if visibility not in VISIBILITIES:
            raise ValidationError("visibility must be public, private, organization or team")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            org = self._resolve_org_for_project(conn, org_id, actor["id"], "contributor")
            resolved_org_id = org["id"] if org else None
            resolved_team_id = None
            if team_id is not None:
                team, team_role = self._require_team_role(conn, team_id, actor["id"],
                                                          "contributor")
                resolved_team_id = team["id"]
                if resolved_org_id is None:
                    resolved_org_id = team["org_id"]
                elif team["org_id"] != resolved_org_id:
                    raise ValidationError("team does not belong to the selected organization")
            if visibility == "organization" and not resolved_org_id:
                raise ValidationError("organization visibility requires an organization")
            if visibility == "team" and not resolved_team_id:
                raise ValidationError("team visibility requires a team")
            resolved_programme_id = None
            if programme_id is not None:
                if resolved_org_id is None:
                    raise ValidationError("programme requires an organization")
                prog = conn.execute(
                    "SELECT * FROM research_programmes WHERE id = ? AND org_id = ?",
                    (programme_id, resolved_org_id),
                ).fetchone()
                if prog is None:
                    raise NotFoundError("research programme not found")
                resolved_programme_id = prog["id"]
            if slug is not None:
                slug = validate_slug(slug)
                if conn.execute(
                        "SELECT 1 FROM projects WHERE slug = ? COLLATE NOCASE", (slug,)
                ).fetchone() is not None:
                    raise ConflictError("project slug is already in use")
            else:
                slug = self._unique_slug(conn, "projects", slugify(name, "project"))
            project_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO projects(id, slug, name, description, owner_id, org_id, "
                "team_id, visibility, status, category, tags_json, created_at, "
                "updated_at, archived_at, programme_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, NULL, ?)",
                (project_id, slug, name, description, actor["id"], resolved_org_id,
                 resolved_team_id, visibility, category, json.dumps(tags_list),
                 now, now, resolved_programme_id),
            )
            conn.execute(
                "INSERT INTO project_members(project_id, user_id, role, added_by, joined_at) "
                "VALUES (?, ?, 'owner', ?, ?)",
                (project_id, actor["id"], actor["id"], now),
            )
            self._activity(conn, actor["id"], "project.created",
                           project_id=project_id, org_id=resolved_org_id,
                           target_type="project", target_id=project_id,
                           summary="created project " + name)
            return self._project_detail(conn, self._project_row(conn, project_id),
                                        actor["id"])

    def update_project(self, actor_id: Optional[str], project_reference: str,
                       name: Optional[str] = None,
                       description: Optional[str] = None,
                       visibility: Optional[str] = None,
                       category: Optional[str] = None,
                       tags: Any = None,
                       team_id: Optional[str] = None,
                       clear_team: bool = False,
                       programme_id: Optional[str] = None,
                       clear_programme: bool = False) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "admin")
            updates: List[str] = []
            params: List[Any] = []
            changed: List[str] = []
            if name is not None:
                updates.append("name = ?")
                params.append(clean_text(name, "name", max_length=120))
                changed.append("name")
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(description, "description", max_length=4000,
                                         allow_empty=True))
                changed.append("description")
            if category is not None:
                updates.append("category = ?")
                params.append(clean_text(category, "category", max_length=60,
                                         allow_empty=True) or None)
                changed.append("category")
            if tags is not None:
                updates.append("tags_json = ?")
                params.append(json.dumps(self._tags(tags)))
                changed.append("tags")
            new_team_id = project["team_id"]
            new_programme_id = project["programme_id"] if "programme_id" in project.keys() else None
            if clear_team:
                new_team_id = None
                changed.append("team_id")
            elif team_id is not None:
                if project["org_id"] is None:
                    raise ValidationError("team association requires an organization")
                team, _role = self._require_team_role(conn, team_id, actor_id, "contributor")
                if team["org_id"] != project["org_id"]:
                    raise ValidationError("team must belong to the project organization")
                new_team_id = team["id"]
                changed.append("team_id")
            if clear_programme:
                new_programme_id = None
                changed.append("programme_id")
            elif programme_id is not None:
                if project["org_id"] is None:
                    raise ValidationError("programme requires an organization")
                prog = conn.execute(
                    "SELECT * FROM research_programmes WHERE id = ? AND org_id = ?",
                    (programme_id, project["org_id"]),
                ).fetchone()
                if prog is None:
                    raise NotFoundError("research programme not found")
                new_programme_id = prog["id"]
                changed.append("programme_id")
            new_visibility = visibility if visibility is not None else project["visibility"]
            if new_visibility not in VISIBILITIES:
                raise ValidationError("visibility must be public, private, organization or team")
            if new_visibility == "organization" and not project["org_id"]:
                raise ValidationError("organization visibility requires an organization")
            if new_visibility == "team" and not new_team_id:
                raise ValidationError("team visibility requires a team")
            if visibility is not None and new_visibility != project["visibility"]:
                updates.append("visibility = ?")
                params.append(new_visibility)
                changed.append("visibility")
            if new_team_id != project["team_id"]:
                updates.append("team_id = ?")
                params.append(new_team_id)
            if new_programme_id != (project["programme_id"] if "programme_id" in project.keys() else None):
                updates.append("programme_id = ?")
                params.append(new_programme_id)
                if "programme_id" not in changed:
                    changed.append("programme_id")
            if not changed:
                raise ValidationError("no project fields supplied")
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(project["id"])
            conn.execute("UPDATE projects SET " + ", ".join(updates) + " WHERE id = ?",
                         params)
            self._activity(conn, actor_id, "project.updated",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="project", target_id=project["id"],
                           summary="updated project fields: " + ", ".join(changed),
                           metadata={"changed": changed,
                                     "old_visibility": project["visibility"],
                                     "new_visibility": new_visibility})
            return self._project_detail(conn, self._project_row(conn, project["id"]),
                                        actor_id)

    def archive_project(self, actor_id: Optional[str],
                        project_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "admin")
            if project["status"] != "archived":
                now = self.now_iso()
                conn.execute(
                    "UPDATE projects SET status = 'archived', archived_at = ?, "
                    "updated_at = ? WHERE id = ?",
                    (now, now, project["id"]),
                )
                self._activity(conn, actor_id, "project.archived",
                               project_id=project["id"], org_id=project["org_id"],
                               target_type="project", target_id=project["id"],
                               summary="archived project")
            return self._project_detail(conn, self._project_row(conn, project["id"]),
                                        actor_id)

    def restore_project(self, actor_id: Optional[str],
                        project_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "admin")
            if project["status"] != "active":
                conn.execute(
                    "UPDATE projects SET status = 'active', archived_at = NULL, "
                    "updated_at = ? WHERE id = ?",
                    (self.now_iso(), project["id"]),
                )
                self._activity(conn, actor_id, "project.restored",
                               project_id=project["id"], org_id=project["org_id"],
                               target_type="project", target_id=project["id"],
                               summary="restored project from archive")
            return self._project_detail(conn, self._project_row(conn, project["id"]),
                                        actor_id)

    def fork_project(self, actor_id: Optional[str], source_reference: str,
                     name: Optional[str] = None, slug: Optional[str] = None,
                     description: Optional[str] = None,
                     visibility: str = "private",
                     copy_artifacts: bool = True) -> Dict[str, Any]:
        if visibility not in VISIBILITIES:
            raise ValidationError("visibility must be public, private, organization or team")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            source = self._project_row(conn, source_reference)
            if source is None:
                raise NotFoundError("source project not found")
            if source["status"] != "active" or source["visibility"] != "public":
                raise ForbiddenError("only active public projects can be forked")
            if name is None:
                name = "Fork of " + source["name"]
            name = clean_text(name, "name", max_length=120)
            if slug is not None:
                slug = validate_slug(slug)
                if conn.execute("SELECT 1 FROM projects WHERE slug = ? COLLATE NOCASE", (slug,)).fetchone() is not None:
                    raise ConflictError("project slug is already in use")
            else:
                slug = self._unique_slug(conn, "projects", slugify(name, "project"))
            if description is None:
                description = source["description"]
            description = clean_text(description, "description", max_length=4000, allow_empty=True)
            new_project_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO projects(id, slug, name, description, owner_id, org_id, "
                "team_id, visibility, status, category, tags_json, created_at, "
                "updated_at, archived_at, forked_from_project_id, forked_by, forked_at) "
                "VALUES (?, ?, ?, ?, ?, NULL, NULL, ?, 'active', ?, ?, ?, ?, NULL, ?, ?, ?)",
                (new_project_id, slug, name, description, actor["id"], visibility,
                 source["category"], source["tags_json"], now, now,
                 source["id"], actor["id"], now),
            )
            conn.execute(
                "INSERT INTO project_members(project_id, user_id, role, added_by, joined_at) "
                "VALUES (?, ?, 'owner', ?, ?)",
                (new_project_id, actor["id"], actor["id"], now),
            )
            # Copy public artifacts (current version text + metadata) without private data.
            if copy_artifacts:
                artifacts = conn.execute(
                    "SELECT * FROM artifacts WHERE project_id = ? AND deleted_at IS NULL",
                    (source["id"],),
                ).fetchall()
                for art in artifacts:
                    current = conn.execute(
                        "SELECT * FROM artifact_versions WHERE artifact_id = ? AND version = ?",
                        (art["id"], art["current_version"]),
                    ).fetchone()
                    if current is None:
                        continue
                    new_artifact_id = self.new_id()
                    meta = self._json_load(art["metadata_json"], {})
                    meta["forked_from_project_id"] = source["id"]
                    meta["forked_from_artifact_id"] = art["id"]
                    meta["forked_from_version"] = art["current_version"]
                    meta_json = self._metadata_json(meta)
                    conn.execute(
                        "INSERT INTO artifacts(id, project_id, author_id, artifact_type, "
                        "title, description, metadata_json, current_version, created_at, "
                        "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                        (new_artifact_id, new_project_id, actor["id"], art["artifact_type"],
                         art["title"], art["description"], meta_json, now, now),
                    )
                    conn.execute(
                        "INSERT INTO artifact_versions(id, artifact_id, version, author_id, "
                        "created_at, title, description, content_text, metadata_json, "
                        "file_id, filename, checksum, size_bytes, change_message) "
                        "VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, 0, ?)",
                        (self.new_id(), new_artifact_id, actor["id"], now,
                         current["title"], current["description"], current["content_text"],
                         meta_json, "forked from project %s artifact %s v%d"
                         % (source["slug"], art["id"], art["current_version"])),
                    )
                    # Copy file bytes if present, as a new independent file.
                    if current["file_id"]:
                        frow = conn.execute("SELECT * FROM files WHERE id = ?",
                                            (current["file_id"],)).fetchone()
                        if frow is not None:
                            try:
                                data = self.storage.get(frow["storage_key"])
                            except KeyError:
                                data = None
                            if data is not None:
                                new_file = self._store_file(conn, new_project_id, actor["id"],
                                                            frow["filename"], data,
                                                            frow["content_type"])
                                conn.execute(
                                    "UPDATE artifact_versions SET file_id = ?, filename = ?, "
                                    "checksum = ?, size_bytes = ? WHERE artifact_id = ? "
                                    "AND version = 1",
                                    (new_file["id"], new_file["filename"],
                                     new_file["sha256"], new_file["size_bytes"],
                                     new_artifact_id),
                                )
            # Record original contributors attribution in activity.
            contrib_rows = conn.execute(
                "SELECT DISTINCT author_id FROM artifact_versions WHERE artifact_id IN "
                "(SELECT id FROM artifacts WHERE project_id = ?)", (source["id"],),
            ).fetchall()
            contributor_ids = [r["author_id"] for r in contrib_rows]
            self._activity(conn, actor["id"], "project.forked",
                           project_id=new_project_id, org_id=None,
                           target_type="project", target_id=new_project_id,
                           summary="forked project %s" % source["name"],
                           metadata={"source_project_id": source["id"],
                                     "source_project_slug": source["slug"],
                                     "forked_by": actor["id"],
                                     "original_contributors": contributor_ids})
            # Also activity on source.
            self._activity(conn, actor["id"], "project.fork_created_from",
                           project_id=source["id"], org_id=source["org_id"],
                           target_type="project", target_id=source["id"],
                           summary="project was forked by %s" % actor["username"],
                           metadata={"derived_project_id": new_project_id,
                                     "derived_project_slug": slug})
            new_project = self._project_row(conn, new_project_id)
            return self._project_detail(conn, new_project, actor["id"])

    def get_project_lineage(self, actor_id: Optional[str],
                            project_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            source = None
            if project["forked_from_project_id"]:
                src = self._project_row(conn, project["forked_from_project_id"])
                if src is not None:
                    source = self._project_summary(conn, src)
            # derived projects
            derived_rows = conn.execute(
                "SELECT * FROM projects WHERE forked_from_project_id = ? "
                "ORDER BY created_at ASC", (project["id"],),
            ).fetchall()
            derived = [self._project_summary(conn, p) for p in derived_rows]
            # original contributors: source project if forked, else this project
            original_contributors = []
            source_id_for_contribs = project["forked_from_project_id"] or project["id"]
            contrib_rows = conn.execute(
                "SELECT DISTINCT av.author_id FROM artifact_versions av "
                "JOIN artifacts a ON a.id = av.artifact_id "
                "WHERE a.project_id = ?", (source_id_for_contribs,),
            ).fetchall()
            for r in contrib_rows:
                original_contributors.append(self._user_brief(conn, r["author_id"]))
            return {
                "project": self._project_summary(conn, project),
                "source": source,
                "derived": derived,
                "forked_from_project_id": project["forked_from_project_id"],
                "forked_by": self._user_brief(conn, project["forked_by"]) if project["forked_by"] else None,
                "forked_at": project["forked_at"],
                "original_contributors": original_contributors,
            }

    def get_project(self, actor_id: Optional[str],
                    project_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            return self._project_detail(conn, project, actor_id)

    def list_projects(self, actor_id: Optional[str], scope: str = "accessible",
                      include_archived: bool = False, limit: int = 50,
                      offset: int = 0) -> Dict[str, Any]:
        if scope not in ("accessible", "mine"):
            raise ValidationError("scope must be accessible or mine")
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            rows = conn.execute(
                "SELECT * FROM projects ORDER BY updated_at DESC"
            ).fetchall()
            items = []
            for project in rows:
                explicit = self._project_member_role(conn, project["id"], actor["id"])
                if scope == "mine":
                    if project["owner_id"] != actor["id"] and explicit is None:
                        continue
                else:
                    if self._project_role(conn, project, actor["id"]) is None:
                        continue
                    if project["status"] == "archived" and not include_archived:
                        continue
                item = self._project_summary(conn, project)
                item["role"] = self._project_role(conn, project, actor["id"])
                items.append(item)
            total = len(items)
            return {"projects": items[offset:offset + limit], "total": total,
                    "limit": limit, "offset": offset}

    def discover_projects(self, q: Optional[str] = None,
                          category: Optional[str] = None,
                          tag: Optional[str] = None,
                          sort: str = "recent",
                          limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        if sort not in ("recent", "relevance", "activity"):
            raise ValidationError("sort must be recent, relevance or activity")
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        clauses = ["visibility = 'public'", "status = 'active'"]
        params: List[Any] = []
        if category:
            clauses.append("LOWER(COALESCE(category, '')) = LOWER(?)")
            params.append(category.strip())
        if tag:
            clean_tag = tag.strip().lower()
            if not clean_tag:
                raise ValidationError("tag filter is empty")
            clauses.append("LOWER(tags_json) LIKE ?")
            params.append('%"' + clean_tag + '"%')
        if q:
            like = "%" + q.strip() + "%"
            clauses.append(
                "(LOWER(name) LIKE LOWER(?) OR LOWER(description) LIKE LOWER(?) "
                "OR LOWER(COALESCE(category, '')) LIKE LOWER(?) OR LOWER(tags_json) LIKE LOWER(?))"
            )
            params.extend([like, like, like, like])
        where = " AND ".join(clauses)
        with self.db.transaction() as conn:
            total = conn.execute(
                "SELECT COUNT(*) AS n FROM projects WHERE " + where, params
            ).fetchone()["n"]
            if sort == "relevance" and q:
                # Simple relevance: title match first, then updated_at.
                order = ("ORDER BY (CASE WHEN LOWER(name) LIKE LOWER(?) THEN 0 ELSE 1 END), "
                         "updated_at DESC")
                rows = conn.execute(
                    "SELECT * FROM projects WHERE " + where + " " + order + " LIMIT ? OFFSET ?",
                    params + ["%" + q.strip() + "%", limit, offset],
                ).fetchall()
            elif sort == "activity":
                rows = conn.execute(
                    "SELECT p.* FROM projects p WHERE " + where.replace("projects.", "p.") +
                    " ORDER BY (SELECT COUNT(*) FROM activity_events a WHERE a.project_id = p.id) DESC, "
                    "p.updated_at DESC LIMIT ? OFFSET ?",
                    params + [limit, offset],
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM projects WHERE " + where +
                    " ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                    params + [limit, offset],
                ).fetchall()
            items = []
            for project in rows:
                item = self._project_summary(conn, project)
                item["artifact_count"] = conn.execute(
                    "SELECT COUNT(*) AS n FROM artifacts WHERE project_id = ? "
                    "AND deleted_at IS NULL", (project["id"],),
                ).fetchone()["n"]
                item["contributor_count"] = conn.execute(
                    "SELECT COUNT(*) AS n FROM project_members WHERE project_id = ?",
                    (project["id"],),
                ).fetchone()["n"]
                item["contribution_count"] = conn.execute(
                    "SELECT COUNT(*) AS n FROM contributions WHERE project_id = ?",
                    (project["id"],),
                ).fetchone()["n"]
                item["fork_count"] = conn.execute(
                    "SELECT COUNT(*) AS n FROM projects WHERE forked_from_project_id = ?",
                    (project["id"],),
                ).fetchone()["n"]
                item["knowledge_count"] = conn.execute(
                    "SELECT COUNT(*) AS n FROM knowledge_assets WHERE source_project_id = ? "
                    "AND visibility = 'public'", (project["id"],),
                ).fetchone()["n"]
                items.append(item)
            return {"projects": items, "total": total, "limit": limit,
                    "offset": offset}

    # ------------------------------------------------------------------
    # Project membership
    # ------------------------------------------------------------------
    def invite_project_member(self, actor_id: Optional[str], project_reference: str,
                              email: str, role: str = "contributor") -> Dict[str, Any]:
        if role not in ("admin", "contributor", "viewer"):
            raise ValidationError("role must be admin, contributor or viewer")
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "admin")
            if role == "admin":
                org_role = self._org_role(conn, project["org_id"], actor_id)
                if project["owner_id"] != actor_id and org_role not in ("owner",):
                    raise ForbiddenError("only the project owner or organization owner can invite project administrators")
            existing = conn.execute(
                "SELECT pm.user_id FROM project_members pm JOIN users u ON u.id = pm.user_id "
                "WHERE pm.project_id = ? AND u.email = ? COLLATE NOCASE",
                (project["id"], email.strip().lower() if isinstance(email, str) else ""),
            ).fetchone()
            if existing is not None:
                raise ConflictError("this user is already a project member")
            result = self._create_invitation(conn, "project", project["id"],
                                             email, role, actor_id)
            self._activity(conn, actor_id, "project.invitation_created",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="invitation", target_id=result["id"],
                           summary="created project invitation for role " + role)
            return result

    def list_project_invitations(self, actor_id: Optional[str],
                                 project_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "admin")
            rows = conn.execute(
                "SELECT * FROM invitations WHERE scope_type = 'project' "
                "AND scope_id = ? ORDER BY created_at DESC",
                (project["id"],),
            ).fetchall()
            return {"invitations": [self._invitation_dict(conn, r) for r in rows]}

    def get_project_members(self, actor_id: Optional[str],
                            project_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            rows = conn.execute(
                "SELECT pm.*, u.username, u.display_name FROM project_members pm "
                "JOIN users u ON u.id = pm.user_id WHERE pm.project_id = ? "
                "ORDER BY pm.joined_at ASC",
                (project["id"],),
            ).fetchall()
            return {
                "project_id": project["id"],
                "members": [
                    {
                        "user": {"id": m["user_id"], "username": m["username"],
                                 "display_name": m["display_name"]},
                        "role": m["role"],
                        "joined_at": m["joined_at"],
                    }
                    for m in rows
                ],
            }

    def _can_manage_project_admins(self, conn: Any, project: Any,
                                   actor_id: str) -> bool:
        if project["owner_id"] == actor_id:
            return True
        return self._org_role(conn, project["org_id"], actor_id) == "owner"

    def change_project_member_role(self, actor_id: Optional[str],
                                   project_reference: str, user_id: str,
                                   role: str) -> Dict[str, Any]:
        if role not in ("admin", "contributor", "viewer"):
            raise ValidationError("role must be admin, contributor or viewer")
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "admin")
            target = conn.execute(
                "SELECT pm.*, u.username FROM project_members pm JOIN users u "
                "ON u.id = pm.user_id WHERE pm.project_id = ? AND pm.user_id = ?",
                (project["id"], user_id),
            ).fetchone()
            if target is None:
                raise NotFoundError("project member not found")
            if target["role"] == "owner" or user_id == project["owner_id"]:
                raise ForbiddenError("project ownership cannot be changed through role updates")
            if user_id == actor_id:
                raise ValidationError("you cannot change your own project role")
            if (target["role"] == "admin" or role == "admin") and not \
                    self._can_manage_project_admins(conn, project, actor_id):
                raise ForbiddenError("only the project or organization owner can manage project administrators")
            conn.execute(
                "UPDATE project_members SET role = ? WHERE project_id = ? AND user_id = ?",
                (role, project["id"], user_id),
            )
            self._activity(conn, actor_id, "project.member_role_changed",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="user", target_id=user_id,
                           summary="changed project role of " + target["username"] + " to " + role,
                           metadata={"old_role": target["role"], "new_role": role})
            self._notify(conn, user_id, actor_id, "project",
                         "Your project role was changed to " + role,
                         project_id=project["id"], link="/projects/" + project["slug"])
            return {"user_id": user_id, "role": role, "project_id": project["id"]}

    def remove_project_member(self, actor_id: Optional[str],
                              project_reference: str, user_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "admin")
            target = conn.execute(
                "SELECT pm.*, u.username FROM project_members pm JOIN users u "
                "ON u.id = pm.user_id WHERE pm.project_id = ? AND pm.user_id = ?",
                (project["id"], user_id),
            ).fetchone()
            if target is None:
                raise NotFoundError("project member not found")
            if target["role"] == "owner" or user_id == project["owner_id"]:
                raise ForbiddenError("the project owner cannot be removed; transfer ownership first")
            if target["role"] == "admin" and not \
                    self._can_manage_project_admins(conn, project, actor_id):
                raise ForbiddenError("only the project or organization owner can remove project administrators")
            if user_id == actor_id:
                raise ValidationError("you cannot remove yourself as project owner/admin")
            conn.execute(
                "DELETE FROM project_members WHERE project_id = ? AND user_id = ?",
                (project["id"], user_id),
            )
            self._activity(conn, actor_id, "project.member_removed",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="user", target_id=user_id,
                           summary="removed project member " + target["username"])
            self._notify(conn, user_id, actor_id, "project",
                         "You were removed from a project", project_id=project["id"])
            return {"removed": True, "user_id": user_id, "project_id": project["id"]}

    def transfer_project_ownership(self, actor_id: Optional[str],
                                   project_reference: str,
                                   new_owner_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "viewer")
            if project["owner_id"] != actor_id:
                raise ForbiddenError("only the current project owner can transfer ownership")
            target = conn.execute(
                "SELECT pm.*, u.username FROM project_members pm JOIN users u "
                "ON u.id = pm.user_id WHERE pm.project_id = ? AND pm.user_id = ?",
                (project["id"], new_owner_id),
            ).fetchone()
            if target is None:
                raise NotFoundError("new owner must be a project member")
            if new_owner_id == actor_id:
                raise ValidationError("you already own this project")
            now = self.now_iso()
            conn.execute(
                "UPDATE project_members SET role = 'owner' WHERE project_id = ? AND user_id = ?",
                (project["id"], new_owner_id),
            )
            conn.execute(
                "UPDATE project_members SET role = 'admin' WHERE project_id = ? AND user_id = ?",
                (project["id"], actor_id),
            )
            conn.execute(
                "UPDATE projects SET owner_id = ?, updated_at = ? WHERE id = ?",
                (new_owner_id, now, project["id"]),
            )
            self._activity(conn, actor_id, "project.ownership_transferred",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="user", target_id=new_owner_id,
                           summary="transferred project ownership to " + target["username"])
            self._notify(conn, new_owner_id, actor_id, "project",
                         "You became the owner of a project",
                         project_id=project["id"], link="/projects/" + project["slug"])
            return self._project_detail(conn, self._project_row(conn, project["id"]),
                                        actor_id)

    def get_project_activity(self, actor_id: Optional[str],
                             project_reference: str, limit: int = 50,
                             offset: int = 0) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            rows = conn.execute(
                "SELECT * FROM activity_events WHERE project_id = ? "
                "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (project["id"], limit, offset),
            ).fetchall()
            return {
                "project_id": project["id"],
                "events": [
                    {
                        "id": e["id"],
                        "actor": self._user_brief(conn, e["actor_id"]),
                        "action": e["action"],
                        "target_type": e["target_type"],
                        "target_id": e["target_id"],
                        "summary": e["summary"],
                        "metadata": self._json_load(e["metadata_json"], {}),
                        "created_at": e["created_at"],
                    }
                    for e in rows
                ],
            }

    def get_project_profile(self, actor_id: Optional[str],
                            project_reference: str,
                            activity_limit: int = 20,
                            activity_offset: int = 0) -> Dict[str, Any]:
        activity_limit = max(1, min(int(activity_limit), 100))
        activity_offset = max(0, int(activity_offset))
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            summary = self._project_summary(conn, project, include_counts=True)
            access = self.project_access(conn, project, actor_id)
            placeholders = ",".join("?" for _ in PUBLIC_ACTIVITY_ACTIONS)
            total = conn.execute(
                "SELECT COUNT(*) AS n FROM activity_events WHERE project_id = ? "
                "AND action IN (" + placeholders + ")",
                [project["id"]] + list(PUBLIC_ACTIVITY_ACTIONS),
            ).fetchone()["n"]
            rows = conn.execute(
                "SELECT * FROM activity_events WHERE project_id = ? "
                "AND action IN (" + placeholders + ") "
                "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                [project["id"]] + list(PUBLIC_ACTIVITY_ACTIONS)
                + [activity_limit, activity_offset],
            ).fetchall()
            events = [
                {
                    "id": e["id"],
                    "actor": self._user_brief(conn, e["actor_id"]),
                    "action": e["action"],
                    "target_type": e["target_type"],
                    "target_id": e["target_id"],
                    "summary": e["summary"],
                    "created_at": e["created_at"],
                }
                for e in rows
            ]
            inv_rows = conn.execute(
                "SELECT * FROM investigations WHERE project_id = ? "
                "AND shared_public = 1 ORDER BY created_at DESC LIMIT 20",
                (project["id"],),
            ).fetchall()
            investigations = [
                self._investigation_summary(conn, r) for r in inv_rows
            ]
            art_rows = conn.execute(
                "SELECT * FROM artifacts WHERE project_id = ? AND deleted_at IS NULL "
                "ORDER BY updated_at DESC LIMIT 20", (project["id"],),
            ).fetchall()
            artifacts = [
                {
                    "id": a["id"],
                    "title": a["title"],
                    "artifact_type": a["artifact_type"],
                    "current_version": a["current_version"],
                    "updated_at": a["updated_at"],
                }
                for a in art_rows
            ]
            k_rows = conn.execute(
                "SELECT * FROM knowledge_assets WHERE source_project_id = ? "
                "AND visibility = 'public' ORDER BY created_at DESC LIMIT 20",
                (project["id"],),
            ).fetchall()
            knowledge = [self._knowledge_dict(conn, r) for r in k_rows]
            related = self._related_public_projects(conn, project, actor_id, 10)
            return {
                "project": summary,
                "access": access,
                "activity": events,
                "activity_total": total,
                "activity_limit": activity_limit,
                "activity_offset": activity_offset,
                "public_investigations": investigations,
                "public_artifacts": artifacts,
                "public_knowledge": knowledge,
                "related_projects": related,
            }

    def get_project_public_activity(self, actor_id: Optional[str],
                                    project_reference: str,
                                    limit: int = 50,
                                    offset: int = 0) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            placeholders = ",".join("?" for _ in PUBLIC_ACTIVITY_ACTIONS)
            total = conn.execute(
                "SELECT COUNT(*) AS n FROM activity_events WHERE project_id = ? "
                "AND action IN (" + placeholders + ")",
                [project["id"]] + list(PUBLIC_ACTIVITY_ACTIONS),
            ).fetchone()["n"]
            rows = conn.execute(
                "SELECT * FROM activity_events WHERE project_id = ? "
                "AND action IN (" + placeholders + ") "
                "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                [project["id"]] + list(PUBLIC_ACTIVITY_ACTIONS) + [limit, offset],
            ).fetchall()
            return {
                "project_id": project["id"],
                "events": [
                    {
                        "id": e["id"],
                        "actor": self._user_brief(conn, e["actor_id"]),
                        "action": e["action"],
                        "target_type": e["target_type"],
                        "target_id": e["target_id"],
                        "summary": e["summary"],
                        "created_at": e["created_at"],
                    }
                    for e in rows
                ],
                "total": total,
                "limit": limit,
                "offset": offset,
            }

    def get_related_projects(self, actor_id: Optional[str],
                             project_reference: str,
                             limit: int = 20) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 50))
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            related = self._related_public_projects(conn, project, actor_id, limit)
            return {"project_id": project["id"], "related_projects": related}

    def _related_public_projects(self, conn: Any, project: Any,
                                 actor_id: Optional[str],
                                 limit: int = 10) -> List[Dict[str, Any]]:
        candidate_ids = set()
        # direct relationships
        for r in conn.execute(
                "SELECT source_project_id, target_project_id FROM project_relationships "
                "WHERE source_project_id = ? OR target_project_id = ?",
                (project["id"], project["id"]),
        ).fetchall():
            if r["source_project_id"] != project["id"]:
                candidate_ids.add(r["source_project_id"])
            if r["target_project_id"] != project["id"]:
                candidate_ids.add(r["target_project_id"])
        # fork lineage
        if project["forked_from_project_id"]:
            candidate_ids.add(project["forked_from_project_id"])
        for r in conn.execute(
                "SELECT id FROM projects WHERE forked_from_project_id = ?",
                (project["id"],),
        ).fetchall():
            candidate_ids.add(r["id"])
        # same organization public projects (bounded)
        if project["org_id"]:
            for r in conn.execute(
                    "SELECT id FROM projects WHERE org_id = ? AND id != ? "
                    "AND visibility = 'public' AND status = 'active' LIMIT 20",
                    (project["org_id"], project["id"]),
            ).fetchall():
                candidate_ids.add(r["id"])
        result = []
        seen = set()
        for pid in candidate_ids:
            if pid in seen or pid == project["id"]:
                continue
            seen.add(pid)
            prow = self._project_row(conn, pid)
            if prow is None:
                continue
            if not self._can_view_project(conn, prow, actor_id):
                continue
            if prow["visibility"] != "public" or prow["status"] != "active":
                continue
            result.append(self._project_summary(conn, prow))
            if len(result) >= limit:
                break
        return result

    def _target_project(self, conn: Any, target_type: str,
                        target_id: str) -> Any:
        table_map = {
            "discussion": ("discussions", "project_id", "deleted_at"),
            "artifact": ("artifacts", "project_id", "deleted_at"),
            "investigation": ("investigations", "project_id", None),
            "task": ("tasks", "project_id", "deleted_at"),
        }
        if target_type not in table_map:
            raise ValidationError("invalid target type")
        table, column, deleted = table_map[target_type]
        if deleted:
            row = conn.execute(
                "SELECT " + column + " AS project_id FROM " + table +
                " WHERE id = ? AND deleted_at IS NULL", (target_id,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT " + column + " AS project_id FROM " + table +
                " WHERE id = ?", (target_id,),
            ).fetchone()
        if row is None:
            raise NotFoundError(target_type + " not found")
        project = self._project_row(conn, row["project_id"])
        if project is None:
            raise NotFoundError("project not found")
        return project
