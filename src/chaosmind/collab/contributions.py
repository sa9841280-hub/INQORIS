"""Contribution proposals, revisions, review decisions and attribution."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .errors import ConflictError, ForbiddenError, NotFoundError, ValidationError, VersionConflictError
from .security import clean_text, MAX_TEXT_CHARS


CONTRIBUTION_STATUSES = ("open", "changes_requested", "approved", "rejected",
                         "withdrawn")


class ContributionMixin:

    def _contribution_row(self, conn: Any, contribution_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM contributions WHERE id = ?", (contribution_id,)
        ).fetchone()

    def _contribution_project(self, conn: Any, contribution: Any) -> Any:
        return self._project_row(conn, contribution["project_id"])

    def _can_view_contribution(self, conn: Any, contribution: Any,
                              actor_id: Optional[str]) -> bool:
        project = self._project_row(conn, contribution["project_id"])
        if project is None:
            return False
        return self._can_view_project(conn, project, actor_id)

    def _contribution_dict(self, conn: Any, row: Any,
                           include_revisions: bool = False) -> Dict[str, Any]:
        data = {
            "id": row["id"],
            "project_id": row["project_id"],
            "target_type": row["target_type"],
            "target_id": row["target_id"],
            "author": self._user_brief(conn, row["author_id"]),
            "title": row["title"],
            "description": row["description"],
            "evidence": row["evidence"],
            "status": row["status"],
            "base_version": row["base_version"],
            "proposed": {
                "title": row["proposed_title"],
                "description": row["proposed_description"],
                "content_text": row["proposed_content_text"],
                "metadata": self._json_load(row["proposed_metadata_json"], {}),
                "file_id": row["proposed_file_id"],
            },
            "current_revision": row["current_revision"],
            "accepted_version": row["accepted_version"],
            "decided_by": self._user_brief(conn, row["decided_by"]) if row["decided_by"] else None,
            "decided_at": row["decided_at"],
            "decision_comment": row["decision_comment"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        if include_revisions:
            rows = conn.execute(
                "SELECT * FROM contribution_revisions WHERE contribution_id = ? "
                "ORDER BY revision_number ASC", (row["id"],),
            ).fetchall()
            data["revisions"] = [self._revision_dict(conn, r) for r in rows]
        return data

    def _revision_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "revision_number": row["revision_number"],
            "author": self._user_brief(conn, row["author_id"]),
            "created_at": row["created_at"],
            "title": row["title"],
            "description": row["description"],
            "evidence": row["evidence"],
            "proposed": {
                "title": row["proposed_title"],
                "description": row["proposed_description"],
                "content_text": row["proposed_content_text"],
                "metadata": self._json_load(row["proposed_metadata_json"], {}),
                "file_id": row["proposed_file_id"],
            },
            "base_version": row["base_version"],
            "change_message": row["change_message"],
        }

    def _target_project_for_contribution(self, conn: Any, target_type: str,
                                         target_id: str,
                                         actor_id: Optional[str] = None) -> Any:
        if target_type == "artifact":
            artifact = conn.execute(
                "SELECT * FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                (target_id,),
            ).fetchone()
            if artifact is None:
                raise NotFoundError("artifact not found")
            project = self._project_row(conn, artifact["project_id"])
            if project is None or not self._can_view_project(conn, project, actor_id):
                raise NotFoundError("artifact not found")
            return project, artifact
        if target_type == "investigation":
            inv = conn.execute("SELECT * FROM investigations WHERE id = ?",
                               (target_id,)).fetchone()
            if inv is None:
                raise NotFoundError("investigation not found")
            project = self._project_row(conn, inv["project_id"])
            if project is None or not self._can_view_project(conn, project, actor_id):
                raise NotFoundError("investigation not found")
            return project, inv
        if target_type == "project":
            project = self._project_row(conn, target_id)
            if project is None or not self._can_view_project(conn, project, actor_id):
                raise NotFoundError("project not found")
            return project, project
        raise ValidationError("invalid contribution target type")

    def _can_submit_contribution(self, conn: Any, project: Any,
                                 actor_id: str) -> bool:
        role = self._project_role(conn, project, actor_id)
        if role is not None and self._role_rank(role) >= self._role_rank("contributor"):
            return True
        # Public projects allow any authenticated user to submit contributions.
        if project["visibility"] == "public" and project["status"] == "active":
            return True
        return False

    def create_contribution(self, actor_id: Optional[str], project_reference: str,
                            target_type: str, target_id: str, title: str,
                            description: str = "", evidence: str = "",
                            proposed_title: Optional[str] = None,
                            proposed_description: Optional[str] = None,
                            proposed_content_text: Optional[str] = None,
                            proposed_metadata: Any = None,
                            proposed_file_id: Optional[str] = None,
                            base_version: Optional[int] = None,
                            change_message: str = "") -> Dict[str, Any]:
        if target_type not in ("artifact", "investigation", "project"):
            raise ValidationError("invalid contribution target type")
        title = clean_text(title, "title", max_length=200)
        description = clean_text(description, "description", max_length=4000, allow_empty=True)
        evidence = clean_text(evidence, "evidence", max_length=20000, allow_empty=True)
        change_message = clean_text(change_message, "change_message", max_length=500, allow_empty=True)
        if proposed_content_text is not None:
            if not isinstance(proposed_content_text, str):
                raise ValidationError("proposed_content_text must be a string")
            if "\x00" in proposed_content_text:
                raise ValidationError("proposed_content_text contains a null byte")
            if len(proposed_content_text) > MAX_TEXT_CHARS:
                raise ValidationError("proposed_content_text is too large")
        proposed_metadata_json = self._metadata_json(proposed_metadata) if proposed_metadata is not None else "{}"
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            project, target = self._target_project_for_contribution(conn, target_type, target_id, actor["id"])
            if not self._can_view_project(conn, project, actor["id"]):
                raise NotFoundError("project not found")
            # If project_reference supplied, must match target's project.
            if project_reference is not None:
                ref_project = self._project_row(conn, project_reference)
                # allow slug/id; compare by id
                if ref_project is not None and ref_project["id"] != project["id"]:
                    raise ValidationError("contribution target does not belong to the specified project")
            if not self._can_submit_contribution(conn, project, actor["id"]):
                raise ForbiddenError("insufficient permission to contribute to this project")
            # For artifact targets, default base_version to current version.
            if target_type == "artifact":
                if base_version is None:
                    base_version = int(target["current_version"])
                if not isinstance(base_version, int) or isinstance(base_version, bool):
                    raise ValidationError("base_version must be an integer")
            else:
                base_version = None
            # proposed_file_id validation: must belong to same project
            if proposed_file_id is not None:
                frow = conn.execute("SELECT * FROM files WHERE id = ?", (proposed_file_id,)).fetchone()
                if frow is None or frow["project_id"] != project["id"]:
                    raise ValidationError("proposed file does not belong to this project")
            contribution_id = self.new_id()
            revision_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO contributions(id, project_id, target_type, target_id, author_id, "
                "title, description, evidence, status, base_version, proposed_title, "
                "proposed_description, proposed_content_text, proposed_metadata_json, "
                "proposed_file_id, current_revision, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                (contribution_id, project["id"], target_type, target_id, actor["id"],
                 title, description, evidence, base_version,
                 proposed_title, proposed_description, proposed_content_text,
                 proposed_metadata_json, proposed_file_id, now, now),
            )
            conn.execute(
                "INSERT INTO contribution_revisions(id, contribution_id, revision_number, "
                "author_id, created_at, title, description, evidence, proposed_title, "
                "proposed_description, proposed_content_text, proposed_metadata_json, "
                "proposed_file_id, base_version, change_message) "
                "VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (revision_id, contribution_id, actor["id"], now, title, description,
                 evidence, proposed_title, proposed_description, proposed_content_text,
                 proposed_metadata_json, proposed_file_id, base_version, change_message or "initial proposal"),
            )
            # Notify maintainers (project owner + admins)
            maintainer_ids = set()
            maintainer_ids.add(project["owner_id"])
            rows = conn.execute(
                "SELECT user_id FROM project_members WHERE project_id = ? AND role IN ('admin','owner')",
                (project["id"],),
            ).fetchall()
            for r in rows:
                maintainer_ids.add(r["user_id"])
            for mid in maintainer_ids:
                self._notify(conn, mid, actor["id"], "contribution_submitted",
                             "New contribution submitted: " + title,
                             project_id=project["id"], link="/projects/" + project["slug"])
            self._activity(conn, actor["id"], "contribution.submitted",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="contribution", target_id=contribution_id,
                           summary="submitted contribution: " + title,
                           metadata={"target_type": target_type, "target_id": target_id})
            row = self._contribution_row(conn, contribution_id)
            return self._contribution_dict(conn, row, include_revisions=True)

    def list_contributions(self, actor_id: Optional[str], project_reference: str,
                           status: Optional[str] = None,
                           target_type: Optional[str] = None,
                           limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        if status is not None and status not in CONTRIBUTION_STATUSES:
            raise ValidationError("invalid contribution status filter")
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            clauses = ["project_id = ?"]
            params: List[Any] = [project["id"]]
            if status:
                clauses.append("status = ?")
                params.append(status)
            if target_type:
                clauses.append("target_type = ?")
                params.append(target_type)
            total = conn.execute(
                "SELECT COUNT(*) AS n FROM contributions WHERE " + " AND ".join(clauses),
                params,
            ).fetchone()["n"]
            rows = conn.execute(
                "SELECT * FROM contributions WHERE " + " AND ".join(clauses) +
                " ORDER BY created_at DESC LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
            return {
                "project_id": project["id"],
                "contributions": [self._contribution_dict(conn, r) for r in rows],
                "total": total, "limit": limit, "offset": offset,
            }

    def get_contribution(self, actor_id: Optional[str],
                         contribution_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._contribution_row(conn, contribution_id)
            if row is None:
                raise NotFoundError("contribution not found")
            if not self._can_view_contribution(conn, row, actor_id):
                raise NotFoundError("contribution not found")
            return self._contribution_dict(conn, row, include_revisions=True)

    def revise_contribution(self, actor_id: Optional[str], contribution_id: str,
                            title: Optional[str] = None,
                            description: Optional[str] = None,
                            evidence: Optional[str] = None,
                            proposed_title: Any = ...,
                            proposed_description: Any = ...,
                            proposed_content_text: Any = ...,
                            proposed_metadata: Any = ...,
                            proposed_file_id: Any = ...,
                            base_version: Any = ...,
                            change_message: str = "") -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._contribution_row(conn, contribution_id)
            if row is None:
                raise NotFoundError("contribution not found")
            if row["author_id"] != actor["id"]:
                raise ForbiddenError("only the contribution author can revise it")
            if row["status"] not in ("open", "changes_requested"):
                raise ConflictError("contribution cannot be revised in its current state")
            project = self._project_row(conn, row["project_id"])
            if project is None:
                raise NotFoundError("project not found")
            new_title = row["title"] if title is None else clean_text(title, "title", max_length=200)
            new_description = row["description"] if description is None else clean_text(
                description, "description", max_length=4000, allow_empty=True)
            new_evidence = row["evidence"] if evidence is None else clean_text(
                evidence, "evidence", max_length=20000, allow_empty=True)
            # proposed fields
            new_proposed_title = row["proposed_title"] if proposed_title is ... else proposed_title
            new_proposed_description = row["proposed_description"] if proposed_description is ... else proposed_description
            new_proposed_content = row["proposed_content_text"] if proposed_content_text is ... else proposed_content_text
            if new_proposed_content is not None and not isinstance(new_proposed_content, str):
                raise ValidationError("proposed_content_text must be a string")
            if isinstance(new_proposed_content, str) and "\x00" in new_proposed_content:
                raise ValidationError("proposed_content_text contains a null byte")
            if isinstance(new_proposed_content, str) and len(new_proposed_content) > MAX_TEXT_CHARS:
                raise ValidationError("proposed_content_text is too large")
            if proposed_metadata is ...:
                new_proposed_metadata_json = row["proposed_metadata_json"]
            else:
                new_proposed_metadata_json = self._metadata_json(proposed_metadata) if proposed_metadata is not None else "{}"
            new_proposed_file_id = row["proposed_file_id"] if proposed_file_id is ... else proposed_file_id
            if new_proposed_file_id is not None:
                frow = conn.execute("SELECT * FROM files WHERE id = ?", (new_proposed_file_id,)).fetchone()
                if frow is None or frow["project_id"] != project["id"]:
                    raise ValidationError("proposed file does not belong to this project")
            new_base_version = row["base_version"] if base_version is ... else base_version
            if row["target_type"] == "artifact" and new_base_version is not None:
                if not isinstance(new_base_version, int) or isinstance(new_base_version, bool):
                    raise ValidationError("base_version must be an integer")
            change_message = clean_text(change_message, "change_message", max_length=500, allow_empty=True)
            new_revision_number = int(row["current_revision"]) + 1
            now = self.now_iso()
            revision_id = self.new_id()
            conn.execute(
                "INSERT INTO contribution_revisions(id, contribution_id, revision_number, "
                "author_id, created_at, title, description, evidence, proposed_title, "
                "proposed_description, proposed_content_text, proposed_metadata_json, "
                "proposed_file_id, base_version, change_message) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (revision_id, contribution_id, new_revision_number, actor["id"], now,
                 new_title, new_description, new_evidence, new_proposed_title,
                 new_proposed_description, new_proposed_content, new_proposed_metadata_json,
                 new_proposed_file_id, new_base_version,
                 change_message or "revised proposal"),
            )
            conn.execute(
                "UPDATE contributions SET title = ?, description = ?, evidence = ?, "
                "status = 'open', base_version = ?, proposed_title = ?, "
                "proposed_description = ?, proposed_content_text = ?, "
                "proposed_metadata_json = ?, proposed_file_id = ?, "
                "current_revision = ?, updated_at = ? WHERE id = ?",
                (new_title, new_description, new_evidence, new_base_version,
                 new_proposed_title, new_proposed_description, new_proposed_content,
                 new_proposed_metadata_json, new_proposed_file_id, new_revision_number,
                 now, contribution_id),
            )
            # Notify maintainers
            maintainer_ids = set([project["owner_id"]])
            rows = conn.execute(
                "SELECT user_id FROM project_members WHERE project_id = ? AND role IN ('admin','owner')",
                (project["id"],),
            ).fetchall()
            for r in rows:
                maintainer_ids.add(r["user_id"])
            for mid in maintainer_ids:
                self._notify(conn, mid, actor["id"], "contribution_revised",
                             "Contribution revised: " + new_title,
                             project_id=project["id"], link="/projects/" + project["slug"])
            self._activity(conn, actor["id"], "contribution.revised",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="contribution", target_id=contribution_id,
                           summary="revised contribution: " + new_title)
            updated = self._contribution_row(conn, contribution_id)
            return self._contribution_dict(conn, updated, include_revisions=True)

    def withdraw_contribution(self, actor_id: Optional[str],
                              contribution_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._contribution_row(conn, contribution_id)
            if row is None:
                raise NotFoundError("contribution not found")
            if row["author_id"] != actor["id"]:
                raise ForbiddenError("only the contribution author can withdraw it")
            if row["status"] not in ("open", "changes_requested"):
                raise ConflictError("contribution cannot be withdrawn in its current state")
            now = self.now_iso()
            conn.execute(
                "UPDATE contributions SET status = 'withdrawn', updated_at = ? WHERE id = ?",
                (now, contribution_id),
            )
            project = self._project_row(conn, row["project_id"])
            self._activity(conn, actor["id"], "contribution.withdrawn",
                           project_id=row["project_id"],
                           org_id=project["org_id"] if project else None,
                           target_type="contribution", target_id=contribution_id,
                           summary="withdrew contribution: " + row["title"])
            updated = self._contribution_row(conn, contribution_id)
            return self._contribution_dict(conn, updated)

    def decide_contribution(self, actor_id: Optional[str], contribution_id: str,
                            decision: str, comment: str = "") -> Dict[str, Any]:
        if decision not in ("approve", "reject", "request_changes"):
            raise ValidationError("decision must be approve, reject or request_changes")
        comment = clean_text(comment, "comment", max_length=4000, allow_empty=True)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._contribution_row(conn, contribution_id)
            if row is None:
                raise NotFoundError("contribution not found")
            project = self._project_row(conn, row["project_id"])
            if project is None:
                raise NotFoundError("project not found")
            role = self._project_role(conn, project, actor["id"])
            if role not in ("admin", "owner"):
                raise ForbiddenError("only project maintainers can decide contributions")
            if row["status"] not in ("open", "changes_requested"):
                raise ConflictError("contribution has already been decided")
            now = self.now_iso()
            if decision == "approve":
                new_status = "approved"
                accepted_version = None
                # Apply to artifact target if applicable.
                if row["target_type"] == "artifact":
                    artifact = conn.execute(
                        "SELECT * FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                        (row["target_id"],),
                    ).fetchone()
                    if artifact is not None:
                        current_version = int(artifact["current_version"])
                        base = row["base_version"]
                        if base is not None and base != current_version:
                            raise VersionConflictError(
                                "target artifact changed since contribution was submitted",
                                details={"current_version": current_version,
                                         "base_version": base},
                            )
                        # Create new version with proposed content.
                        new_title = row["proposed_title"] if row["proposed_title"] is not None else artifact["title"]
                        new_title = clean_text(new_title, "title", max_length=200)
                        new_description = row["proposed_description"] if row["proposed_description"] is not None else artifact["description"]
                        new_description = clean_text(new_description, "description", max_length=4000, allow_empty=True)
                        new_content = row["proposed_content_text"] if row["proposed_content_text"] is not None else None
                        # if proposed content not supplied, keep current version content
                        current = conn.execute(
                            "SELECT * FROM artifact_versions WHERE artifact_id = ? AND version = ?",
                            (artifact["id"], current_version),
                        ).fetchone()
                        if row["proposed_content_text"] is None:
                            new_content = current["content_text"] if current is not None else None
                        new_metadata_json = row["proposed_metadata_json"] or (current["metadata_json"] if current is not None else "{}")
                        file_id = current["file_id"] if current is not None else None
                        file_name = current["filename"] if current is not None else None
                        checksum = current["checksum"] if current is not None else None
                        size_bytes = current["size_bytes"] if current is not None else 0
                        if row["proposed_file_id"] is not None:
                            frow = conn.execute("SELECT * FROM files WHERE id = ?", (row["proposed_file_id"],)).fetchone()
                            if frow is not None:
                                file_id = frow["id"]
                                file_name = frow["filename"]
                                checksum = frow["sha256"]
                                size_bytes = frow["size_bytes"]
                        new_version = current_version + 1
                        conn.execute(
                            "INSERT INTO artifact_versions(id, artifact_id, version, author_id, "
                            "created_at, title, description, content_text, metadata_json, "
                            "file_id, filename, checksum, size_bytes, change_message) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (self.new_id(), artifact["id"], new_version, row["author_id"], now,
                             new_title, new_description, new_content, new_metadata_json,
                             file_id, file_name, checksum, size_bytes,
                             "accepted contribution %s: %s" % (row["id"], row["title"])),
                        )
                        conn.execute(
                            "UPDATE artifacts SET title = ?, description = ?, metadata_json = ?, "
                            "current_version = ?, updated_at = ? WHERE id = ?",
                            (new_title, new_description, new_metadata_json, new_version, now,
                             artifact["id"]),
                        )
                        accepted_version = new_version
                        self._activity(conn, actor["id"], "artifact.version_created",
                                       project_id=project["id"], org_id=project["org_id"],
                                       target_type="artifact", target_id=artifact["id"],
                                       summary="applied accepted contribution %s" % row["id"],
                                       metadata={"contribution_id": row["id"],
                                                 "version": new_version,
                                                 "contributor_id": row["author_id"]})
                conn.execute(
                    "UPDATE contributions SET status = ?, decided_by = ?, decided_at = ?, "
                    "decision_comment = ?, accepted_version = ?, updated_at = ? WHERE id = ?",
                    (new_status, actor["id"], now, comment, accepted_version, now, contribution_id),
                )
                self._notify(conn, row["author_id"], actor["id"], "contribution_accepted",
                             "Your contribution was accepted: " + row["title"],
                             project_id=project["id"], link="/projects/" + project["slug"])
            elif decision == "reject":
                conn.execute(
                    "UPDATE contributions SET status = 'rejected', decided_by = ?, "
                    "decided_at = ?, decision_comment = ?, updated_at = ? WHERE id = ?",
                    (actor["id"], now, comment, now, contribution_id),
                )
                self._notify(conn, row["author_id"], actor["id"], "contribution_rejected",
                             "Your contribution was rejected: " + row["title"],
                             project_id=project["id"], link="/projects/" + project["slug"])
            else:  # request_changes
                conn.execute(
                    "UPDATE contributions SET status = 'changes_requested', decided_by = ?, "
                    "decided_at = ?, decision_comment = ?, updated_at = ? WHERE id = ?",
                    (actor["id"], now, comment, now, contribution_id),
                )
                self._notify(conn, row["author_id"], actor["id"], "changes_requested",
                             "Changes requested on your contribution: " + row["title"],
                             project_id=project["id"], link="/projects/" + project["slug"])
            self._activity(conn, actor["id"], "contribution.decided",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="contribution", target_id=contribution_id,
                           summary="contribution decision: " + decision,
                           metadata={"decision": decision, "comment": comment})
            updated = self._contribution_row(conn, contribution_id)
            return self._contribution_dict(conn, updated, include_revisions=True)
