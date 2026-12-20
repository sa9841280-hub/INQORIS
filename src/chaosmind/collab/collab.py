"""Discussions, comments, tasks, reviews and notifications."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from .security import clean_text, MAX_TEXT_CHARS

TASK_STATUSES = ("open", "in_progress", "review", "done", "cancelled")
REVIEW_DECISIONS = ("approved", "changes_requested", "rejected")
COMMENT_TARGETS = ("discussion", "artifact", "investigation", "task")


class CollabMixin:

    # ------------------------------------------------------------------
    # Discussions
    # ------------------------------------------------------------------
    def _discussion_dict(self, conn: Any, row: Any,
                         include_body: bool = True) -> Dict[str, Any]:
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM comments WHERE target_type = 'discussion' "
            "AND target_id = ? AND deleted_at IS NULL", (row["id"],),
        ).fetchone()["n"]
        data = {
            "id": row["id"],
            "project_id": row["project_id"],
            "title": row["title"],
            "author": self._user_brief(conn, row["author_id"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "comment_count": count,
        }
        if include_body:
            data["body"] = row["body"]
        return data

    def create_discussion(self, actor_id: Optional[str], project_reference: str,
                          title: str, body: str) -> Dict[str, Any]:
        title = clean_text(title, "title", max_length=200)
        body = clean_text(body, "body", max_length=20000)
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "contributor")
            discussion_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO discussions(id, project_id, author_id, title, body, "
                "created_at, updated_at, deleted_at) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                (discussion_id, project["id"], actor_id, title, body, now, now),
            )
            self._activity(conn, actor_id, "discussion.created",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="discussion", target_id=discussion_id,
                           summary="started discussion: " + title)
            self._notify_mentions(conn, project, actor_id, body,
                                  "/projects/%s#discussion-%s" % (project["slug"],
                                                                  discussion_id))
            row = conn.execute("SELECT * FROM discussions WHERE id = ?",
                               (discussion_id,)).fetchone()
            return self._discussion_dict(conn, row)

    def list_discussions(self, actor_id: Optional[str], project_reference: str,
                         limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            total = conn.execute(
                "SELECT COUNT(*) AS n FROM discussions WHERE project_id = ? "
                "AND deleted_at IS NULL", (project["id"],),
            ).fetchone()["n"]
            rows = conn.execute(
                "SELECT * FROM discussions WHERE project_id = ? AND deleted_at IS NULL "
                "ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                (project["id"], limit, offset),
            ).fetchall()
            return {"project_id": project["id"],
                    "discussions": [self._discussion_dict(conn, r, include_body=False)
                                    for r in rows],
                    "total": total, "limit": limit, "offset": offset}

    def get_discussion(self, actor_id: Optional[str],
                       discussion_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM discussions WHERE id = ? AND deleted_at IS NULL",
                (discussion_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError("discussion not found")
            project = self._project_row(conn, row["project_id"])
            if project is None or not self._can_view_project(conn, project, actor_id):
                raise NotFoundError("discussion not found")
            data = self._discussion_dict(conn, row)
            data["comments"] = self._comments_for(conn, "discussion", discussion_id)
            return data

    # ------------------------------------------------------------------
    # Comments
    # ------------------------------------------------------------------
    def _comment_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "target_type": row["target_type"],
            "target_id": row["target_id"],
            "author": self._user_brief(conn, row["author_id"]),
            "parent_id": row["parent_id"],
            "body": row["body"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "edited_at": row["edited_at"],
        }

    def _comments_for(self, conn: Any, target_type: str,
                      target_id: str) -> List[Dict[str, Any]]:
        rows = conn.execute(
            "SELECT * FROM comments WHERE target_type = ? AND target_id = ? "
            "AND deleted_at IS NULL ORDER BY created_at ASC, id ASC",
            (target_type, target_id),
        ).fetchall()
        return [self._comment_dict(conn, r) for r in rows]

    def list_comments(self, actor_id: Optional[str], target_type: str,
                      target_id: str) -> Dict[str, Any]:
        if target_type not in COMMENT_TARGETS:
            raise ValidationError("invalid target type")
        with self.db.transaction() as conn:
            project = self._target_project(conn, target_type, target_id)
            if not self._can_view_project(conn, project, actor_id):
                raise NotFoundError(target_type + " not found")
            return {"target_type": target_type, "target_id": target_id,
                    "project_id": project["id"],
                    "comments": self._comments_for(conn, target_type, target_id)}

    def add_comment(self, actor_id: Optional[str], target_type: str,
                    target_id: str, body: str,
                    parent_id: Optional[str] = None) -> Dict[str, Any]:
        if target_type not in COMMENT_TARGETS:
            raise ValidationError("invalid target type")
        body = clean_text(body, "body", max_length=10000)
        with self.db.transaction() as conn:
            project = self._target_project(conn, target_type, target_id)
            self._require_project_role(conn, project["id"], actor_id, "contributor")
            return self._insert_comment_row(
                conn, actor_id, target_type, target_id, body, parent_id)

    def _insert_comment_row(self, conn: Any, actor_id: Optional[str],
                            target_type: str, target_id: str, body: str,
                            parent_id: Optional[str] = None
                            ) -> Dict[str, Any]:
        body = clean_text(body, "body", max_length=10000)
        project = self._target_project(conn, target_type, target_id)
        parent_row = None
        if parent_id is not None:
            parent_row = conn.execute(
                "SELECT * FROM comments WHERE id = ? AND deleted_at IS NULL",
                (parent_id,),
            ).fetchone()
            if parent_row is None:
                raise NotFoundError("parent comment not found")
            if (parent_row["target_type"] != target_type
                    or parent_row["target_id"] != target_id):
                raise ValidationError("reply must target the same item")
        comment_id = self.new_id()
        now = self.now_iso()
        conn.execute(
            "INSERT INTO comments(id, project_id, target_type, target_id, "
            "author_id, parent_id, body, created_at, updated_at, edited_at, "
            "deleted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)",
            (comment_id, project["id"], target_type, target_id, actor_id,
             parent_id, body, now, now),
        )
        self._activity(conn, actor_id, "comment.created",
                       project_id=project["id"], org_id=project["org_id"],
                       target_type=target_type, target_id=target_id,
                       summary="commented on a " + target_type)
        link = "/projects/%s" % project["slug"]
        if parent_row is not None:
            self._notify(conn, parent_row["author_id"], actor_id, "reply",
                         "Someone replied to your comment",
                         project_id=project["id"], link=link)
        self._notify_mentions(conn, project, actor_id, body, link)
        row = conn.execute("SELECT * FROM comments WHERE id = ?",
                           (comment_id,)).fetchone()
        return self._comment_dict(conn, row)

    def edit_comment(self, actor_id: Optional[str], comment_id: str,
                     body: str) -> Dict[str, Any]:
        body = clean_text(body, "body", max_length=10000)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM comments WHERE id = ? AND deleted_at IS NULL",
                (comment_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError("comment not found")
            project = self._project_row(conn, row["project_id"])
            if project is None:
                raise NotFoundError("comment not found")
            role = self._project_role(conn, project, actor["id"])
            if row["author_id"] != actor["id"] and role not in ("admin", "owner"):
                raise ForbiddenError("only the author or a project manager can edit this comment")
            now = self.now_iso()
            conn.execute(
                "UPDATE comments SET body = ?, edited_at = ?, updated_at = ? WHERE id = ?",
                (body, now, now, comment_id),
            )
            self._activity(conn, actor["id"], "comment.edited",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type=row["target_type"], target_id=row["target_id"],
                           summary="edited a comment")
            updated = conn.execute("SELECT * FROM comments WHERE id = ?",
                                   (comment_id,)).fetchone()
            return self._comment_dict(conn, updated)

    def delete_comment(self, actor_id: Optional[str],
                       comment_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM comments WHERE id = ? AND deleted_at IS NULL",
                (comment_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError("comment not found")
            project = self._project_row(conn, row["project_id"])
            if project is None:
                raise NotFoundError("comment not found")
            role = self._project_role(conn, project, actor["id"])
            if row["author_id"] != actor["id"] and role not in ("admin", "owner"):
                raise ForbiddenError("only the author or a project manager can delete this comment")
            conn.execute("UPDATE comments SET deleted_at = ?, updated_at = ? WHERE id = ?",
                         (self.now_iso(), self.now_iso(), comment_id))
            self._activity(conn, actor["id"], "comment.deleted",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type=row["target_type"], target_id=row["target_id"],
                           summary="deleted a comment")
            return {"deleted": True, "comment_id": comment_id}

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------
    def _task_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "title": row["title"],
            "description": row["description"],
            "assignee": self._user_brief(conn, row["assignee_id"]),
            "created_by": self._user_brief(conn, row["created_by"]),
            "status": row["status"],
            "milestone_id": row["milestone_id"] if "milestone_id" in row.keys() else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _validate_assignee(self, conn: Any, project: Any,
                           assignee_id: Optional[str]) -> Optional[str]:
        if assignee_id is None:
            return None
        user = self._user_row(conn, assignee_id)
        if user is None or not user["is_active"]:
            raise NotFoundError("assignee not found")
        role = self._project_role(conn, project, assignee_id)
        if role is None or self._role_rank(role) < self._role_rank("contributor"):
            raise ValidationError("assignee must be a project contributor or manager")
        return assignee_id

    @staticmethod
    def _role_rank(role: Optional[str]) -> int:
        return {"viewer": 1, "contributor": 2, "admin": 3, "owner": 4}.get(role or "", 0)

    def create_task(self, actor_id: Optional[str], project_reference: str,
                    title: str, description: str = "",
                    assignee_id: Optional[str] = None,
                    milestone_id: Optional[str] = None) -> Dict[str, Any]:
        title = clean_text(title, "title", max_length=200)
        description = clean_text(description, "description", max_length=10000,
                                 allow_empty=True)
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "contributor")
            assignee_id = self._validate_assignee(conn, project, assignee_id)
            resolved_milestone_id = None
            if milestone_id is not None:
                ms = conn.execute("SELECT * FROM milestones WHERE id = ?", (milestone_id,)).fetchone()
                if ms is None or ms["project_id"] != project["id"]:
                    raise ValidationError("milestone does not belong to this project")
                resolved_milestone_id = ms["id"]
            task_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO tasks(id, project_id, title, description, assignee_id, "
                "created_by, status, created_at, updated_at, deleted_at, milestone_id) "
                "VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, NULL, ?)",
                (task_id, project["id"], title, description, assignee_id, actor_id,
                 now, now, resolved_milestone_id),
            )
            self._activity(conn, actor_id, "task.created",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="task", target_id=task_id,
                           summary="created task: " + title,
                           metadata={"assignee_id": assignee_id})
            if assignee_id:
                self._notify(conn, assignee_id, actor_id, "task_assigned",
                             "You were assigned a task: " + title,
                             project_id=project["id"],
                             link="/projects/%s" % project["slug"])
            row = conn.execute("SELECT * FROM tasks WHERE id = ?",
                               (task_id,)).fetchone()
            return self._task_dict(conn, row)

    def list_tasks(self, actor_id: Optional[str], project_reference: str,
                   status: Optional[str] = None,
                   assignee_id: Optional[str] = None) -> Dict[str, Any]:
        if status is not None and status not in TASK_STATUSES:
            raise ValidationError("invalid task status filter")
        with self.db.transaction() as conn:
            project = self._require_project_view(conn, project_reference, actor_id)
            clauses = ["project_id = ?", "deleted_at IS NULL"]
            params: List[Any] = [project["id"]]
            if status:
                clauses.append("status = ?")
                params.append(status)
            if assignee_id:
                clauses.append("assignee_id = ?")
                params.append(assignee_id)
            rows = conn.execute(
                "SELECT * FROM tasks WHERE " + " AND ".join(clauses) +
                " ORDER BY updated_at DESC", params,
            ).fetchall()
            return {"project_id": project["id"],
                    "tasks": [self._task_dict(conn, r) for r in rows]}

    def get_task(self, actor_id: Optional[str], task_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ? AND deleted_at IS NULL", (task_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("task not found")
            project = self._project_row(conn, row["project_id"])
            if project is None or not self._can_view_project(conn, project, actor_id):
                raise NotFoundError("task not found")
            return self._task_dict(conn, row)

    def update_task(self, actor_id: Optional[str], task_id: str,
                    title: Optional[str] = None,
                    description: Optional[str] = None,
                    assignee_id: Any = ...,
                    status: Optional[str] = None,
                    milestone_id: Any = ...) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ? AND deleted_at IS NULL", (task_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("task not found")
            project = self._project_row(conn, row["project_id"])
            if project is None:
                raise NotFoundError("task not found")
            role = self._project_role(conn, project, actor["id"])
            if role is None or self._role_rank(role) < self._role_rank("contributor"):
                raise ForbiddenError("insufficient project permission")
            is_manager = role in ("admin", "owner")
            is_creator = row["created_by"] == actor["id"]
            is_assignee = row["assignee_id"] == actor["id"]
            content_fields = any(v is not None for v in (title, description)) or (
                assignee_id is not ...)
            if content_fields and not (is_creator or is_manager):
                raise ForbiddenError("only the task creator or a project manager can edit task details")
            if status is not None and not (is_creator or is_manager or is_assignee):
                raise ForbiddenError("only the assignee, creator or a project manager can change task status")
            updates: List[str] = []
            params: List[Any] = []
            changed: List[str] = []
            if title is not None:
                updates.append("title = ?")
                params.append(clean_text(title, "title", max_length=200))
                changed.append("title")
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(description, "description", max_length=10000,
                                         allow_empty=True))
                changed.append("description")
            new_assignee = row["assignee_id"]
            if assignee_id is not ...:
                new_assignee = self._validate_assignee(conn, project, assignee_id)
                updates.append("assignee_id = ?")
                params.append(new_assignee)
                changed.append("assignee")
            if status is not None:
                if status not in TASK_STATUSES:
                    raise ValidationError("invalid task status")
                updates.append("status = ?")
                params.append(status)
                changed.append("status")
            if milestone_id is not ...:
                if milestone_id is None or milestone_id == "":
                    resolved_ms = None
                else:
                    ms = conn.execute("SELECT * FROM milestones WHERE id = ?", (milestone_id,)).fetchone()
                    if ms is None or ms["project_id"] != project["id"]:
                        raise ValidationError("milestone does not belong to this project")
                    resolved_ms = ms["id"]
                updates.append("milestone_id = ?")
                params.append(resolved_ms)
                changed.append("milestone")
            if not changed:
                raise ValidationError("no task fields supplied")
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(task_id)
            conn.execute("UPDATE tasks SET " + ", ".join(updates) + " WHERE id = ?",
                         params)
            self._activity(conn, actor["id"], "task.updated",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="task", target_id=task_id,
                           summary="updated task: " + ", ".join(changed),
                           metadata={"changed": changed,
                                     "status": status or row["status"]})
            if new_assignee and new_assignee != row["assignee_id"]:
                self._notify(conn, new_assignee, actor["id"], "task_assigned",
                             "You were assigned a task: " + row["title"],
                             project_id=project["id"],
                             link="/projects/%s" % project["slug"])
            updated = conn.execute("SELECT * FROM tasks WHERE id = ?",
                                   (task_id,)).fetchone()
            return self._task_dict(conn, updated)

    def delete_task(self, actor_id: Optional[str], task_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ? AND deleted_at IS NULL", (task_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("task not found")
            project = self._project_row(conn, row["project_id"])
            if project is None:
                raise NotFoundError("task not found")
            role = self._project_role(conn, project, actor["id"])
            if row["created_by"] != actor["id"] and role not in ("admin", "owner"):
                raise ForbiddenError("only the task creator or a project manager can delete this task")
            now = self.now_iso()
            conn.execute("UPDATE tasks SET deleted_at = ?, updated_at = ? WHERE id = ?",
                         (now, now, task_id))
            self._activity(conn, actor["id"], "task.deleted",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="task", target_id=task_id,
                           summary="deleted task: " + row["title"])
            return {"deleted": True, "task_id": task_id}

    # ------------------------------------------------------------------
    # Reviews
    # ------------------------------------------------------------------
    def _review_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "target_type": row["target_type"],
            "target_id": row["target_id"],
            "requester": self._user_brief(conn, row["requester_id"]),
            "reviewer": self._user_brief(conn, row["reviewer_id"]),
            "status": row["status"],
            "note": row["note"],
            "decision_comment": row["decision_comment"],
            "created_at": row["created_at"],
            "decided_at": row["decided_at"],
        }

    def request_review(self, actor_id: Optional[str], project_reference: str,
                       target_type: str, target_id: str, reviewer_id: str,
                       note: str = "") -> Dict[str, Any]:
        if target_type not in ("artifact", "investigation"):
            raise ValidationError("reviews support artifact or investigation targets")
        note = clean_text(note, "note", max_length=2000, allow_empty=True)
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "contributor")
            target_project = self._target_project(conn, target_type, target_id)
            if target_project["id"] != project["id"]:
                raise ValidationError("target does not belong to this project")
            if reviewer_id == actor_id:
                raise ValidationError("you cannot request a review from yourself")
            reviewer = self._user_row(conn, reviewer_id)
            if reviewer is None or not reviewer["is_active"]:
                raise NotFoundError("reviewer not found")
            if self._project_role(conn, project, reviewer_id) is None:
                raise ValidationError("reviewer must be a project member")
            review_id = self.new_id()
            conn.execute(
                "INSERT INTO reviews(id, project_id, target_type, target_id, "
                "requester_id, reviewer_id, status, note, decision_comment, "
                "created_at, decided_at) VALUES (?, ?, ?, ?, ?, ?, 'requested', ?, '', ?, NULL)",
                (review_id, project["id"], target_type, target_id, actor_id,
                 reviewer_id, note, self.now_iso()),
            )
            self._activity(conn, actor_id, "review.requested",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type=target_type, target_id=target_id,
                           summary="requested review from " + reviewer["username"],
                           metadata={"review_id": review_id,
                                     "reviewer_id": reviewer_id})
            self._notify(conn, reviewer_id, actor_id, "review_requested",
                         "You were asked to review a " + target_type,
                         project_id=project["id"],
                         link="/projects/%s" % project["slug"])
            row = conn.execute("SELECT * FROM reviews WHERE id = ?",
                               (review_id,)).fetchone()
            return self._review_dict(conn, row)

    def list_reviews(self, actor_id: Optional[str], project_reference: str,
                     status: Optional[str] = None) -> Dict[str, Any]:
        if status is not None and status not in ("requested",) + REVIEW_DECISIONS:
            raise ValidationError("invalid review status filter")
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "viewer")
            clauses = ["project_id = ?"]
            params: List[Any] = [project["id"]]
            if status:
                clauses.append("status = ?")
                params.append(status)
            rows = conn.execute(
                "SELECT * FROM reviews WHERE " + " AND ".join(clauses) +
                " ORDER BY created_at DESC", params,
            ).fetchall()
            return {"project_id": project["id"],
                    "reviews": [self._review_dict(conn, r) for r in rows]}

    def get_review(self, actor_id: Optional[str], review_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM reviews WHERE id = ?",
                               (review_id,)).fetchone()
            if row is None:
                raise NotFoundError("review not found")
            self._require_project_role(conn, row["project_id"], actor_id, "viewer")
            return self._review_dict(conn, row)

    def decide_review(self, actor_id: Optional[str], review_id: str,
                      decision: str, comment: str = "") -> Dict[str, Any]:
        if decision not in REVIEW_DECISIONS:
            raise ValidationError("decision must be approved, changes_requested or rejected")
        comment = clean_text(comment, "comment", max_length=4000, allow_empty=True)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = conn.execute("SELECT * FROM reviews WHERE id = ?",
                               (review_id,)).fetchone()
            if row is None:
                raise NotFoundError("review not found")
            project = self._project_row(conn, row["project_id"])
            if project is None:
                raise NotFoundError("review not found")
            role = self._project_role(conn, project, actor["id"])
            if row["reviewer_id"] != actor["id"] and role not in ("admin", "owner"):
                raise ForbiddenError("only the assigned reviewer or a project manager can decide this review")
            if row["status"] != "requested":
                raise ConflictError("review has already been decided")
            now = self.now_iso()
            conn.execute(
                "UPDATE reviews SET status = ?, decision_comment = ?, decided_at = ? "
                "WHERE id = ?", (decision, comment, now, review_id),
            )
            self._activity(conn, actor["id"], "review.decided",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type=row["target_type"], target_id=row["target_id"],
                           summary="review decision: " + decision,
                           metadata={"review_id": review_id,
                                     "decision": decision})
            self._notify(conn, row["requester_id"], actor["id"], "review_decided",
                         "A review was " + decision,
                         project_id=project["id"],
                         link="/projects/%s" % project["slug"])
            updated = conn.execute("SELECT * FROM reviews WHERE id = ?",
                                   (review_id,)).fetchone()
            return self._review_dict(conn, updated)

    # ------------------------------------------------------------------
    # Notifications
    # ------------------------------------------------------------------
    def list_notifications(self, actor_id: Optional[str],
                           unread_only: bool = False,
                           limit: int = 50) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            clause = "user_id = ?"
            params: List[Any] = [actor["id"]]
            if unread_only:
                clause += " AND read_at IS NULL"
            rows = conn.execute(
                "SELECT * FROM notifications WHERE " + clause +
                " ORDER BY created_at DESC LIMIT ?", params + [limit],
            ).fetchall()
            unread = conn.execute(
                "SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? "
                "AND read_at IS NULL", (actor["id"],),
            ).fetchone()["n"]
            return {
                "notifications": [
                    {
                        "id": n["id"],
                        "kind": n["kind"],
                        "message": n["message"],
                        "link": n["link"],
                        "project_id": n["project_id"],
                        "actor": self._user_brief(conn, n["actor_id"]),
                        "read_at": n["read_at"],
                        "created_at": n["created_at"],
                    }
                    for n in rows
                ],
                "unread_count": unread,
            }

    def mark_notification_read(self, actor_id: Optional[str],
                               notification_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM notifications WHERE id = ? AND user_id = ?",
                (notification_id, actor["id"]),
            ).fetchone()
            if row is None:
                raise NotFoundError("notification not found")
            if row["read_at"] is None:
                conn.execute("UPDATE notifications SET read_at = ? WHERE id = ?",
                             (self.now_iso(), notification_id))
            return {"read": True, "notification_id": notification_id}

    def mark_all_notifications_read(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            cursor = conn.execute(
                "UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL",
                (self.now_iso(), actor["id"]),
            )
            return {"marked_read": cursor.rowcount}
