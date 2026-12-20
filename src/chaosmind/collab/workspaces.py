"""Persistence for Phase 12 shared workspaces."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .errors import ConflictError, NotFoundError, ValidationError
from .security import clean_text, slugify, validate_slug


def _workspace_to_dict(row: Any) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "organization_id": row["organization_id"],
        "slug": row["slug"],
        "name": row["name"],
        "description": row["description"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "archived_at": row["archived_at"],
    }


def _workspace_project_link_to_dict(link: Any) -> Dict[str, Any]:
    return {
        "id": link["id"],
        "workspace_id": link["workspace_id"],
        "project_id": link["project_id"],
        "added_by": link["added_by"],
        "created_at": link["created_at"],
    }


class WorkspaceMixin:
    # ------------------------------------------------------------------
    # Workspace row helpers
    # ------------------------------------------------------------------
    def _workspace_row(self, conn: Any, workspace_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM workspaces WHERE id = ?", (workspace_id,)
        ).fetchone()

    def _require_workspace(self, conn: Any, workspace_id: str) -> Any:
        row = self._workspace_row(conn, workspace_id)
        if row is None:
            raise NotFoundError("workspace not found")
        return row

    def _workspace_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        data = _workspace_to_dict(row)
        data["project_count"] = conn.execute(
            "SELECT COUNT(*) AS n FROM workspace_projects WHERE workspace_id = ?",
            (row["id"],),
        ).fetchone()["n"]
        return data

    # ------------------------------------------------------------------
    # Workspace lifecycle
    # ------------------------------------------------------------------
    def create_workspace(self, actor_id: Optional[str], organization_id: str,
                         name: str, description: Optional[str] = None,
                         slug: Optional[str] = None) -> Dict[str, Any]:
        name = clean_text(name, "name", max_length=100)
        if len(name) < 2:
            raise ValidationError("workspace name is too short")
        if description is None:
            description = ""
        description = clean_text(description, "description", max_length=1000,
                                 allow_empty=True)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            org = self._require_org_role(conn, organization_id,
                                         actor["id"], "admin")
            if slug is not None:
                slug = validate_slug(slug)
            else:
                slug = slugify(name)
            existing = conn.execute(
                "SELECT 1 FROM workspaces WHERE organization_id = ? "
                "AND slug = ? COLLATE NOCASE",
                (org["id"], slug),
            ).fetchone()
            if existing is not None:
                raise ConflictError(
                    "workspace slug is already in use in this organization")
            workspace_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO workspaces(id, organization_id, slug, name, "
                "description, created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (workspace_id, org["id"], slug, name, description,
                 actor["id"], now, now),
            )
            self._activity(conn, actor["id"], "workspace.created",
                           org_id=org["id"], target_type="workspace",
                           target_id=workspace_id,
                           summary="created workspace " + name)
            row = self._workspace_row(conn, workspace_id)
            return self._workspace_dict(conn, row)

    def list_workspaces(self, actor_id: Optional[str],
                        organization_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, organization_id,
                                         actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM workspaces WHERE organization_id = ? "
                "AND archived_at IS NULL ORDER BY created_at ASC, id ASC",
                (org["id"],),
            ).fetchall()
            return {"workspaces": [self._workspace_dict(conn, row)
                                   for row in rows]}

    def get_workspace(self, actor_id: Optional[str],
                      workspace_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._require_workspace(conn, workspace_id)
            self._require_org_role(conn, row["organization_id"],
                                   actor_id, "viewer")
            if row["archived_at"] is not None:
                raise NotFoundError("workspace not found")
            links = conn.execute(
                "SELECT * FROM workspace_projects WHERE workspace_id = ? "
                "ORDER BY created_at ASC, id ASC",
                (row["id"],),
            ).fetchall()
            projects: List[Dict[str, Any]] = []
            for link in links:
                project = self._project_row(conn, link["project_id"])
                if project is None:
                    continue
                entry: Dict[str, Any] = {
                    "id": project["id"],
                    "name": project["name"],
                    "role": self._project_role(conn, project, actor_id),
                }
                projects.append(entry)
            data = self._workspace_dict(conn, row)
            data["projects"] = projects
            data["project_count"] = len(projects)
            return data

    def update_workspace(self, actor_id: Optional[str], workspace_id: str,
                         name: Optional[str] = None,
                         description: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._require_workspace(conn, workspace_id)
            self._require_org_role(conn, row["organization_id"],
                                   actor_id, "admin")
            if row["archived_at"] is not None:
                raise NotFoundError("workspace not found")
            updates: List[str] = []
            params: List[Any] = []
            if name is not None:
                clean = clean_text(name, "name", max_length=100)
                if len(clean) < 2:
                    raise ValidationError("workspace name is too short")
                updates.append("name = ?")
                params.append(clean)
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(description, "description",
                                         max_length=1000, allow_empty=True))
            if not updates:
                raise ValidationError("no workspace fields supplied")
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(row["id"])
            conn.execute("UPDATE workspaces SET " + ", ".join(updates) +
                         " WHERE id = ?", params)
            self._activity(conn, actor_id, "workspace.updated",
                           org_id=row["organization_id"],
                           target_type="workspace", target_id=row["id"],
                           summary="updated workspace")
            return self._workspace_dict(
                conn, self._workspace_row(conn, row["id"]))

    def archive_workspace(self, actor_id: Optional[str],
                          workspace_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._require_workspace(conn, workspace_id)
            self._require_org_role(conn, row["organization_id"],
                                   actor_id, "admin")
            now = self.now_iso()
            conn.execute("UPDATE workspaces SET archived_at = ? "
                         "WHERE id = ?", (now, row["id"]))
            self._activity(conn, actor_id, "workspace.archived",
                           org_id=row["organization_id"],
                           target_type="workspace", target_id=row["id"],
                           summary="archived workspace")
            return self._workspace_dict(
                conn, self._workspace_row(conn, row["id"]))

    # ------------------------------------------------------------------
    # Workspace project links
    # ------------------------------------------------------------------
    def add_workspace_project(self, actor_id: Optional[str],
                              workspace_id: str,
                              project_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._require_workspace(conn, workspace_id)
            self._require_org_role(conn, row["organization_id"],
                                   actor_id, "admin")
            if row["archived_at"] is not None:
                raise NotFoundError("workspace not found")
            project = self._require_project_view(conn, project_id, actor_id)
            if (project["org_id"] is not None
                    and project["org_id"] != row["organization_id"]):
                raise ValidationError(
                    "project does not belong to the workspace organization")
            existing = conn.execute(
                "SELECT 1 FROM workspace_projects WHERE workspace_id = ? "
                "AND project_id = ?",
                (row["id"], project["id"]),
            ).fetchone()
            if existing is not None:
                raise ConflictError(
                    "project already added to this workspace")
            link_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO workspace_projects(id, workspace_id, "
                "project_id, added_by, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (link_id, row["id"], project["id"], actor_id, now),
            )
            self._activity(conn, actor_id, "workspace_project.added",
                           org_id=row["organization_id"],
                           project_id=project["id"],
                           target_type="workspace", target_id=row["id"],
                           summary="added project to workspace")
            return self._workspace_dict(
                conn, self._workspace_row(conn, row["id"]))

    def remove_workspace_project(self, actor_id: Optional[str],
                                 workspace_id: str,
                                 project_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._require_workspace(conn, workspace_id)
            self._require_org_role(conn, row["organization_id"],
                                   actor_id, "admin")
            project = self._require_project_view(conn, project_id, actor_id)
            if (project["org_id"] is not None
                    and project["org_id"] != row["organization_id"]):
                raise ValidationError(
                    "project does not belong to the workspace organization")
            link = conn.execute(
                "SELECT * FROM workspace_projects WHERE workspace_id = ? "
                "AND project_id = ?",
                (row["id"], project["id"]),
            ).fetchone()
            if link is None:
                raise NotFoundError("workspace project link not found")
            conn.execute("DELETE FROM workspace_projects WHERE id = ?",
                         (link["id"],))
            self._activity(conn, actor_id, "workspace_project.removed",
                           org_id=row["organization_id"],
                           project_id=project["id"],
                           target_type="workspace", target_id=row["id"],
                           summary="removed project from workspace")
            return self._workspace_dict(
                conn, self._workspace_row(conn, row["id"]))

    def list_workspace_projects(self, actor_id: Optional[str],
                                workspace_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._require_workspace(conn, workspace_id)
            self._require_org_role(conn, row["organization_id"],
                                   actor_id, "viewer")
            links = conn.execute(
                "SELECT * FROM workspace_projects WHERE workspace_id = ? "
                "ORDER BY created_at ASC, id ASC",
                (row["id"],),
            ).fetchall()
            items: List[Dict[str, Any]] = []
            for link in links:
                project = self._project_row(conn, link["project_id"])
                item = _workspace_project_link_to_dict(link)
                item["name"] = project["name"] if project is not None else None
                items.append(item)
            return {"projects": items}

    def workspace_overview(self, actor_id: Optional[str],
                           workspace_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._require_workspace(conn, workspace_id)
            self._require_org_role(conn, row["organization_id"],
                                   actor_id, "viewer")
            if row["archived_at"] is not None:
                raise NotFoundError("workspace not found")
            workspace: Dict[str, Any] = {
                "id": row["id"],
                "name": row["name"],
                "slug": row["slug"],
                "organization_id": row["organization_id"],
                "project_count": conn.execute(
                    "SELECT COUNT(*) AS n FROM workspace_projects "
                    "WHERE workspace_id = ?",
                    (row["id"],),
                ).fetchone()["n"],
            }
            data: Dict[str, Any] = {
                "workspace": workspace,
                "projects": [],
            }
            links = conn.execute(
                "SELECT * FROM workspace_projects WHERE workspace_id = ? "
                "ORDER BY created_at ASC, id ASC",
                (row["id"],),
            ).fetchall()
            for link in links:
                project = self._project_row(conn, link["project_id"])
                entry: Dict[str, Any] = {
                    "project_id": link["project_id"],
                    "project_name": project["name"] if project is not None else None,
                    "accessible": False,
                    "workflows": [],
                    "investigations": [],
                }
                if project is not None:
                    try:
                        self._require_project_view(conn, project["id"], actor_id)
                        entry["accessible"] = True
                    except Exception:
                        entry["accessible"] = False
                if not entry["accessible"]:
                    data["projects"].append(entry)
                    continue
                wf_rows = conn.execute(
                    "SELECT * FROM problem_workflows WHERE project_id = ?",
                    (project["id"],),
                ).fetchall()
                workflows: List[Dict[str, Any]] = []
                for wf in wf_rows:
                    try:
                        self._require_problem_workflow_read(conn, wf, actor_id)
                    except NotFoundError:
                        continue
                    workflows.append({
                        "id": wf["id"],
                        "title": wf["problem_name"],
                        "domain": wf["domain"],
                        "validation_status": wf["validation_status"],
                        "visibility": wf["visibility"],
                        "created_at": wf["created_at"],
                    })
                workflows.sort(key=lambda w: (w["created_at"], w["id"]),
                               reverse=True)
                entry["workflows"] = workflows
                inv_rows = conn.execute(
                    "SELECT * FROM investigations WHERE project_id = ?",
                    (project["id"],),
                ).fetchall()
                inv_rows = sorted(
                    inv_rows,
                    key=lambda r: (r["created_at"], r["id"]),
                    reverse=True,
                )
                entry["investigations"] = [
                    {"id": r["id"], "title": r["id"], "status": r["status"]}
                    for r in inv_rows
                ]
                data["projects"].append(entry)
            return data
