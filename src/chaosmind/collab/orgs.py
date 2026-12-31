"""Organizations, teams, memberships and invitation lifecycle."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
import uuid

from .errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from .plans import get_plan
from datetime import datetime, timezone
from .security import clean_text, generate_token, hash_token, slugify, validate_email, validate_slug


class OrgMixin:

    # ------------------------------------------------------------------
    # Invitation helpers
    # ------------------------------------------------------------------
    def _invitation_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        now = self.now_iso()
        status = "pending"
        if row["accepted_at"]:
            status = "accepted"
        elif row["revoked_at"]:
            status = "revoked"
        elif row["rejected_at"]:
            status = "rejected"
        elif row["expires_at"] <= now:
            status = "expired"
        return {
            "id": row["id"],
            "scope_type": row["scope_type"],
            "scope_id": row["scope_id"],
            "email": row["email"],
            "role": row["role"],
            "created_by": self._user_brief(conn, row["created_by"]),
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
            "accepted_at": row["accepted_at"],
            "accepted_by": row["accepted_by"],
            "revoked_at": row["revoked_at"],
            "rejected_at": row["rejected_at"],
            "status": status,
        }

    def _require_scope_admin(self, conn: Any, scope_type: str,
                             scope_id: str, actor_id: Optional[str]) -> Any:
        if scope_type == "organization":
            return self._require_org_role(conn, scope_id, actor_id, "admin")
        if scope_type == "team":
            team, _role = self._require_team_role(conn, scope_id, actor_id, "admin")
            return team
        if scope_type == "project":
            return self._require_project_role(conn, scope_id, actor_id, "admin")
        raise ValidationError("invalid invitation scope")

    def _scope_context(self, conn: Any, scope_type: str,
                       scope_id: str) -> Tuple[Optional[str], Optional[str]]:
        if scope_type == "organization":
            return None, scope_id
        if scope_type == "team":
            team = self._team_row(conn, scope_id)
            return None, team["org_id"] if team else None
        if scope_type == "project":
            project = self._project_row(conn, scope_id)
            return (project["id"] if project else None,
                    project["org_id"] if project else None)
        return None, None

    def _create_invitation(self, conn: Any, scope_type: str, scope_id: str,
                           email: str, role: str, created_by: str) -> Dict[str, Any]:
        email = validate_email(email)
        existing = conn.execute(
            "SELECT id FROM invitations WHERE scope_type = ? AND scope_id = ? "
            "AND email = ? COLLATE NOCASE AND accepted_at IS NULL "
            "AND revoked_at IS NULL AND rejected_at IS NULL AND expires_at > ?",
            (scope_type, scope_id, email, self.now_iso()),
        ).fetchone()
        if existing is not None:
            raise ConflictError("a pending invitation already exists for this email")
        raw_token = generate_token()
        invitation_id = self.new_id()
        created = self.now_iso()
        expires = self.iso_after(self.invitation_ttl_seconds)
        conn.execute(
            "INSERT INTO invitations(id, scope_type, scope_id, email, role, "
            "token_hash, created_by, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (invitation_id, scope_type, scope_id, email, role,
             hash_token(raw_token), created_by, created, expires),
        )
        user = conn.execute(
            "SELECT id FROM users WHERE email = ? COLLATE NOCASE", (email,)
        ).fetchone()
        project_id, org_id = self._scope_context(conn, scope_type, scope_id)
        if user is not None:
            self._notify(
                conn, user["id"], created_by, "invitation",
                "You were invited to join a %s as %s" % (scope_type, role),
                project_id=project_id,
                link="/invitations",
            )
        row = conn.execute("SELECT * FROM invitations WHERE id = ?",
                           (invitation_id,)).fetchone()
        result = self._invitation_dict(conn, row)
        result["token"] = raw_token
        return result

    # ------------------------------------------------------------------
    # Organizations
    # ------------------------------------------------------------------
    def _org_detail(self, conn: Any, org: Any, actor_id: Optional[str]) -> Dict[str, Any]:
        role = self._org_role(conn, org["id"], actor_id)
        members = conn.execute(
            "SELECT om.*, u.username, u.display_name FROM organization_members om "
            "JOIN users u ON u.id = om.user_id WHERE om.org_id = ? "
            "ORDER BY om.joined_at ASC",
            (org["id"],),
        ).fetchall()
        teams = conn.execute(
            "SELECT id, slug, name, description, owner_id, created_at, updated_at "
            "FROM teams WHERE org_id = ? ORDER BY created_at ASC",
            (org["id"],),
        ).fetchall()
        return {
            "id": org["id"],
            "slug": org["slug"],
            "name": org["name"],
            "description": org["description"],
            "owner": self._user_brief(conn, org["owner_id"]),
            "role": role,
            "created_at": org["created_at"],
            "updated_at": org["updated_at"],
            "members": [
                {
                    "user": {"id": m["user_id"], "username": m["username"],
                             "display_name": m["display_name"]},
                    "role": m["role"],
                    "joined_at": m["joined_at"],
                }
                for m in members
            ],
            "teams": [
                {
                    "id": t["id"], "slug": t["slug"], "name": t["name"],
                    "description": t["description"],
                    "owner": self._user_brief(conn, t["owner_id"]),
                    "created_at": t["created_at"], "updated_at": t["updated_at"],
                }
                for t in teams
            ],
        }

    def create_organization(self, actor_id: Optional[str], name: str,
                            slug: Optional[str] = None,
                            description: str = "") -> Dict[str, Any]:
        name = clean_text(name, "name", max_length=100)
        if len(name) < 2:
            raise ValidationError("organization name is too short")
        description = clean_text(description, "description", max_length=1000,
                                 allow_empty=True)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            if slug is not None:
                slug = validate_slug(slug)
                if self._org_row(conn, slug) is not None:
                    raise ConflictError("organization slug is already in use")
            else:
                slug = self._unique_slug(conn, "organizations", slugify(name, "org"))
            org_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO organizations(id, slug, name, description, owner_id, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (org_id, slug, name, description, actor["id"], now, now),
            )
            conn.execute(
                "INSERT INTO organization_members(org_id, user_id, role, joined_at) "
                "VALUES (?, ?, 'owner', ?)",
                (org_id, actor["id"], now),
            )
            self._activity(conn, actor["id"], "organization.created", org_id=org_id,
                           target_type="organization", target_id=org_id,
                           summary="created organization " + name)
            org = self._org_row(conn, org_id)
            return self._org_detail(conn, org, actor["id"])

    def update_organization(self, actor_id: Optional[str], org_reference: str,
                            name: Optional[str] = None,
                            description: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "admin")
            updates: List[str] = []
            params: List[Any] = []
            if name is not None:
                clean = clean_text(name, "name", max_length=100)
                if len(clean) < 2:
                    raise ValidationError("organization name is too short")
                updates.append("name = ?")
                params.append(clean)
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(description, "description",
                                         max_length=1000, allow_empty=True))
            if not updates:
                raise ValidationError("no organization fields supplied")
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(org["id"])
            conn.execute("UPDATE organizations SET " + ", ".join(updates) +
                         " WHERE id = ?", params)
            self._activity(conn, actor_id, "organization.updated", org_id=org["id"],
                           target_type="organization", target_id=org["id"],
                           summary="updated organization")
            return self._org_detail(conn, self._org_row(conn, org["id"]), actor_id)

    def get_organization(self, actor_id: Optional[str],
                         org_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "viewer")
            return self._org_detail(conn, org, actor_id)

    def list_organizations(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            rows = conn.execute(
                "SELECT o.*, om.role AS member_role FROM organizations o "
                "JOIN organization_members om ON om.org_id = o.id "
                "WHERE om.user_id = ? ORDER BY o.created_at ASC",
                (actor["id"],),
            ).fetchall()
            return {"organizations": [
                {
                    "id": o["id"], "slug": o["slug"], "name": o["name"],
                    "description": o["description"], "role": o["member_role"],
                    "owner": self._user_brief(conn, o["owner_id"]),
                    "created_at": o["created_at"], "updated_at": o["updated_at"],
                }
                for o in rows
            ]}


    def get_usage(self, actor_id: Optional[str]) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        month_start = now.replace(day=1, hour=0, minute=0, second=0,
                                 microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
        period = now.strftime("%Y-%m")
        plan = get_plan(self.db)
        limits = (plan.get("limits") or {}) if isinstance(plan, dict) else {}
        max_seats = limits.get("max_seats", limits.get("seats", 5))
        max_operations = limits.get("max_operations_per_month",
                                    limits.get("operations_per_month", 100))
        orgs_usage = []
        total_seats = 0
        total_operations = 0
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            rows = conn.execute(
                "SELECT o.id, o.slug, o.name, om.role FROM organizations o "
                "JOIN organization_members om ON om.org_id = o.id "
                "WHERE om.user_id = ? AND om.role IN ('owner', 'admin') "
                "ORDER BY o.created_at ASC",
                (actor["id"],),
            ).fetchall()
            for org in rows:
                seats_used = conn.execute(
                    "SELECT COUNT(*) FROM organization_members WHERE org_id = ?",
                    (org["id"],)).fetchone()[0]
                ops_used = conn.execute(
                    "SELECT COUNT(*) FROM workflow_executions we "
                    "JOIN projects p ON p.id = we.project_id "
                    "WHERE p.org_id = ? AND we.created_at >= ?",
                    (org["id"], month_start),
                ).fetchone()[0]
                self._ensure_subscriptions_table(conn)
                sub = conn.execute(
                    "SELECT status, test_mode FROM organization_subscriptions "
                    "WHERE org_id = ? ORDER BY created_at DESC LIMIT 1",
                    (org["id"],),
                ).fetchone()
                sub_status = sub["status"] if sub is not None else None
                sub_test_mode = bool(sub["test_mode"]) if sub is not None else False
                total_seats += int(seats_used)
                total_operations += int(ops_used)
                org_has_sub = (sub_status == "test_mode_active" and bool(sub_test_mode))
                org_seats_warning = bool(
                    org_has_sub and max_seats and int(seats_used) / int(max_seats) >= 0.8)
                org_ops_warning = bool(
                    org_has_sub and max_operations and int(ops_used) / int(max_operations) >= 0.8)
                org_warnings = []
                if org_seats_warning:
                    org_warnings.append("close to your seat limit")
                if org_ops_warning:
                    org_warnings.append("close to your monthly operation limit")
                orgs_usage.append({
                    "id": org["id"], "slug": org["slug"], "name": org["name"],
                    "role": org["role"],
                    "seats_used": int(seats_used),
                    "seats_limit": int(max_seats) if max_seats is not None else None,
                    "operations_used": int(ops_used),
                    "operations_limit": int(max_operations) if max_operations is not None else None,
                    "period": period,
                    "subscription_status": sub_status,
                    "test_mode": sub_test_mode,
                    "seats_warning": org_seats_warning,
                    "operations_warning": org_ops_warning,
                    "warnings": org_warnings,
                })
            # personal projects usage when no organization
            if not orgs_usage:
                ops_used = conn.execute(
                    "SELECT COUNT(*) FROM workflow_executions we "
                    "JOIN projects p ON p.id = we.project_id "
                    "WHERE p.org_id IS NULL AND p.owner_id = ? "
                    "AND we.created_at >= ?",
                    (actor["id"], month_start),
                ).fetchone()[0]
                total_operations += int(ops_used)
        if not orgs_usage:
            orgs_usage.append({
                "id": None, "slug": None, "name": None, "role": "owner",
                "seats_used": 0,
                "seats_limit": int(max_seats) if max_seats is not None else None,
                "operations_used": int(total_operations),
                "operations_limit": int(max_operations) if max_operations is not None else None,
                "period": period,
                "subscription_status": None,
                "test_mode": False,
                "seats_warning": False,
                "operations_warning": False,
                "warnings": [],
            })
            total_seats = 0
        top_status = None
        top_test_mode = False
        for org_usage in orgs_usage:
            if org_usage.get("subscription_status") == "test_mode_active":
                top_status = org_usage.get("subscription_status")
                top_test_mode = org_usage.get("test_mode", False)
                break
        if top_status is None and orgs_usage:
            top_status = orgs_usage[0].get("subscription_status")
            top_test_mode = orgs_usage[0].get("test_mode", False)
        has_sub = (top_status == "test_mode_active" and bool(top_test_mode))
        seats_warning = bool(has_sub and max_seats and
                             int(total_seats) / int(max_seats) >= 0.8)
        operations_warning = bool(has_sub and max_operations and
                                  int(total_operations) / int(max_operations) >= 0.8)
        warnings = []
        if seats_warning:
            warnings.append("close to your seat limit")
        if operations_warning:
            warnings.append("close to your monthly operation limit")
        return {
            "seats_used": int(total_seats),
            "seats_limit": int(max_seats) if max_seats is not None else None,
            "operations_used": int(total_operations),
            "operations_limit": int(max_operations) if max_operations is not None else None,
            "period": period,
            "subscription_status": top_status,
            "test_mode": top_test_mode,
            "organizations": orgs_usage,
            "seats_warning": seats_warning,
            "operations_warning": operations_warning,
            "warnings": warnings,
            "seat_warning": seats_warning,
            "operation_warning": operations_warning,
            "usage_warnings": list(warnings),
        }


    def _ensure_subscriptions_table(self, conn) -> None:
        conn.execute("""CREATE TABLE IF NOT EXISTS organization_subscriptions (
            id TEXT PRIMARY KEY,
            org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            plan_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('test_mode_active', 'cancelled')),
            test_mode INTEGER NOT NULL DEFAULT 1,
            price_amount REAL NOT NULL,
            currency TEXT NOT NULL,
            started_at TEXT NOT NULL,
            cancelled_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_org_subscriptions_org ON organization_subscriptions(org_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_org_subscriptions_status ON organization_subscriptions(status)")

    def _resolve_subscription_org(self, conn, org_reference, actor_id):
        if actor_id:
            return self._require_org_role(conn, org_reference, actor_id, "admin")
        org = self._org_row(conn, org_reference)
        if org is None:
            raise NotFoundError("organization not found")
        org_dict = dict(org)
        org_dict["_role"] = "owner"
        return org_dict

    def _subscription_to_dict(self, row) -> Dict[str, Any]:
        if row is None:
            return None
        data = dict(row)
        data["test_mode"] = bool(data.get("test_mode"))
        return data

    def activate_subscription(self, actor_id, org_reference, test_mode: bool = False,
                              plan_id: Optional[str] = None) -> Dict[str, Any]:
        if not test_mode:
            raise ValidationError("subscription activation requires --test-mode")
        now = self.now_iso()
        with self.db.transaction() as conn:
            self._ensure_subscriptions_table(conn)
            org = self._resolve_subscription_org(conn, org_reference, actor_id)
            existing = conn.execute(
                "SELECT * FROM organization_subscriptions "
                "WHERE org_id = ? AND status = 'test_mode_active'",
                (org["id"],),
            ).fetchone()
            if existing is not None:
                raise ConflictError(
                    "organization already has an active test-mode subscription")
            if plan_id is None:
                plan = get_plan(self.db)
            else:
                try:
                    plan = get_plan(self.db, plan_id)
                except ValidationError:
                    raise ValidationError("unknown plan: %s" % plan_id)
            sub_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO organization_subscriptions "
                "(id, org_id, plan_id, status, test_mode, price_amount, currency, "
                "started_at, cancelled_at, created_at, updated_at) "
                "VALUES (?, ?, ?, 'test_mode_active', 1, ?, ?, ?, NULL, ?, ?)",
                (sub_id, org["id"], plan.get("id"), float(plan.get("price_amount")),
                 plan.get("currency"), now, now, now),
            )
            row = conn.execute(
                "SELECT * FROM organization_subscriptions WHERE id = ?", (sub_id,)).fetchone()
            self._activity(conn, actor_id, "subscription.activated",
                           org_id=org["id"], target_type="subscription",
                           target_id=sub_id, summary="activated test-mode subscription")
            return self._subscription_to_dict(row)

    def cancel_subscription(self, actor_id, org_reference) -> Dict[str, Any]:
        now = self.now_iso()
        with self.db.transaction() as conn:
            self._ensure_subscriptions_table(conn)
            org = self._resolve_subscription_org(conn, org_reference, actor_id)
            row = conn.execute(
                "SELECT * FROM organization_subscriptions "
                "WHERE org_id = ? AND status = 'test_mode_active'",
                (org["id"],),
            ).fetchone()
            if row is None:
                raise NotFoundError("no active test-mode subscription for this organization")
            conn.execute(
                "UPDATE organization_subscriptions SET status = 'cancelled', "
                "cancelled_at = ?, updated_at = ? WHERE id = ?",
                (now, now, row["id"]),
            )
            updated = conn.execute(
                "SELECT * FROM organization_subscriptions WHERE id = ?",
                (row["id"],)).fetchone()
            self._activity(conn, actor_id, "subscription.cancelled",
                           org_id=org["id"], target_type="subscription",
                           target_id=row["id"], summary="cancelled test-mode subscription")
            return self._subscription_to_dict(updated)

    def get_subscription(self, actor_id, org_reference) -> Optional[Dict[str, Any]]:
        with self.db.transaction() as conn:
            self._ensure_subscriptions_table(conn)
            if actor_id:
                org = self._require_org_role(conn, org_reference, actor_id, "viewer")
            else:
                org = self._org_row(conn, org_reference)
                if org is None:
                    raise NotFoundError("organization not found")
            row = conn.execute(
                "SELECT * FROM organization_subscriptions WHERE org_id = ? "
                "ORDER BY created_at DESC LIMIT 1",
                (org["id"],),
            ).fetchone()
            return self._subscription_to_dict(row)

    def list_subscriptions(self, actor_id=None) -> List[Dict[str, Any]]:
        with self.db.transaction() as conn:
            self._ensure_subscriptions_table(conn)
            if actor_id:
                rows = conn.execute(
                    "SELECT s.* FROM organization_subscriptions s "
                    "JOIN organization_members om ON om.org_id = s.org_id "
                    "WHERE om.user_id = ? ORDER BY s.created_at DESC",
                    (actor_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM organization_subscriptions ORDER BY created_at DESC",
                ).fetchall()
            return [self._subscription_to_dict(r) for r in rows]

    # aliases for callers
    activate_org_subscription = activate_subscription
    cancel_org_subscription = cancel_subscription
    get_org_subscription = get_subscription
    list_org_subscriptions = list_subscriptions

    def invite_org_member(self, actor_id: Optional[str], org_reference: str,
                          email: str, role: str = "viewer") -> Dict[str, Any]:
        if role not in ("admin", "contributor", "viewer"):
            raise ValidationError("role must be admin, contributor or viewer")
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "admin")
            if role == "admin" and org["_role"] != "owner":
                raise ForbiddenError("only the organization owner can invite administrators")
            member = conn.execute(
                "SELECT om.user_id FROM organization_members om JOIN users u "
                "ON u.id = om.user_id WHERE om.org_id = ? AND u.email = ? COLLATE NOCASE",
                (org["id"], email.strip().lower() if isinstance(email, str) else ""),
            ).fetchone()
            if member is not None:
                raise ConflictError("this user is already an organization member")
            result = self._create_invitation(conn, "organization", org["id"],
                                             email, role, actor_id)
            self._activity(conn, actor_id, "organization.invitation_created",
                           org_id=org["id"], target_type="invitation",
                           target_id=result["id"],
                           summary="created organization invitation for role " + role)
            return result

    def list_org_invitations(self, actor_id: Optional[str],
                             org_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "admin")
            rows = conn.execute(
                "SELECT * FROM invitations WHERE scope_type = 'organization' "
                "AND scope_id = ? ORDER BY created_at DESC",
                (org["id"],),
            ).fetchall()
            return {"invitations": [self._invitation_dict(conn, r) for r in rows]}

    def change_org_member_role(self, actor_id: Optional[str], org_reference: str,
                               user_id: str, role: str) -> Dict[str, Any]:
        if role not in ("admin", "contributor", "viewer"):
            raise ValidationError("role must be admin, contributor or viewer")
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "admin")
            actor_role = org["_role"]
            target = conn.execute(
                "SELECT om.*, u.username FROM organization_members om "
                "JOIN users u ON u.id = om.user_id WHERE om.org_id = ? AND om.user_id = ?",
                (org["id"], user_id),
            ).fetchone()
            if target is None:
                raise NotFoundError("organization member not found")
            if target["role"] == "owner":
                raise ForbiddenError("organization ownership cannot be changed through role updates")
            if target["user_id"] == actor_id:
                raise ValidationError("you cannot change your own organization role")
            if actor_role == "admin" and (target["role"] == "admin" or role == "admin"):
                raise ForbiddenError("only the organization owner can manage administrators")
            conn.execute(
                "UPDATE organization_members SET role = ? WHERE org_id = ? AND user_id = ?",
                (role, org["id"], user_id),
            )
            self._activity(conn, actor_id, "organization.member_role_changed",
                           org_id=org["id"], target_type="user", target_id=user_id,
                           summary="changed role of " + target["username"] + " to " + role,
                           metadata={"old_role": target["role"], "new_role": role})
            self._notify(conn, user_id, actor_id, "organization",
                         "Your organization role was changed to " + role,
                         link="/organizations/" + org["slug"])
            return {"user_id": user_id, "role": role, "organization_id": org["id"]}

    def remove_org_member(self, actor_id: Optional[str], org_reference: str,
                          user_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "admin")
            actor_role = org["_role"]
            target = conn.execute(
                "SELECT om.*, u.username FROM organization_members om "
                "JOIN users u ON u.id = om.user_id WHERE om.org_id = ? AND om.user_id = ?",
                (org["id"], user_id),
            ).fetchone()
            if target is None:
                raise NotFoundError("organization member not found")
            if target["role"] == "owner":
                raise ForbiddenError("the organization owner cannot be removed")
            if actor_role == "admin" and target["role"] == "admin":
                raise ForbiddenError("only the organization owner can remove administrators")
            owned_projects = conn.execute(
                "SELECT COUNT(*) AS n FROM projects WHERE org_id = ? AND owner_id = ?",
                (org["id"], user_id),
            ).fetchone()["n"]
            if owned_projects:
                raise ConflictError(
                    "member owns projects in this organization; transfer project ownership first")
            owned_teams = conn.execute(
                "SELECT COUNT(*) AS n FROM teams WHERE org_id = ? AND owner_id = ?",
                (org["id"], user_id),
            ).fetchone()["n"]
            if owned_teams:
                raise ConflictError(
                    "member owns teams in this organization; transfer team ownership first")
            conn.execute(
                "DELETE FROM team_members WHERE user_id = ? AND team_id IN "
                "(SELECT id FROM teams WHERE org_id = ?)",
                (user_id, org["id"]),
            )
            conn.execute(
                "DELETE FROM project_members WHERE user_id = ? AND project_id IN "
                "(SELECT id FROM projects WHERE org_id = ?)",
                (user_id, org["id"]),
            )
            conn.execute(
                "DELETE FROM organization_members WHERE org_id = ? AND user_id = ?",
                (org["id"], user_id),
            )
            self._activity(conn, actor_id, "organization.member_removed",
                           org_id=org["id"], target_type="user", target_id=user_id,
                           summary="removed member " + target["username"])
            self._notify(conn, user_id, actor_id, "organization",
                         "You were removed from an organization")
            return {"removed": True, "user_id": user_id, "organization_id": org["id"]}

    def transfer_org_ownership(self, actor_id: Optional[str], org_reference: str,
                               new_owner_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "owner")
            target = conn.execute(
                "SELECT om.*, u.username FROM organization_members om "
                "JOIN users u ON u.id = om.user_id WHERE om.org_id = ? AND om.user_id = ?",
                (org["id"], new_owner_id),
            ).fetchone()
            if target is None:
                raise NotFoundError("new owner must be an organization member")
            if new_owner_id == actor_id:
                raise ValidationError("you already own this organization")
            now = self.now_iso()
            conn.execute(
                "UPDATE organization_members SET role = 'owner' WHERE org_id = ? AND user_id = ?",
                (org["id"], new_owner_id),
            )
            conn.execute(
                "UPDATE organization_members SET role = 'admin' WHERE org_id = ? AND user_id = ?",
                (org["id"], actor_id),
            )
            conn.execute(
                "UPDATE organizations SET owner_id = ?, updated_at = ? WHERE id = ?",
                (new_owner_id, now, org["id"]),
            )
            self._activity(conn, actor_id, "organization.ownership_transferred",
                           org_id=org["id"], target_type="user", target_id=new_owner_id,
                           summary="transferred ownership to " + target["username"])
            self._notify(conn, new_owner_id, actor_id, "organization",
                         "You became the owner of an organization",
                         link="/organizations/" + org["slug"])
            return self._org_detail(conn, self._org_row(conn, org["id"]), actor_id)

    # ------------------------------------------------------------------
    # Teams
    # ------------------------------------------------------------------
    def _team_detail(self, conn: Any, team: Any, actor_id: Optional[str]) -> Dict[str, Any]:
        members = conn.execute(
            "SELECT tm.*, u.username, u.display_name FROM team_members tm "
            "JOIN users u ON u.id = tm.user_id WHERE tm.team_id = ? "
            "ORDER BY tm.joined_at ASC",
            (team["id"],),
        ).fetchall()
        return {
            "id": team["id"],
            "org_id": team["org_id"],
            "slug": team["slug"],
            "name": team["name"],
            "description": team["description"],
            "owner": self._user_brief(conn, team["owner_id"]),
            "created_at": team["created_at"],
            "updated_at": team["updated_at"],
            "members": [
                {
                    "user": {"id": m["user_id"], "username": m["username"],
                             "display_name": m["display_name"]},
                    "role": m["role"],
                    "joined_at": m["joined_at"],
                }
                for m in members
            ],
        }

    def create_team(self, actor_id: Optional[str], org_reference: str,
                    name: str, slug: Optional[str] = None,
                    description: str = "") -> Dict[str, Any]:
        name = clean_text(name, "name", max_length=100)
        description = clean_text(description, "description", max_length=1000,
                                 allow_empty=True)
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "admin")
            if slug is not None:
                slug = validate_slug(slug)
                existing = conn.execute(
                    "SELECT 1 FROM teams WHERE org_id = ? AND slug = ? COLLATE NOCASE",
                    (org["id"], slug),
                ).fetchone()
                if existing is not None:
                    raise ConflictError("team slug is already in use in this organization")
            else:
                slug = self._unique_slug(conn, "teams", slugify(name, "team"),
                                         scope_column="org_id", scope_value=org["id"])
            team_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO teams(id, org_id, slug, name, description, owner_id, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (team_id, org["id"], slug, name, description, actor_id, now, now),
            )
            conn.execute(
                "INSERT INTO team_members(team_id, user_id, role, joined_at) "
                "VALUES (?, ?, 'owner', ?)",
                (team_id, actor_id, now),
            )
            self._activity(conn, actor_id, "team.created", org_id=org["id"],
                           target_type="team", target_id=team_id,
                           summary="created team " + name)
            return self._team_detail(conn, self._team_row(conn, team_id), actor_id)

    def list_teams(self, actor_id: Optional[str], org_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM teams WHERE org_id = ? ORDER BY created_at ASC",
                (org["id"],),
            ).fetchall()
            items = []
            for team in rows:
                team_role = self._team_role(conn, team["id"], actor_id)
                items.append({
                    "id": team["id"], "org_id": team["org_id"],
                    "slug": team["slug"], "name": team["name"],
                    "description": team["description"],
                    "owner": self._user_brief(conn, team["owner_id"]),
                    "role": team_role,
                    "created_at": team["created_at"],
                    "updated_at": team["updated_at"],
                })
            return {"teams": items}

    def get_team(self, actor_id: Optional[str], team_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            team, role = self._require_team_role(conn, team_id, actor_id, "viewer")
            detail = self._team_detail(conn, team, actor_id)
            detail["role"] = role
            return detail

    def update_team(self, actor_id: Optional[str], team_id: str,
                    name: Optional[str] = None,
                    description: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            team, _role = self._require_team_role(conn, team_id, actor_id, "admin")
            updates: List[str] = []
            params: List[Any] = []
            if name is not None:
                updates.append("name = ?")
                params.append(clean_text(name, "name", max_length=100))
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(description, "description", max_length=1000,
                                         allow_empty=True))
            if not updates:
                raise ValidationError("no team fields supplied")
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(team["id"])
            conn.execute("UPDATE teams SET " + ", ".join(updates) + " WHERE id = ?",
                         params)
            self._activity(conn, actor_id, "team.updated", org_id=team["org_id"],
                           target_type="team", target_id=team["id"],
                           summary="updated team")
            return self._team_detail(conn, self._team_row(conn, team["id"]), actor_id)

    def invite_team_member(self, actor_id: Optional[str], team_id: str,
                           email: str, role: str = "contributor") -> Dict[str, Any]:
        if role not in ("admin", "contributor", "viewer"):
            raise ValidationError("role must be admin, contributor or viewer")
        with self.db.transaction() as conn:
            team, effective = self._require_team_role(conn, team_id, actor_id, "admin")
            if role == "admin" and effective != "owner" and not (
                    self._org_role(conn, team["org_id"], actor_id) in ("owner", "admin")):
                raise ForbiddenError("only a team or organization owner/admin can invite administrators")
            member = conn.execute(
                "SELECT tm.user_id FROM team_members tm JOIN users u ON u.id = tm.user_id "
                "WHERE tm.team_id = ? AND u.email = ? COLLATE NOCASE",
                (team["id"], email.strip().lower() if isinstance(email, str) else ""),
            ).fetchone()
            if member is not None:
                raise ConflictError("this user is already a team member")
            result = self._create_invitation(conn, "team", team["id"], email, role, actor_id)
            self._activity(conn, actor_id, "team.invitation_created",
                           org_id=team["org_id"], target_type="invitation",
                           target_id=result["id"],
                           summary="created team invitation for role " + role)
            return result

    def list_team_invitations(self, actor_id: Optional[str],
                              team_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            team, _role = self._require_team_role(conn, team_id, actor_id, "admin")
            rows = conn.execute(
                "SELECT * FROM invitations WHERE scope_type = 'team' AND scope_id = ? "
                "ORDER BY created_at DESC",
                (team["id"],),
            ).fetchall()
            return {"invitations": [self._invitation_dict(conn, r) for r in rows]}

    def change_team_member_role(self, actor_id: Optional[str], team_id: str,
                                user_id: str, role: str) -> Dict[str, Any]:
        if role not in ("admin", "contributor", "viewer"):
            raise ValidationError("role must be admin, contributor or viewer")
        with self.db.transaction() as conn:
            team, effective = self._require_team_role(conn, team_id, actor_id, "admin")
            target = conn.execute(
                "SELECT tm.*, u.username FROM team_members tm JOIN users u "
                "ON u.id = tm.user_id WHERE tm.team_id = ? AND tm.user_id = ?",
                (team["id"], user_id),
            ).fetchone()
            if target is None:
                raise NotFoundError("team member not found")
            if target["role"] == "owner":
                raise ForbiddenError("team ownership cannot be changed through role updates")
            if target["user_id"] == actor_id:
                raise ValidationError("you cannot change your own team role")
            if effective != "owner" and (target["role"] == "admin" or role == "admin"):
                raise ForbiddenError("only a team or organization owner/admin can manage team administrators")
            conn.execute(
                "UPDATE team_members SET role = ? WHERE team_id = ? AND user_id = ?",
                (role, team["id"], user_id),
            )
            self._activity(conn, actor_id, "team.member_role_changed",
                           org_id=team["org_id"], target_type="user", target_id=user_id,
                           summary="changed team role of " + target["username"] + " to " + role,
                           metadata={"old_role": target["role"], "new_role": role})
            self._notify(conn, user_id, actor_id, "team",
                         "Your team role was changed to " + role)
            return {"user_id": user_id, "role": role, "team_id": team["id"]}

    def remove_team_member(self, actor_id: Optional[str], team_id: str,
                           user_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            team, effective = self._require_team_role(conn, team_id, actor_id, "admin")
            target = conn.execute(
                "SELECT tm.*, u.username FROM team_members tm JOIN users u "
                "ON u.id = tm.user_id WHERE tm.team_id = ? AND tm.user_id = ?",
                (team["id"], user_id),
            ).fetchone()
            if target is None:
                raise NotFoundError("team member not found")
            if target["role"] == "owner":
                raise ForbiddenError("the team owner cannot be removed; transfer ownership first")
            if effective != "owner" and target["role"] == "admin":
                raise ForbiddenError("only a team or organization owner/admin can remove team administrators")
            conn.execute("DELETE FROM team_members WHERE team_id = ? AND user_id = ?",
                         (team["id"], user_id))
            self._activity(conn, actor_id, "team.member_removed",
                           org_id=team["org_id"], target_type="user", target_id=user_id,
                           summary="removed team member " + target["username"])
            self._notify(conn, user_id, actor_id, "team", "You were removed from a team")
            return {"removed": True, "user_id": user_id, "team_id": team["id"]}

    def transfer_team_ownership(self, actor_id: Optional[str], team_id: str,
                                new_owner_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            team = self._team_row(conn, team_id)
            if team is None:
                raise NotFoundError("team not found")
            org_role = self._org_role(conn, team["org_id"], actor["id"])
            team_role = self._team_role(conn, team["id"], actor["id"])
            if team_role != "owner" and org_role not in ("owner", "admin"):
                raise ForbiddenError("only the team owner or an organization admin can transfer ownership")
            target = conn.execute(
                "SELECT tm.*, u.username FROM team_members tm JOIN users u "
                "ON u.id = tm.user_id WHERE tm.team_id = ? AND tm.user_id = ?",
                (team["id"], new_owner_id),
            ).fetchone()
            if target is None:
                raise NotFoundError("new owner must be a team member")
            if new_owner_id == team["owner_id"]:
                raise ValidationError("this user already owns the team")
            now = self.now_iso()
            conn.execute(
                "UPDATE team_members SET role = 'owner' WHERE team_id = ? AND user_id = ?",
                (team["id"], new_owner_id),
            )
            conn.execute(
                "UPDATE team_members SET role = 'admin' WHERE team_id = ? AND user_id = ?",
                (team["id"], team["owner_id"]),
            )
            conn.execute(
                "UPDATE teams SET owner_id = ?, updated_at = ? WHERE id = ?",
                (new_owner_id, now, team["id"]),
            )
            self._activity(conn, actor_id, "team.ownership_transferred",
                           org_id=team["org_id"], target_type="user",
                           target_id=new_owner_id,
                           summary="transferred team ownership to " + target["username"])
            self._notify(conn, new_owner_id, actor_id, "team",
                         "You became the owner of a team")
            return self._team_detail(conn, self._team_row(conn, team["id"]), actor_id)

    # ------------------------------------------------------------------
    # Invitation acceptance, rejection, revocation, listing
    # ------------------------------------------------------------------
    def accept_invitation(self, actor_id: Optional[str], token: str) -> Dict[str, Any]:
        if not isinstance(token, str) or not token:
            raise ValidationError("invitation token is required")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            inv = conn.execute(
                "SELECT * FROM invitations WHERE token_hash = ?",
                (hash_token(token),),
            ).fetchone()
            if inv is None:
                raise NotFoundError("invitation not found")
            if inv["email"].lower() != actor["email"].lower():
                raise ForbiddenError("this invitation is for a different account")
            if inv["accepted_at"] or inv["revoked_at"] or inv["rejected_at"]:
                raise ConflictError("invitation is no longer valid")
            if inv["expires_at"] <= self.now_iso():
                raise ValidationError("invitation has expired")
            now = self.now_iso()
            scope_type = inv["scope_type"]
            scope_id = inv["scope_id"]
            project_id, org_id = self._scope_context(conn, scope_type, scope_id)
            if scope_type == "organization":
                org = self._org_row(conn, scope_id)
                if org is None:
                    raise NotFoundError("organization not found")
                existing = conn.execute(
                    "SELECT 1 FROM organization_members WHERE org_id = ? AND user_id = ?",
                    (org["id"], actor["id"]),
                ).fetchone()
                if existing is not None:
                    raise ConflictError("already a member of this organization")
                plan = get_plan(self.db)
                limit = (plan.get("limits") or {}).get("max_seats")
                if limit is not None:
                    used = conn.execute(
                        "SELECT COUNT(*) FROM organization_members WHERE org_id = ?",
                        (org["id"],)).fetchone()[0]
                    if int(used) >= int(limit):
                        raise ValidationError(
                            "organization seat limit reached for this plan (%d); "
                            "raise it with inqoris plan set --max-seats N"
                            % int(limit))
                conn.execute(
                    "INSERT INTO organization_members(org_id, user_id, role, joined_at) "
                    "VALUES (?, ?, ?, ?)",
                    (org["id"], actor["id"], inv["role"], now),
                )
                self._activity(conn, actor["id"], "organization.member_joined",
                               org_id=org["id"], target_type="user",
                               target_id=actor["id"],
                               summary=actor["username"] + " joined the organization as " + inv["role"])
            elif scope_type == "team":
                team = self._team_row(conn, scope_id)
                if team is None:
                    raise NotFoundError("team not found")
                existing = conn.execute(
                    "SELECT 1 FROM team_members WHERE team_id = ? AND user_id = ?",
                    (team["id"], actor["id"]),
                ).fetchone()
                if existing is not None:
                    raise ConflictError("already a member of this team")
                if self._org_role(conn, team["org_id"], actor["id"]) is None:
                    plan = get_plan(self.db)
                    limit = (plan.get("limits") or {}).get("max_seats")
                    if limit is not None:
                        used = conn.execute(
                            "SELECT COUNT(*) FROM organization_members WHERE org_id = ?",
                            (team["org_id"],)).fetchone()[0]
                        if int(used) >= int(limit):
                            raise ValidationError(
                                "organization seat limit reached for this plan (%d); "
                                "raise it with inqoris plan set --max-seats N"
                                % int(limit))
                    conn.execute(
                        "INSERT INTO organization_members(org_id, user_id, role, joined_at) "
                        "VALUES (?, ?, 'viewer', ?)",
                        (team["org_id"], actor["id"], now),
                    )
                    self._activity(conn, actor["id"], "organization.member_joined",
                                   org_id=team["org_id"], target_type="user",
                                   target_id=actor["id"],
                                   summary=actor["username"] + " joined the organization as viewer")
                conn.execute(
                    "INSERT INTO team_members(team_id, user_id, role, joined_at) "
                    "VALUES (?, ?, ?, ?)",
                    (team["id"], actor["id"], inv["role"], now),
                )
                self._activity(conn, actor["id"], "team.member_joined",
                               org_id=team["org_id"], target_type="team",
                               target_id=team["id"],
                               summary=actor["username"] + " joined team " + team["name"])
            else:  # project
                project = self._project_row(conn, scope_id)
                if project is None:
                    raise NotFoundError("project not found")
                existing = conn.execute(
                    "SELECT 1 FROM project_members WHERE project_id = ? AND user_id = ?",
                    (project["id"], actor["id"]),
                ).fetchone()
                if existing is not None:
                    raise ConflictError("already a member of this project")
                conn.execute(
                    "INSERT INTO project_members(project_id, user_id, role, added_by, joined_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (project["id"], actor["id"], inv["role"], inv["created_by"], now),
                )
                self._activity(conn, actor["id"], "project.member_added",
                               project_id=project["id"], org_id=project["org_id"],
                               target_type="user", target_id=actor["id"],
                               summary=actor["username"] + " joined the project as " + inv["role"])
            conn.execute(
                "UPDATE invitations SET accepted_at = ?, accepted_by = ? WHERE id = ?",
                (now, actor["id"], inv["id"]),
            )
            self._activity(conn, actor["id"], "invitation.accepted",
                           project_id=project_id, org_id=org_id,
                           target_type="invitation", target_id=inv["id"],
                           summary="accepted " + scope_type + " invitation")
            self._notify(
                conn, inv["created_by"], actor["id"], "invitation_accepted",
                actor["username"] + " accepted your " + scope_type + " invitation",
                project_id=project_id,
                link=("/projects/" + scope_id) if scope_type == "project" else "/invitations",
            )
            return {
                "accepted": True,
                "scope_type": scope_type,
                "scope_id": scope_id,
                "role": inv["role"],
                "project_id": project_id,
                "organization_id": org_id,
            }

    def reject_invitation(self, actor_id: Optional[str], token: str) -> Dict[str, Any]:
        if not isinstance(token, str) or not token:
            raise ValidationError("invitation token is required")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            inv = conn.execute(
                "SELECT * FROM invitations WHERE token_hash = ?",
                (hash_token(token),),
            ).fetchone()
            if inv is None:
                raise NotFoundError("invitation not found")
            if inv["email"].lower() != actor["email"].lower():
                raise ForbiddenError("this invitation is for a different account")
            if inv["accepted_at"] or inv["revoked_at"] or inv["rejected_at"]:
                raise ConflictError("invitation is no longer valid")
            now = self.now_iso()
            conn.execute("UPDATE invitations SET rejected_at = ? WHERE id = ?",
                         (now, inv["id"]))
            project_id, org_id = self._scope_context(conn, inv["scope_type"], inv["scope_id"])
            self._activity(conn, actor["id"], "invitation.rejected",
                           project_id=project_id, org_id=org_id,
                           target_type="invitation", target_id=inv["id"],
                           summary="rejected " + inv["scope_type"] + " invitation")
            return {"rejected": True, "invitation_id": inv["id"]}

    def list_my_invitations(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            rows = conn.execute(
                "SELECT * FROM invitations WHERE email = ? COLLATE NOCASE "
                "AND accepted_at IS NULL AND revoked_at IS NULL AND rejected_at IS NULL "
                "AND expires_at > ? ORDER BY created_at DESC",
                (actor["email"], self.now_iso()),
            ).fetchall()
            items = []
            for row in rows:
                item = self._invitation_dict(conn, row)
                if row["scope_type"] == "organization":
                    org = self._org_row(conn, row["scope_id"])
                    item["scope"] = {"id": org["id"], "name": org["name"],
                                     "slug": org["slug"]} if org else None
                elif row["scope_type"] == "team":
                    team = self._team_row(conn, row["scope_id"])
                    item["scope"] = {"id": team["id"], "name": team["name"],
                                     "slug": team["slug"]} if team else None
                else:
                    project = self._project_row(conn, row["scope_id"])
                    item["scope"] = {"id": project["id"], "name": project["name"],
                                     "slug": project["slug"]} if project else None
                items.append(item)
            return {"invitations": items}

    def revoke_invitation(self, actor_id: Optional[str],
                          invitation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            inv = conn.execute("SELECT * FROM invitations WHERE id = ?",
                               (invitation_id,)).fetchone()
            if inv is None:
                raise NotFoundError("invitation not found")
            self._require_scope_admin(conn, inv["scope_type"], inv["scope_id"], actor_id)
            if inv["accepted_at"]:
                raise ConflictError("accepted invitations cannot be revoked")
            if inv["revoked_at"] or inv["rejected_at"]:
                raise ConflictError("invitation is no longer active")
            conn.execute("UPDATE invitations SET revoked_at = ? WHERE id = ?",
                         (self.now_iso(), invitation_id))
            project_id, org_id = self._scope_context(conn, inv["scope_type"], inv["scope_id"])
            self._activity(conn, actor_id, "invitation.revoked",
                           project_id=project_id, org_id=org_id,
                           target_type="invitation", target_id=invitation_id,
                           summary="revoked " + inv["scope_type"] + " invitation")
            return {"revoked": True, "invitation_id": invitation_id}


    def get_setup_state(self, actor_id: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            count = conn.execute("SELECT COUNT(*) FROM users WHERE id NOT LIKE 'system:%'").fetchone()[0]
            has_owner = int(count or 0) > 0
            return {
                "setup_required": not has_owner,
                "has_owner": has_owner,
                "owner_count": int(count or 0),
            }

    def has_owner_account(self) -> bool:
        return self.get_setup_state().get("has_owner", False)

    def get_onboarding(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            org_rows = conn.execute(
                "SELECT o.id, o.slug, o.name FROM organizations o "
                "JOIN organization_members om ON om.org_id = o.id "
                "WHERE om.user_id = ? ORDER BY o.created_at ASC",
                (actor["id"],),
            ).fetchall()
            has_org = len(org_rows) > 0
            org_ids = [r["id"] for r in org_rows]

            project_rows = conn.execute(
                "SELECT id, owner_id, org_id, team_id, visibility FROM projects").fetchall()
            accessible_project_ids = []
            for project in project_rows:
                if self._project_role(conn, project, actor["id"]) is not None:
                    accessible_project_ids.append(project["id"])
            has_project = len(accessible_project_ids) > 0

            finished_count = 0
            if accessible_project_ids:
                placeholders = ",".join("?" for _ in accessible_project_ids)
                finished_count = conn.execute(
                    "SELECT COUNT(*) FROM workflow_executions "
                    "WHERE project_id IN (%s) AND status = 'succeeded'" % placeholders,
                    tuple(accessible_project_ids),
                ).fetchone()[0]
            has_finished_operation = int(finished_count or 0) > 0

            has_test_mode_subscription = False
            if org_ids:
                placeholders = ",".join("?" for _ in org_ids)
                count = conn.execute(
                    "SELECT COUNT(*) FROM organization_subscriptions "
                    "WHERE org_id IN (%s) AND status = 'test_mode_active'" % placeholders,
                    tuple(org_ids),
                ).fetchone()[0]
                has_test_mode_subscription = int(count or 0) > 0

            if not has_org:
                next_step = "create_organization"
                next_step_text = "Create an organisation to get started."
            elif not has_project:
                next_step = "create_project"
                next_step_text = "Create a project in your organisation."
            elif not has_finished_operation:
                next_step = "run_first_operation"
                next_step_text = "Run your first operation."
            elif not has_test_mode_subscription:
                next_step = "review_plan"
                next_step_text = ("You are using the Free edition. Billing is not enabled "
                                  "in this release. No payment is taken.")
            else:
                next_step = "set_up"
                next_step_text = "You are set up. Run more operations or invite teammates."

            return {
                "has_organization": has_org,
                "has_project": has_project,
                "has_finished_operation": has_finished_operation,
                "has_test_mode_subscription": has_test_mode_subscription,
                "next_step": next_step,
                "next_step_text": next_step_text,
                "has_org": has_org,
                "has_operation": has_finished_operation,
                "has_subscription": has_test_mode_subscription,
                "state": next_step,
                "message": next_step_text,
            }
