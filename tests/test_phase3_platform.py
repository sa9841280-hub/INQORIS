"""Phase 3 tests: collaborative platform (identity, orgs, projects, artifacts,
collaboration, versioning, investigations, discovery, API, HTTP and web UI).

All tests use the stdlib only and temporary SQLite/filesystem storage.
"""

from __future__ import annotations

import ast
import base64
import json
import os
import pathlib
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.db import Database
from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PlatformError,
    TooLargeError,
    UnauthorizedError,
    ValidationError,
    VersionConflictError,
)
from chaosmind.collab.server import create_server
from chaosmind.collab.service import PlatformService
from chaosmind.collab.storage import LocalStorage


class PlatformTestCase(unittest.TestCase):
    max_upload_bytes = 2048

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.now = [1_700_000_000.0]
        self.svc = PlatformService(
            db_path=self.db_path,
            storage_dir=self.storage_dir,
            clock=lambda: self.now[0],
            session_ttl_seconds=3600,
            invitation_ttl_seconds=600,
            max_upload_bytes=self.max_upload_bytes,
        )
        self.api = PlatformAPI(self.svc)

    def tearDown(self):
        try:
            self.svc.close()
        finally:
            self.tmp.cleanup()

    # -- helpers -------------------------------------------------------
    def reg(self, username, password="password123"):
        email = username + "@example.com"
        data = self.svc.register(username, email, password)
        return {
            "id": data["user"]["id"],
            "username": username,
            "email": email,
            "token": data["token"],
            "user": data["user"],
        }

    def call(self, method, path, token=None, body=None, raw_body=None, headers=None):
        hdrs = dict(headers or {})
        if token:
            hdrs["Authorization"] = "Bearer " + token
        if raw_body is not None:
            payload = raw_body
        elif body is not None:
            payload = json.dumps(body).encode("utf-8")
        else:
            payload = b""
        status, resp_headers, out = self.api.dispatch(
            method, path, headers=hdrs, body=payload)
        body_out = out
        ctype = resp_headers.get("Content-Type", "")
        if ctype.startswith("application/json"):
            body_out = json.loads(out.decode("utf-8")) if out else None
        return status, body_out, resp_headers

    def join_project(self, project_id, inviter_id, user, role="contributor"):
        inv = self.svc.invite_project_member(inviter_id, project_id, user["email"], role)
        return self.svc.accept_invitation(user["id"], inv["token"])

    def join_org(self, org_id, inviter_id, user, role="viewer"):
        inv = self.svc.invite_org_member(inviter_id, org_id, user["email"], role)
        return self.svc.accept_invitation(user["id"], inv["token"])

    def join_team(self, team_id, inviter_id, user, role="contributor"):
        inv = self.svc.invite_team_member(inviter_id, team_id, user["email"], role)
        return self.svc.accept_invitation(user["id"], inv["token"])


class TestPersistenceAndStorage(PlatformTestCase):
    def test_schema_migrations_are_idempotent_and_persistent(self):
        self.assertEqual(self.svc.db.schema_version(), 22)
        db2 = Database(self.db_path)
        self.assertEqual(db2.migrate(), [])
        self.assertEqual(db2.schema_version(), 22)
        db2.close()
        tables = set()
        with self.svc.db.transaction() as conn:
            tables = {r["name"] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        expected = {
            "users", "sessions", "organizations", "organization_members",
            "teams", "team_members", "invitations", "projects",
            "project_members", "artifacts", "files", "artifact_versions",
            "discussions", "comments", "tasks", "reviews", "notifications",
            "activity_events", "investigations", "schema_migrations",
        }
        self.assertTrue(expected.issubset(tables), expected - tables)

    def test_reopen_preserves_accounts_sessions_and_data(self):
        alice = self.reg("alice")
        project = self.svc.create_project(alice["id"], "Durable Project")
        artifact = self.svc.create_artifact(
            alice["id"], project["id"], "document", "Durable note",
            content_text="survives restart")
        self.svc.close()
        self.svc = PlatformService(self.db_path, self.storage_dir,
                                   clock=lambda: self.now[0])
        self.api = PlatformAPI(self.svc)
        actor = self.svc.authenticate(alice["token"])
        self.assertEqual(actor["id"], alice["id"])
        loaded = self.svc.get_artifact(alice["id"], artifact["id"])
        self.assertEqual(loaded["current"]["content_text"], "survives restart")
        self.assertEqual(self.svc.get_project(alice["id"], project["slug"])["name"],
                         "Durable Project")

    def test_passwords_tokens_and_invite_tokens_are_not_stored_plaintext(self):
        alice = self.reg("alice")
        inv = self.svc.invite_org_member(
            alice["id"], self.svc.create_organization(alice["id"], "Acme")["id"],
            "bob@example.com", "viewer")
        with self.svc.db.transaction() as conn:
            user = conn.execute("SELECT * FROM users WHERE id = ?", (alice["id"],)).fetchone()
            self.assertNotEqual(user["password_hash"], "password123")
            self.assertNotIn("password123", user["password_hash"])
            self.assertTrue(user["password_salt"])
            session = conn.execute("SELECT * FROM sessions WHERE user_id = ?",
                                   (alice["id"],)).fetchone()
            self.assertNotEqual(session["token_hash"], alice["token"])
            self.assertNotIn(alice["token"], session["token_hash"])
            invitation = conn.execute("SELECT * FROM invitations WHERE id = ?",
                                      (inv["id"],)).fetchone()
            self.assertNotEqual(invitation["token_hash"], inv["token"])
        public = self.svc.get_user_profile("alice", None)
        self.assertNotIn("password_hash", public)
        self.assertNotIn("password_salt", public)
        self.assertNotIn("email", public)
        self.assertEqual(public["username"], "alice")

    def test_local_storage_roundtrip_and_traversal_rejection(self):
        storage = LocalStorage(os.path.join(self.tmp.name, "store"))
        key = storage.put("projects/p1/note.txt", b"hello")
        self.assertTrue(storage.exists(key))
        self.assertEqual(storage.get(key), b"hello")
        storage.delete(key)
        self.assertFalse(storage.exists(key))
        for bad in ("../escape.txt", "a/../../b.txt", "/abs.txt", "a\\b.txt", ""):
            with self.assertRaises(ValidationError):
                storage.put(bad, b"x")
        with self.assertRaises(KeyError):
            storage.get("missing.txt")


class TestIdentityAndSessions(PlatformTestCase):
    def test_registration_validation_and_duplicates(self):
        alice = self.reg("alice")
        self.assertTrue(alice["token"])
        self.assertEqual(alice["user"]["username"], "alice")
        with self.assertRaises(ConflictError):
            self.svc.register("alice", "other@example.com", "password123")
        with self.assertRaises(ConflictError):
            self.svc.register("alice2", "ALICE@example.com", "password123")
        for username, email, password in [
            ("ab", "a@example.com", "password123"),
            ("bad name", "b@example.com", "password123"),
            ("valid", "not-an-email", "password123"),
            ("valid2", "c@example.com", "short"),
        ]:
            with self.assertRaises(ValidationError):
                self.svc.register(username, email, password)

    def test_login_variants_and_wrong_password(self):
        alice = self.reg("alice", "correct-horse-9")
        by_name = self.svc.login("alice", "correct-horse-9")
        by_email = self.svc.login("ALICE@EXAMPLE.COM", "correct-horse-9")
        self.assertEqual(by_name["user"]["id"], alice["id"])
        self.assertEqual(by_email["user"]["id"], alice["id"])
        self.assertNotEqual(by_name["token"], by_email["token"])
        with self.assertRaises(UnauthorizedError):
            self.svc.login("alice", "wrong-password")
        with self.assertRaises(UnauthorizedError):
            self.svc.login("nobody", "password123")

    def test_session_expiry_and_logout_revocation(self):
        alice = self.reg("alice")
        self.assertEqual(self.svc.authenticate(alice["token"])["id"], alice["id"])
        self.now[0] += 3601
        with self.assertRaises(UnauthorizedError):
            self.svc.authenticate(alice["token"])
        fresh = self.svc.login("alice", "password123")
        self.assertIsNone(self.svc.optional_user(alice["token"]))
        self.assertEqual(self.svc.optional_user(fresh["token"])["id"], alice["id"])
        self.assertEqual(self.svc.authenticate(fresh["token"])["id"], alice["id"])
        self.svc.logout(fresh["token"])
        with self.assertRaises(UnauthorizedError):
            self.svc.authenticate(fresh["token"])

    def test_logout_all_and_single_session_revocation(self):
        alice = self.reg("alice")
        s1 = self.svc.login("alice", "password123")
        s2 = self.svc.login("alice", "password123")
        sessions = self.svc.list_sessions(alice["id"])["sessions"]
        self.assertEqual(len(sessions), 3)
        # Revoke only one session.
        target = sessions[0]
        revoked = self.svc.revoke_session(alice["id"], target["id"])
        self.assertTrue(revoked["revoked"])
        active = s1["token"], s2["token"], alice["token"]
        alive = 0
        for token in active:
            try:
                self.svc.authenticate(token)
                alive += 1
            except UnauthorizedError:
                pass
        self.assertEqual(alive, 2)
        # Another user cannot revoke alice's session id.
        bob = self.reg("bob")
        remaining = self.svc.list_sessions(alice["id"])["sessions"]
        with self.assertRaises(NotFoundError):
            self.svc.revoke_session(bob["id"], remaining[0]["id"])
        result = self.svc.logout_all(alice["id"])
        self.assertGreaterEqual(result["sessions_revoked"], 1)
        for token in active:
            with self.assertRaises(UnauthorizedError):
                self.svc.authenticate(token)

    def test_profile_update_and_password_change_revokes_sessions(self):
        alice = self.reg("alice")
        second = self.svc.login("alice", "password123")
        updated = self.svc.update_profile(alice["id"], "Alice A", "Researcher")
        self.assertEqual(updated["user"]["display_name"], "Alice A")
        self.assertEqual(updated["user"]["bio"], "Researcher")
        with self.assertRaises(UnauthorizedError):
            self.svc.change_password(alice["id"], "wrong", "new-password-123")
        self.svc.change_password(alice["id"], "password123", "new-password-123")
        for token in (alice["token"], second["token"]):
            with self.assertRaises(UnauthorizedError):
                self.svc.authenticate(token)
        with self.assertRaises(UnauthorizedError):
            self.svc.login("alice", "password123")
        relog = self.svc.login("alice", "new-password-123")
        self.assertEqual(relog["user"]["id"], alice["id"])

    def test_user_profile_is_public_safe_and_private_projects_hidden(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        self.svc.create_project(alice["id"], "Secret Project", visibility="private")
        public_proj = self.svc.create_project(
            alice["id"], "Open Project", visibility="public")
        profile = self.svc.get_user_profile("alice", bob["id"])
        self.assertEqual(profile["username"], "alice")
        names = {p["name"] for p in profile["public_projects"]}
        self.assertIn("Open Project", names)
        self.assertNotIn("Secret Project", names)
        self.assertNotIn("email", profile)
        anon = self.svc.get_user_profile("alice", None)
        self.assertNotIn("Secret Project", {p["name"] for p in anon["public_projects"]})
        with self.assertRaises(NotFoundError):
            self.svc.get_user_profile("missing-user", bob["id"])


class TestOrganizationsAndTeams(PlatformTestCase):
    def test_org_creation_edit_and_least_privilege(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        carol = self.reg("carol")
        org = self.svc.create_organization(alice["id"], "Acme Research", "acme", "Lab")
        self.assertEqual(org["role"], "owner")
        self.assertEqual(org["slug"], "acme")
        with self.assertRaises(ConflictError):
            self.svc.create_organization(bob["id"], "Other", "acme")
        self.join_org(org["id"], alice["id"], bob, "viewer")
        with self.assertRaises(ForbiddenError):
            self.svc.update_organization(bob["id"], org["id"], name="Hijack")
        with self.assertRaises(ForbiddenError):
            self.svc.invite_org_member(bob["id"], org["id"], carol["email"], "viewer")
        self.assertEqual(self.svc.list_organizations(bob["id"])["organizations"][0]["role"],
                         "viewer")
        self.svc.change_org_member_role(alice["id"], org["id"], bob["id"], "admin")
        updated = self.svc.update_organization(bob["id"], org["id"], description="Updated")
        self.assertEqual(updated["description"], "Updated")
        # Admin cannot modify owner or self-assign; only owner can.
        with self.assertRaises(ForbiddenError):
            self.svc.change_org_member_role(bob["id"], org["id"], alice["id"], "viewer")
        with self.assertRaises(ForbiddenError):
            self.svc.remove_org_member(bob["id"], org["id"], alice["id"])
        self.join_org(org["id"], alice["id"], carol, "viewer")
        # Admin can move a viewer to contributor, but cannot grant admin.
        self.svc.change_org_member_role(bob["id"], org["id"], carol["id"], "contributor")
        # Admin cannot grant admin to a member; only owner can.
        with self.assertRaises(ForbiddenError):
            self.svc.change_org_member_role(bob["id"], org["id"], carol["id"], "admin")
        # Owner can.
        self.svc.change_org_member_role(alice["id"], org["id"], carol["id"], "contributor")
        # Cross-org isolation.
        outsider = self.reg("outsider")
        with self.assertRaises(NotFoundError):
            self.svc.get_organization(outsider["id"], org["id"])
        with self.assertRaises(NotFoundError):
            self.svc.list_teams(outsider["id"], org["id"])
        self.assertEqual(self.svc.list_organizations(outsider["id"])["organizations"], [])

    def test_invitation_lifecycle_accept_reject_expire_wrong_email(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        carol = self.reg("carol")
        org = self.svc.create_organization(alice["id"], "Acme")
        inv = self.svc.invite_org_member(alice["id"], org["id"], bob["email"], "contributor")
        self.assertEqual(inv["status"], "pending")
        # Wrong user cannot accept or reject.
        with self.assertRaises(ForbiddenError):
            self.svc.accept_invitation(carol["id"], inv["token"])
        with self.assertRaises(ForbiddenError):
            self.svc.reject_invitation(carol["id"], inv["token"])
        # Invalid token is hidden as not found.
        with self.assertRaises(NotFoundError):
            self.svc.accept_invitation(bob["id"], "not-a-real-token")
        # Bob sees his pending invitation (without raw token) and a notification.
        mine = self.svc.list_my_invitations(bob["id"])["invitations"]
        self.assertEqual(len(mine), 1)
        self.assertNotIn("token", mine[0])
        self.assertTrue(self.svc.list_notifications(bob["id"])["notifications"])
        accepted = self.svc.accept_invitation(bob["id"], inv["token"])
        self.assertTrue(accepted["accepted"])
        self.assertEqual(accepted["role"], "contributor")
        # Token is single use.
        with self.assertRaises(ConflictError):
            self.svc.accept_invitation(bob["id"], inv["token"])
        # Reject flow.
        inv2 = self.svc.invite_org_member(alice["id"], org["id"], carol["email"], "viewer")
        rejected = self.svc.reject_invitation(carol["id"], inv2["token"])
        self.assertTrue(rejected["rejected"])
        with self.assertRaises(ConflictError):
            self.svc.accept_invitation(carol["id"], inv2["token"])
        # Revoke flow.
        dave = self.reg("dave")
        inv3 = self.svc.invite_org_member(alice["id"], org["id"], dave["email"], "viewer")
        self.svc.revoke_invitation(alice["id"], inv3["id"])
        with self.assertRaises(ConflictError):
            self.svc.accept_invitation(dave["id"], inv3["token"])
        with self.assertRaises(ConflictError):
            self.svc.revoke_invitation(alice["id"], inv3["id"])
        # Expiry.
        erin = self.reg("erin")
        inv4 = self.svc.invite_org_member(alice["id"], org["id"], erin["email"], "viewer")
        self.now[0] += 601
        with self.assertRaises(ValidationError):
            self.svc.accept_invitation(erin["id"], inv4["token"])
        self.assertEqual(self.svc.list_my_invitations(erin["id"])["invitations"], [])

    def test_pending_invitation_duplicate_and_role_validation(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        org = self.svc.create_organization(alice["id"], "Acme")
        self.svc.invite_org_member(alice["id"], org["id"], bob["email"], "viewer")
        with self.assertRaises(ConflictError):
            self.svc.invite_org_member(alice["id"], org["id"], bob["email"], "contributor")
        with self.assertRaises(ValidationError):
            self.svc.invite_org_member(alice["id"], org["id"], "x@example.com", "owner")
        with self.assertRaises(ValidationError):
            self.svc.invite_org_member(alice["id"], org["id"], "not-an-email", "viewer")

    def test_remove_org_member_and_project_ownership_guard(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        org = self.svc.create_organization(alice["id"], "Acme")
        self.join_org(org["id"], alice["id"], bob, "contributor")
        project = self.svc.create_project(bob["id"], "Bob Project", org_id=org["id"])
        self.join_project(project["id"], bob["id"], alice, "admin")
        with self.assertRaises(ConflictError):
            self.svc.remove_org_member(alice["id"], org["id"], bob["id"])
        self.svc.transfer_project_ownership(bob["id"], project["id"], alice["id"])
        self.svc.remove_org_member(alice["id"], org["id"], bob["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_organization(bob["id"], org["id"])
        # Removing a member must revoke org-derived project access.
        with self.assertRaises(NotFoundError):
            self.svc.get_project(bob["id"], project["id"])

    def test_org_member_owning_team_cannot_be_removed(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        org = self.svc.create_organization(alice["id"], "Acme")
        self.join_org(org["id"], alice["id"], bob, "admin")
        team = self.svc.create_team(bob["id"], org["id"], "Bob Team")
        with self.assertRaises(ConflictError):
            self.svc.remove_org_member(alice["id"], org["id"], bob["id"])
        # Transfer requires the new owner to be a team member.
        with self.assertRaises(NotFoundError):
            self.svc.transfer_team_ownership(bob["id"], team["id"], alice["id"])
        self.join_team(team["id"], bob["id"], alice, "admin")
        self.svc.transfer_team_ownership(bob["id"], team["id"], alice["id"])
        self.svc.remove_org_member(alice["id"], org["id"], bob["id"])

    def test_org_ownership_transfer(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        org = self.svc.create_organization(alice["id"], "Acme")
        self.join_org(org["id"], alice["id"], bob, "admin")
        with self.assertRaises(ForbiddenError):
            self.svc.transfer_org_ownership(bob["id"], org["id"], bob["id"])
        with self.assertRaises(NotFoundError):
            self.svc.transfer_org_ownership(alice["id"], org["id"], "missing")
        transferred = self.svc.transfer_org_ownership(alice["id"], org["id"], bob["id"])
        self.assertEqual(transferred["owner"]["id"], bob["id"])
        detail = self.svc.get_organization(alice["id"], org["id"])
        roles = {m["user"]["id"]: m["role"] for m in detail["members"]}
        self.assertEqual(detail["role"], "admin")
        self.assertEqual(roles[bob["id"]], "owner")
        self.assertEqual(roles[alice["id"]], "admin")
        # Old owner is now admin and cannot transfer ownership.
        with self.assertRaises(ForbiddenError):
            self.svc.transfer_org_ownership(alice["id"], org["id"], alice["id"])

    def test_teams_and_team_invitation_adds_org_membership(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        outer = self.reg("outer")
        org = self.svc.create_organization(alice["id"], "Acme")
        team = self.svc.create_team(alice["id"], org["id"], "Alpha Team", description="A")
        self.assertEqual(self.svc.get_team(alice["id"], team["id"])["role"], "owner")
        self.assertEqual(len(self.svc.get_team(alice["id"], team["id"])["members"]), 1)
        # org viewer can see teams but cannot create a team.
        self.join_org(org["id"], alice["id"], bob, "viewer")
        teams = self.svc.list_teams(bob["id"], org["id"])["teams"]
        self.assertEqual([t["name"] for t in teams], ["Alpha Team"])
        with self.assertRaises(ForbiddenError):
            self.svc.create_team(bob["id"], org["id"], "Nope")
        with self.assertRaises(ForbiddenError):
            self.svc.invite_team_member(bob["id"], team["id"], outer["email"], "contributor")
        # Invite an external user to the team: acceptance also adds org viewer.
        invited = self.join_team(team["id"], alice["id"], outer, "contributor")
        self.assertTrue(invited["accepted"])
        org_detail = self.svc.get_organization(outer["id"], org["id"])
        self.assertEqual(org_detail["role"], "viewer")
        team_detail = self.svc.get_team(outer["id"], team["id"])
        self.assertEqual(team_detail["role"], "contributor")
        # Team contributor cannot invite; team admin can.
        with self.assertRaises(ForbiddenError):
            self.svc.invite_team_member(outer["id"], team["id"], "x@example.com", "viewer")
        self.svc.change_team_member_role(alice["id"], team["id"], outer["id"], "admin")
        self.assertEqual(self.svc.get_team(outer["id"], team["id"])["role"], "admin")
        # Cross-team isolation: team B only visible to org members as viewer, not admin.
        team_b = self.svc.create_team(alice["id"], org["id"], "Beta Team")
        self.assertEqual(self.svc.get_team(bob["id"], team_b["id"])["role"], "viewer")
        with self.assertRaises(NotFoundError):
            self.svc.get_team(self.reg("stranger")["id"], team_b["id"])
        # Team ownership transfer.
        with self.assertRaises(ForbiddenError):
            self.svc.transfer_team_ownership(outer["id"], team["id"], outer["id"])
        transferred = self.svc.transfer_team_ownership(alice["id"], team["id"], outer["id"])
        self.assertEqual(transferred["owner"]["id"], outer["id"])
        # Removing a team member keeps org membership.
        self.join_team(team["id"], outer["id"], bob, "viewer")
        self.svc.remove_team_member(outer["id"], team["id"], bob["id"])
        self.assertEqual(self.svc.get_organization(bob["id"], org["id"])["role"], "viewer")
        # An org member keeps viewer oversight of the org's teams.
        self.assertEqual(self.svc.get_team(bob["id"], team["id"])["role"], "viewer")


class TestProjectsVisibilityAndDiscovery(PlatformTestCase):
    def _setup_matrix(self):
        owner = self.reg("owner")
        member = self.reg("member")
        org_viewer = self.reg("orgviewer")
        org_admin = self.reg("orgadmin")
        team_member = self.reg("teammember")
        outsider = self.reg("outsider")
        org = self.svc.create_organization(owner["id"], "Matrix Org")
        self.join_org(org["id"], owner["id"], org_viewer, "viewer")
        self.join_org(org["id"], owner["id"], org_admin, "admin")
        team = self.svc.create_team(owner["id"], org["id"], "Matrix Team")
        self.join_team(team["id"], owner["id"], team_member, "contributor")
        return {
            "owner": owner, "member": member, "org_viewer": org_viewer,
            "org_admin": org_admin, "team_member": team_member,
            "outsider": outsider, "org": org, "team": team,
        }

    def test_visibility_rules_for_each_mode(self):
        m = self._setup_matrix()
        private = self.svc.create_project(
            m["owner"]["id"], "Private", visibility="private",
            org_id=m["org"]["id"], team_id=m["team"]["id"])
        self.join_project(private["id"], m["owner"]["id"], m["member"], "viewer")
        self.assertEqual(self.svc.get_project(m["member"]["id"], private["id"])["permissions"]["role"],
                         "viewer")
        # Org viewer, team member and outsiders cannot see a private project.
        for user in (m["org_viewer"], m["team_member"], m["outsider"]):
            with self.assertRaises(NotFoundError):
                self.svc.get_project(user["id"], private["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_project(None, private["id"])
        # Org admin has administrative oversight.
        self.assertEqual(self.svc.get_project(m["org_admin"]["id"], private["id"])["permissions"]["role"],
                         "admin")

        organization = self.svc.create_project(
            m["owner"]["id"], "Org Project", visibility="organization",
            org_id=m["org"]["id"])
        self.assertEqual(self.svc.get_project(m["org_viewer"]["id"], organization["id"])["permissions"]["role"],
                         "viewer")
        # Team members are also organization viewers, so they can see org projects.
        self.assertEqual(self.svc.get_project(m["team_member"]["id"], organization["id"])["permissions"]["role"],
                         "viewer")
        with self.assertRaises(NotFoundError):
            self.svc.get_project(m["outsider"]["id"], organization["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_project(None, organization["id"])

        team_proj = self.svc.create_project(
            m["owner"]["id"], "Team Project", visibility="team", team_id=m["team"]["id"])
        self.assertEqual(self.svc.get_project(m["team_member"]["id"], team_proj["id"])["permissions"]["role"],
                         "viewer")
        # Org viewer is not automatically a team member.
        with self.assertRaises(NotFoundError):
            self.svc.get_project(m["org_viewer"]["id"], team_proj["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_project(m["outsider"]["id"], team_proj["id"])
        self.assertEqual(self.svc.get_project(m["org_admin"]["id"], team_proj["id"])["permissions"]["role"],
                         "admin")

        public = self.svc.create_project(m["owner"]["id"], "Public Project", visibility="public")
        anon = self.svc.get_project(None, public["id"])
        self.assertEqual(anon["visibility"], "public")
        self.assertFalse(anon["permissions"]["can_contribute"])
        self.assertFalse(anon["permissions"]["can_manage"])
        self.assertIsNone(anon["permissions"]["role"])

    def test_visibility_requires_org_or_team_and_validates_values(self):
        alice = self.reg("alice")
        with self.assertRaises(ValidationError):
            self.svc.create_project(alice["id"], "No Org", visibility="organization")
        with self.assertRaises(ValidationError):
            self.svc.create_project(alice["id"], "No Team", visibility="team")
        with self.assertRaises(ValidationError):
            self.svc.create_project(alice["id"], "Bad", visibility="secret")
        with self.assertRaises(NotFoundError):
            self.svc.create_project(alice["id"], "Bad Org", visibility="private", org_id="nope")
        with self.assertRaises(NotFoundError):
            self.svc.create_project(alice["id"], "Bad Team", visibility="private", team_id="nope")

    def test_project_edit_archive_restore_and_roles(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        carol = self.reg("carol")
        project = self.svc.create_project(
            alice["id"], "Edit Me", "Description", "private",
            category="Engineering", tags=["Robotics", "ai"])
        self.assertEqual(project["tags"], ["robotics", "ai"])
        self.join_project(project["id"], alice["id"], bob, "contributor")
        self.join_project(project["id"], alice["id"], carol, "viewer")
        with self.assertRaises(ForbiddenError):
            self.svc.update_project(bob["id"], project["id"], name="Hijacked")
        with self.assertRaises(ForbiddenError):
            self.svc.update_project(carol["id"], project["id"], visibility="public")
        edited = self.svc.update_project(
            alice["id"], project["id"], name="Edited", description="New",
            visibility="public", category="Science", tags=["energy"])
        self.assertEqual(edited["name"], "Edited")
        self.assertEqual(edited["visibility"], "public")
        archived = self.svc.archive_project(alice["id"], project["id"])
        self.assertEqual(archived["status"], "archived")
        # Archived public projects are hidden from anonymous discovery/view.
        with self.assertRaises(NotFoundError):
            self.svc.get_project(None, project["id"])
        self.assertNotIn("Edited", [p["name"] for p in
                                    self.svc.discover_projects()["projects"]])
        # Members can still view archived projects.
        self.assertEqual(self.svc.get_project(bob["id"], project["id"])["status"], "archived")
        with self.assertRaises(ForbiddenError):
            self.svc.restore_project(bob["id"], project["id"])
        restored = self.svc.restore_project(alice["id"], project["id"])
        self.assertEqual(restored["status"], "active")
        self.assertEqual(self.svc.get_project(None, project["id"])["name"], "Edited")
        # Archived projects appear in "mine" but not in accessible unless requested.
        self.svc.archive_project(alice["id"], project["id"])
        mine = self.svc.list_projects(alice["id"], scope="mine")["projects"]
        self.assertIn("Edited", [p["name"] for p in mine])
        accessible = self.svc.list_projects(alice["id"], scope="accessible")["projects"]
        self.assertNotIn("Edited", [p["name"] for p in accessible])
        with_archived = self.svc.list_projects(
            alice["id"], scope="mine", include_archived=True)["projects"]
        self.assertIn("Edited", [p["name"] for p in with_archived])

    def test_project_membership_invitations_roles_and_transfer(self):
        owner = self.reg("owner")
        member = self.reg("member")
        second = self.reg("second")
        outsider = self.reg("outsider")
        project = self.svc.create_project(owner["id"], "Team Work", visibility="private")
        inv = self.svc.invite_project_member(owner["id"], project["id"], member["email"],
                                             "contributor")
        with self.assertRaises(ForbiddenError):
            self.svc.accept_invitation(outsider["id"], inv["token"])
        self.svc.accept_invitation(member["id"], inv["token"])
        # Contributor cannot invite or change roles.
        with self.assertRaises(ForbiddenError):
            self.svc.invite_project_member(member["id"], project["id"], second["email"], "viewer")
        self.svc.change_project_member_role(owner["id"], project["id"], member["id"], "admin")
        # Project admin cannot grant admin; only owner/org owner can.
        with self.assertRaises(ForbiddenError):
            self.svc.invite_project_member(member["id"], project["id"], second["email"], "admin")
        inv2 = self.svc.invite_project_member(member["id"], project["id"], second["email"],
                                              "contributor")
        self.svc.accept_invitation(second["id"], inv2["token"])
        with self.assertRaises(ForbiddenError):
            self.svc.change_project_member_role(member["id"], project["id"], second["id"], "admin")
        self.svc.change_project_member_role(member["id"], project["id"], second["id"], "viewer")
        self.assertEqual(self.svc.get_project(second["id"], project["id"])["permissions"]["role"],
                         "viewer")
        with self.assertRaises(ForbiddenError):
            self.svc.remove_project_member(member["id"], project["id"], owner["id"])
        with self.assertRaises(ForbiddenError):
            self.svc.transfer_project_ownership(member["id"], project["id"], member["id"])
        transferred = self.svc.transfer_project_ownership(owner["id"], project["id"], member["id"])
        self.assertEqual(transferred["owner"]["id"], member["id"])
        # The response shows the old owner's new role; the new owner is owner.
        self.assertEqual(transferred["permissions"]["role"], "admin")
        self.assertEqual(self.svc.get_project(member["id"], project["id"])["permissions"]["role"],
                         "owner")
        # Old owner is now admin.
        self.assertEqual(self.svc.get_project(owner["id"], project["id"])["permissions"]["role"],
                         "admin")
        # Current owner can remove a member.
        self.svc.remove_project_member(member["id"], project["id"], second["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_project(second["id"], project["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_project_members(outsider["id"], project["id"])

    def test_public_discovery_search_and_no_private_leak(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        org = self.svc.create_organization(alice["id"], "Acme")
        team = self.svc.create_team(alice["id"], org["id"], "Team")
        pub = self.svc.create_project(
            alice["id"], "Solar Microgrid", "Open solar research", "public",
            category="Energy", tags=["solar", "grid"])
        pub2 = self.svc.create_project(
            alice["id"], "Battery Study", "Cells", "public", category="Energy",
            tags=["battery"])
        priv = self.svc.create_project(
            alice["id"], "Secret Solar", "Private solar", "private",
            category="Energy", tags=["solar", "secret"])
        orgp = self.svc.create_project(
            alice["id"], "Org Only Solar", "Org solar", "organization", org_id=org["id"],
            category="Energy", tags=["solar"])
        teamp = self.svc.create_project(
            alice["id"], "Team Only Solar", "Team solar", "team", team_id=team["id"],
            category="Energy", tags=["solar"])
        result = self.svc.discover_projects(q="solar")
        names = [p["name"] for p in result["projects"]]
        self.assertEqual(names, ["Solar Microgrid"])
        for hidden in ("Secret Solar", "Org Only Solar", "Team Only Solar"):
            self.assertNotIn(hidden, names)
        by_category = self.svc.discover_projects(category="Energy")["projects"]
        self.assertEqual({p["name"] for p in by_category},
                         {"Solar Microgrid", "Battery Study"})
        by_tag = self.svc.discover_projects(tag="solar")["projects"]
        self.assertEqual([p["name"] for p in by_tag], ["Solar Microgrid"])
        # Anonymous artifact/file/discussion access to private projects is hidden.
        art = self.svc.create_artifact(alice["id"], priv["id"], "document", "Secret",
                                       content_text="secret text")
        disc = self.svc.create_discussion(alice["id"], priv["id"], "Secret talk", "hidden")
        for fn, args in [
            (self.svc.get_artifact, (None, art["id"])),
            (self.svc.get_project, (None, priv["id"])),
            (self.svc.get_project, (bob["id"], priv["id"])),
            (self.svc.list_artifacts, (None, priv["id"])),
            (self.svc.get_discussion, (None, disc["id"])),
            (self.svc.get_project_activity, (None, priv["id"])),
        ]:
            with self.assertRaises(NotFoundError):
                fn(*args)
        # Anonymous can read public project and public artifact.
        self.assertEqual(self.svc.get_project(None, pub["id"])["slug"], pub["slug"])
        pub_art = self.svc.create_artifact(alice["id"], pub["id"], "document", "Open note",
                                           content_text="public")
        self.assertEqual(self.svc.get_artifact(None, pub_art["id"])["current"]["content_text"],
                         "public")
        # Archived public project disappears from discovery.
        self.svc.archive_project(alice["id"], pub2["id"])
        self.assertNotIn("Battery Study", [p["name"] for p in
                                           self.svc.discover_projects(category="Energy")["projects"]])


class TestArtifactsFilesAndVersioning(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.reg("alice")
        self.bob = self.reg("bob")
        self.carol = self.reg("carol")
        self.project = self.svc.create_project(self.alice["id"], "Artifacts Lab")
        self.join_project(self.project["id"], self.alice["id"], self.bob, "contributor")
        self.join_project(self.project["id"], self.alice["id"], self.carol, "viewer")

    def test_artifact_categories_and_metadata(self):
        valid_types = [
            "document", "research_note", "source_ref", "file", "dataset",
            "experimental_result", "problem_spec", "hypothesis", "evidence",
            "report", "ai_result", "validation_record", "design_doc", "link",
        ]
        # Use the exported constant so the test reflects the implementation.
        from chaosmind.collab.artifacts import ARTIFACT_TYPES
        self.assertTrue(set(valid_types).issubset(ARTIFACT_TYPES))
        for i, kind in enumerate(sorted(ARTIFACT_TYPES)):
            art = self.svc.create_artifact(
                self.alice["id"], self.project["id"], kind, "Artifact " + kind,
                description="d", content_text="text", metadata={"n": i})
            self.assertEqual(art["artifact_type"], kind)
            self.assertEqual(art["current_version"], 1)
            self.assertEqual(art["metadata"], {"n": i})
            self.assertEqual(art["author"]["id"], self.alice["id"])
        with self.assertRaises(ValidationError):
            self.svc.create_artifact(self.alice["id"], self.project["id"], "video", "No")
        with self.assertRaises(ValidationError):
            self.svc.create_artifact(
                self.alice["id"], self.project["id"], "document", "Bad meta",
                metadata=["not", "an", "object"])
        with self.assertRaises(ValidationError):
            self.svc.create_artifact(
                self.alice["id"], self.project["id"], "document", "Bad", content_text=5)
        with self.assertRaises(ForbiddenError):
            self.svc.create_artifact(self.carol["id"], self.project["id"], "document", "Viewer")

    def test_file_upload_validation_download_and_sha256(self):
        payload = b"hello evidence file\n"
        art = self.svc.create_artifact(
            self.alice["id"], self.project["id"], "file", "Evidence file",
            filename="evidence.txt", content_bytes=payload,
            content_type="text/plain", metadata={"source": "lab"})
        file_meta = art["file"]
        self.assertEqual(file_meta["filename"], "evidence.txt")
        self.assertEqual(file_meta["size_bytes"], len(payload))
        stored = []
        for dirpath, _dirs, files in os.walk(self.storage_dir):
            for name in files:
                stored.append(os.path.join(dirpath, name))
        self.assertTrue(stored)
        for entry in stored:
            self.assertNotIn("..", entry)
            self.assertTrue(os.path.realpath(entry).startswith(
                os.path.realpath(self.storage_dir)))
        downloaded = self.svc.download_file(self.alice["id"], file_meta["id"])
        self.assertEqual(downloaded["content"], payload)
        self.assertEqual(downloaded["filename"], "evidence.txt")
        # Viewer can download (read access), but not overwrite.
        self.assertEqual(self.svc.download_file(self.carol["id"], file_meta["id"])["content"],
                         payload)
        with self.assertRaises(ForbiddenError):
            self.svc.update_artifact(self.carol["id"], art["id"], 1, content_text="no")
        # Bad extensions, traversal, hidden names, quotes/control characters.
        for name in ("malware.exe", "script.sh", "notes", ".hidden.txt",
                     "../evil.txt", "sub/dir.txt", "a\\b.txt", "bad\x00.txt",
                     'quote".txt', "line\nbreak.txt"):
            with self.assertRaises(ValidationError, msg=name):
                self.svc.create_artifact(
                    self.alice["id"], self.project["id"], "file", "Bad file",
                    filename=name, content_bytes=b"x")
        # Size limit.
        with self.assertRaises(TooLargeError):
            self.svc.create_artifact(
                self.alice["id"], self.project["id"], "file", "Big",
                filename="big.txt", content_bytes=b"x" * (self.max_upload_bytes + 1))
        # Empty file is rejected.
        with self.assertRaises(ValidationError):
            self.svc.create_artifact(
                self.alice["id"], self.project["id"], "file", "Empty",
                filename="empty.txt", content_bytes=b"")
        # Filename without bytes and vice versa.
        with self.assertRaises(ValidationError):
            self.svc.create_artifact(
                self.alice["id"], self.project["id"], "file", "No bytes", filename="a.txt")
        with self.assertRaises(ValidationError):
            self.svc.create_artifact(
                self.alice["id"], self.project["id"], "file", "No name", content_bytes=b"x")
        # Private file is hidden from outsiders, IDOR blocked.
        outsider = self.reg("outsider")
        with self.assertRaises(NotFoundError):
            self.svc.download_file(outsider["id"], file_meta["id"])
        with self.assertRaises(NotFoundError):
            self.svc.download_file(None, file_meta["id"])
        self.assertFalse(any(".." in key for key in os.listdir(self.storage_dir)))
        self.assertFalse(os.path.exists(os.path.join(self.storage_dir, "..", "escape.txt")))

    def test_public_project_file_download_is_public_but_private_is_not(self):
        pub = self.svc.create_project(self.alice["id"], "Public Files", visibility="public")
        art = self.svc.create_artifact(
            self.alice["id"], pub["id"], "file", "Public file",
            filename="open.md", content_bytes=b"# hello\n")
        self.assertEqual(self.svc.download_file(None, art["file"]["id"])["content"], b"# hello\n")
        priv_art = self.svc.create_artifact(
            self.alice["id"], self.project["id"], "file", "Private file",
            filename="private.txt", content_bytes=b"secret")
        with self.assertRaises(NotFoundError):
            self.svc.download_file(None, priv_art["file"]["id"])

    def test_version_creation_conflict_compare_restore_and_preservation(self):
        art = self.svc.create_artifact(
            self.alice["id"], self.project["id"], "document", "Protocol",
            description="v1 desc", content_text="step one\nstep two",
            metadata={"rev": 1}, change_message="initial")
        self.assertEqual(art["current_version"], 1)
        # Bob creates version 2 from base 1.
        v2 = self.svc.update_artifact(
            self.bob["id"], art["id"], 1, content_text="step one\nstep two\nstep three",
            change_message="add step three")
        self.assertEqual(v2["current_version"], 2)
        self.assertEqual(v2["current"]["author"]["id"], self.bob["id"])
        self.assertEqual(v2["author"]["id"], self.alice["id"])
        # Alice tries to update using stale base 1: conflict, no overwrite.
        with self.assertRaises(VersionConflictError) as ctx:
            self.svc.update_artifact(self.alice["id"], art["id"], 1, content_text="lost update")
        self.assertEqual(ctx.exception.details["current_version"], 2)
        self.assertEqual(ctx.exception.details["base_version"], 1)
        current = self.svc.get_artifact(self.alice["id"], art["id"])
        self.assertEqual(current["current"]["content_text"],
                         "step one\nstep two\nstep three")
        self.assertEqual(current["current_version"], 2)
        # Missing/invalid base_version rejected.
        with self.assertRaises(ValidationError):
            self.svc.update_artifact(self.alice["id"], art["id"], None, title="X")
        with self.assertRaises(ValidationError):
            self.svc.update_artifact(self.alice["id"], art["id"], True, title="X")
        with self.assertRaises(ValidationError):
            self.svc.update_artifact(self.alice["alice"] if False else self.alice["id"],
                                     art["id"], 2)
        # Title/description/metadata changes preserve old version content.
        v3 = self.svc.update_artifact(
            self.alice["id"], art["id"], 2, title="Protocol v3",
            description="v3 desc", metadata={"rev": 3})
        self.assertEqual(v3["current_version"], 3)
        versions = self.svc.list_artifact_versions(self.alice["id"], art["id"])
        self.assertEqual(versions["current_version"], 3)
        # Version list is newest first.
        self.assertEqual([v["version"] for v in versions["versions"]], [3, 2, 1])
        by_v = {v["version"]: v for v in versions["versions"]}
        self.assertEqual(by_v[1]["content_text"], "step one\nstep two")
        self.assertEqual(by_v[1]["title"], "Protocol")
        self.assertEqual(by_v[2]["author"]["id"], self.bob["id"])
        self.assertEqual(by_v[3]["metadata"], {"rev": 3})
        # Compare versions.
        cmp = self.svc.compare_artifact_versions(self.alice["id"], art["id"], 1, 2)
        self.assertIn("step three", cmp["text_diff"])
        self.assertIn("+", cmp["text_diff"])
        self.assertFalse(cmp["title_changed"])
        self.assertTrue(cmp["text_changed"])
        cmp23 = self.svc.compare_artifact_versions(self.alice["id"], art["id"], 2, 3)
        self.assertTrue(cmp23["title_changed"])
        self.assertFalse(cmp23["text_changed"])
        with self.assertRaises(NotFoundError):
            self.svc.compare_artifact_versions(self.alice["id"], art["id"], 1, 99)
        # Restore old version creates a new version and requires current base.
        with self.assertRaises(VersionConflictError):
            self.svc.restore_artifact_version(self.alice["id"], art["id"], 1, 2)
        restored = self.svc.restore_artifact_version(
            self.alice["id"], art["id"], 1, 3, change_message="rollback")
        self.assertEqual(restored["current_version"], 4)
        self.assertEqual(restored["current"]["content_text"], "step one\nstep two")
        self.assertEqual(restored["title"], "Protocol")
        versions = self.svc.list_artifact_versions(self.alice["id"], art["id"])
        self.assertEqual([v["version"] for v in versions["versions"]], [4, 3, 2, 1])
        self.assertEqual(versions["versions"][0]["change_message"], "rollback")
        # Viewer can read history but cannot restore/update.
        self.assertTrue(self.svc.list_artifact_versions(self.carol["id"], art["id"])["versions"])
        with self.assertRaises(ForbiddenError):
            self.svc.restore_artifact_version(self.carol["id"], art["id"], 1, 4)
        # Concurrent simulated updates: exactly one wins at base 4.
        winner = self.svc.update_artifact(self.alice["id"], art["id"], 4,
                                          content_text="alice wins")
        self.assertEqual(winner["current_version"], 5)
        with self.assertRaises(VersionConflictError):
            self.svc.update_artifact(self.bob["id"], art["id"], 4, content_text="bob loses")
        self.assertEqual(self.svc.get_artifact(self.alice["id"], art["id"])["current"]["content_text"],
                         "alice wins")

    def test_artifact_delete_authorization_and_soft_delete(self):
        alice_art = self.svc.create_artifact(self.alice["id"], self.project["id"],
                                             "document", "Delete me", content_text="x")
        bob_art = self.svc.create_artifact(self.bob["id"], self.project["id"],
                                           "document", "Bob note", content_text="y")
        # Other contributor cannot delete alice's artifact; viewer cannot either.
        with self.assertRaises(ForbiddenError):
            self.svc.delete_artifact(self.bob["id"], alice_art["id"])
        with self.assertRaises(ForbiddenError):
            self.svc.delete_artifact(self.carol["id"], alice_art["id"])
        # Bob can delete his own.
        self.assertTrue(self.svc.delete_artifact(self.bob["id"], bob_art["id"])["deleted"])
        with self.assertRaises(NotFoundError):
            self.svc.get_artifact(self.bob["id"], bob_art["id"])
        # Re-deleting bob_art is NotFound; owner can delete alice's own artifact.
        with self.assertRaises(NotFoundError):
            self.svc.delete_artifact(self.bob["id"], bob_art["id"])
        self.assertTrue(self.svc.delete_artifact(self.alice["id"], alice_art["id"])["deleted"])
        with self.assertRaises(NotFoundError):
            self.svc.get_artifact(self.alice["id"], alice_art["id"])
        self.assertEqual(self.svc.list_artifacts(self.alice["id"], self.project["id"])["artifacts"], [])


class TestCollaboration(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.reg("alice")
        self.bob = self.reg("bob")
        self.carol = self.reg("carol")
        self.dave = self.reg("dave")
        self.outsider = self.reg("outsider")
        self.project = self.svc.create_project(self.alice["id"], "Collab Project")
        self.join_project(self.project["id"], self.alice["id"], self.bob, "contributor")
        self.join_project(self.project["id"], self.alice["id"], self.carol, "viewer")
        self.join_project(self.project["id"], self.alice["id"], self.dave, "admin")
        self.art = self.svc.create_artifact(self.alice["id"], self.project["id"],
                                            "document", "Shared Note", content_text="note")

    def test_discussions_comments_replies_mentions_and_activity(self):
        disc = self.svc.create_discussion(
            self.alice["id"], self.project["id"], "Idea thread",
            "Question for @bob and @outsider")
        self.assertEqual(disc["comment_count"], 0)
        with self.assertRaises(ForbiddenError):
            self.svc.create_discussion(self.carol["id"], self.project["id"], "Viewer", "no")
        with self.assertRaises(NotFoundError):
            self.svc.create_discussion(self.outsider["id"], self.project["id"], "X", "no")
        # Mention notification only for users with project access.
        bob_notes = self.svc.list_notifications(self.bob["id"])["notifications"]
        self.assertTrue(any(n["kind"] == "mention" for n in bob_notes))
        self.assertEqual(self.svc.list_notifications(self.outsider["id"])["notifications"], [])
        # Comments and replies.
        c1 = self.svc.add_comment(self.bob["id"], "discussion", disc["id"], "First thought")
        self.assertEqual(c1["author"]["id"], self.bob["id"])
        c2 = self.svc.add_comment(self.alice["id"], "discussion", disc["id"],
                                  "Reply to @bob", parent_id=c1["id"])
        self.assertEqual(c2["parent_id"], c1["id"])
        bob_notes = self.svc.list_notifications(self.bob["id"])["notifications"]
        self.assertTrue(any(n["kind"] == "reply" for n in bob_notes))
        # Reply must target the same item.
        with self.assertRaises(NotFoundError):
            self.svc.add_comment(self.alice["id"], "discussion", disc["id"],
                                 "bad parent", parent_id="missing")
        # Viewer cannot comment; outsider is hidden.
        with self.assertRaises(ForbiddenError):
            self.svc.add_comment(self.carol["id"], "discussion", disc["id"], "viewer no")
        with self.assertRaises(NotFoundError):
            self.svc.add_comment(self.outsider["id"], "discussion", disc["id"], "outsider")
        with self.assertRaises(NotFoundError):
            self.svc.get_discussion(self.outsider["id"], disc["id"])
        detail = self.svc.get_discussion(self.carol["id"], disc["id"])
        self.assertEqual(detail["comment_count"], 2)
        self.assertEqual(len(detail["comments"]), 2)
        # Comment on artifact works and artifact comment listing authorized.
        ac = self.svc.add_comment(self.bob["id"], "artifact", self.art["id"], "On artifact")
        listed = self.svc.list_comments(self.carol["id"], "artifact", self.art["id"])
        self.assertEqual([c["id"] for c in listed["comments"]], [ac["id"]])
        with self.assertRaises(NotFoundError):
            self.svc.list_comments(self.outsider["id"], "artifact", self.art["id"])
        # Edit/delete authorization: author or admin, not other contributor/viewer.
        # The project owner is an admin and can edit any comment.
        self.assertEqual(self.svc.edit_comment(self.alice["id"], c1["id"],
                                               "moderated")["body"], "moderated")
        with self.assertRaises(ForbiddenError):
            self.svc.edit_comment(self.carol["id"], c1["id"], "hijack")
        edited = self.svc.edit_comment(self.bob["id"], c1["id"], "Edited thought")
        self.assertEqual(edited["body"], "Edited thought")
        self.assertTrue(edited["edited_at"])
        # Admin can remove any comment.
        self.assertTrue(self.svc.delete_comment(self.dave["id"], c2["id"])["deleted"])
        detail = self.svc.get_discussion(self.alice["id"], disc["id"])
        self.assertEqual(detail["comment_count"], 1)
        # Activity events recorded.
        events = self.svc.get_project_activity(self.alice["id"], self.project["id"])["events"]
        actions = [e["action"] for e in events]
        for expected in ("project.created", "discussion.created", "comment.created",
                         "comment.edited", "comment.deleted"):
            self.assertIn(expected, actions)
        with self.assertRaises(NotFoundError):
            self.svc.get_project_activity(self.outsider["id"], self.project["id"])

    def test_tasks_assignment_status_permissions_and_notifications(self):
        t1 = self.svc.create_task(self.alice["id"], self.project["id"], "Collect data",
                                  "Gather measurements", assignee_id=self.bob["id"])
        self.assertEqual(t1["assignee"]["id"], self.bob["id"])
        self.assertTrue(any(n["kind"] == "task_assigned" for n in
                            self.svc.list_notifications(self.bob["id"])["notifications"]))
        # Viewer cannot create tasks or be an assignee; outsider cannot.
        with self.assertRaises(ForbiddenError):
            self.svc.create_task(self.carol["id"], self.project["id"], "Viewer task")
        with self.assertRaises(ValidationError):
            self.svc.create_task(self.alice["id"], self.project["id"], "Bad assignee",
                                 assignee_id=self.carol["id"])
        with self.assertRaises(ValidationError):
            self.svc.create_task(self.alice["id"], self.project["id"], "Bad assignee",
                                 assignee_id=self.outsider["id"])
        # Assignee can update status and description; unrelated contributor cannot.
        done = self.svc.update_task(self.bob["id"], t1["id"], status="done")
        self.assertEqual(done["status"], "done")
        with self.assertRaises(ValidationError):
            self.svc.update_task(self.bob["id"], t1["id"], status="nonsense")
        with self.assertRaises(ForbiddenError):
            self.svc.update_task(self.bob["id"], t1["id"], title="Rename")
        # Creator/manager can edit title and reassign; viewer cannot see task? viewer can.
        t2 = self.svc.update_task(self.alice["id"], t1["id"], title="Collect more data",
                                  assignee_id=None)
        self.assertEqual(t2["title"], "Collect more data")
        self.assertIsNone(t2["assignee"])
        self.assertEqual(self.svc.get_task(self.carol["id"], t1["id"])["title"],
                         "Collect more data")
        with self.assertRaises(NotFoundError):
            self.svc.get_task(self.outsider["id"], t1["id"])
        # Admin can update and delete; unrelated contributor cannot delete.
        t3 = self.svc.update_task(self.dave["id"], t1["id"], status="in_progress")
        self.assertEqual(t3["status"], "in_progress")
        other_task = self.svc.create_task(self.alice["id"], self.project["id"], "Other")
        with self.assertRaises(ForbiddenError):
            self.svc.delete_task(self.bob["id"], other_task["id"])
        self.assertTrue(self.svc.delete_task(self.alice["id"], other_task["id"])["deleted"])
        with self.assertRaises(NotFoundError):
            self.svc.get_task(self.alice["id"], other_task["id"])
        # Filters.
        tasks = self.svc.list_tasks(self.alice["id"], self.project["id"], status="in_progress")
        self.assertEqual([t["id"] for t in tasks["tasks"]], [t1["id"]])
        with self.assertRaises(NotFoundError):
            self.svc.list_tasks(self.outsider["id"], self.project["id"])

    def test_reviews_workflow_permissions_and_validation(self):
        # Self review rejected.
        with self.assertRaises(ValidationError):
            self.svc.request_review(self.alice["id"], self.project["id"], "artifact",
                                    self.art["id"], self.alice["id"])
        # Outsider reviewer rejected.
        with self.assertRaises(ValidationError):
            self.svc.request_review(self.alice["id"], self.project["id"], "artifact",
                                    self.art["id"], self.outsider["id"])
        # Viewer requester forbidden.
        with self.assertRaises(ForbiddenError):
            self.svc.request_review(self.carol["id"], self.project["id"], "artifact",
                                    self.art["id"], self.bob["id"])
        review = self.svc.request_review(
            self.alice["id"], self.project["id"], "artifact", self.art["id"],
            self.bob["id"], note="Please check figures")
        self.assertEqual(review["status"], "requested")
        self.assertTrue(any(n["kind"] == "review_requested" for n in
                            self.svc.list_notifications(self.bob["id"])["notifications"]))
        # A viewer cannot decide a review, but can read the review list.
        with self.assertRaises(ForbiddenError):
            self.svc.decide_review(self.carol["id"], review["id"], "approved")
        self.assertEqual(len(self.svc.list_reviews(
            self.carol["id"], self.project["id"])["reviews"]), 1)
        # Admin dave can decide (assigned reviewer is bob), but wrong reviewer denied:
        review2 = self.svc.request_review(
            self.alice["id"], self.project["id"], "artifact", self.art["id"],
            self.dave["id"], note="Admin review")
        with self.assertRaises(ForbiddenError):
            self.svc.decide_review(self.bob["id"], review2["id"], "approved")
        with self.assertRaises(ValidationError):
            self.svc.decide_review(self.dave["id"], review2["id"], "maybe")
        decided = self.svc.decide_review(self.dave["id"], review2["id"], "approved",
                                         "Looks good")
        self.assertEqual(decided["status"], "approved")
        self.assertEqual(decided["decision_comment"], "Looks good")
        with self.assertRaises(ConflictError):
            self.svc.decide_review(self.dave["id"], review2["id"], "rejected")
        # Assigned reviewer decides.
        result = self.svc.decide_review(self.bob["id"], review["id"], "changes_requested",
                                        "Fix label")
        self.assertEqual(result["status"], "changes_requested")
        self.assertTrue(any(n["kind"] == "review_decided" for n in
                            self.svc.list_notifications(self.alice["id"])["notifications"]))
        listed = self.svc.list_reviews(self.alice["id"], self.project["id"],
                                       status="changes_requested")["reviews"]
        self.assertEqual([r["id"] for r in listed], [review["id"]])
        with self.assertRaises(NotFoundError):
            self.svc.get_review(self.outsider["id"], review["id"])
        # Reviewing an investigation target works when investigation is in project.
        inv = self.svc.run_investigation(self.alice["id"], self.project["id"],
                                         "engineering", seed=1, n_candidates=5)
        inv_review = self.svc.request_review(
            self.alice["id"], self.project["id"], "investigation", inv["id"],
            self.bob["id"], note="Check evidence")
        self.assertEqual(inv_review["target_type"], "investigation")

    def test_notifications_are_private_and_markable(self):
        self.svc.add_comment(self.alice["id"], "artifact", self.art["id"],
                             "Ping @bob @outsider")
        bob_notes = self.svc.list_notifications(self.bob["id"])["notifications"]
        self.assertTrue(bob_notes)
        note_id = bob_notes[0]["id"]
        alice_notes = self.svc.list_notifications(self.alice["id"])["notifications"]
        self.assertFalse(any(n["id"] == note_id for n in alice_notes))
        # Another user cannot mark bob's notification read.
        with self.assertRaises(NotFoundError):
            self.svc.mark_notification_read(self.alice["id"], note_id)
        self.assertFalse(self.svc.list_notifications(self.bob["id"], unread_only=True)
                         ["notifications"] == [])
        read = self.svc.mark_notification_read(self.bob["id"], note_id)
        self.assertTrue(read["read"])
        unread_ids = [n["id"] for n in
                      self.svc.list_notifications(self.bob["id"], unread_only=True)["notifications"]]
        self.assertNotIn(note_id, unread_ids)
        all_notes = self.svc.list_notifications(self.bob["id"])["notifications"]
        marked = [n for n in all_notes if n["id"] == note_id][0]
        self.assertTrue(marked["read_at"])
        result = self.svc.mark_all_notifications_read(self.bob["id"])
        self.assertGreaterEqual(result["marked_read"], 0)
        self.assertEqual(self.svc.list_notifications(self.bob["id"], unread_only=True)
                         ["unread_count"], 0)


class TestInvestigationsAndSharing(PlatformTestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.reg("owner")
        self.contributor = self.reg("contributor")
        self.viewer = self.reg("viewer")
        self.outsider = self.reg("outsider")
        self.project = self.svc.create_project(self.owner["id"], "Research Lab")
        self.join_project(self.project["id"], self.owner["id"], self.contributor, "contributor")
        self.join_project(self.project["id"], self.owner["id"], self.viewer, "viewer")

    def test_investigation_provenance_evidence_and_auto_report(self):
        inv = self.svc.run_investigation(
            self.contributor["id"], self.project["id"], "engineering",
            seed=3, n_candidates=8, adaptive=False, title="Bridge study")
        self.assertEqual(inv["project_id"], self.project["id"])
        self.assertEqual(inv["initiator"]["id"], self.contributor["id"])
        self.assertTrue(inv["execution_id"])
        self.assertEqual(inv["domain"], "engineering")
        self.assertEqual(inv["status"], "completed")
        self.assertIn(inv["validation_status"],
                      ("evaluator_validated", "abstained", "unvalidated"))
        self.assertFalse(inv["ai_assisted"])
        self.assertEqual(inv["config"]["seed"], 3)
        self.assertEqual(inv["config"]["n_candidates"], 8)
        self.assertEqual(inv["config"]["title"], "Bridge study")
        self.assertEqual(inv["config"]["model"], None)
        self.assertIn("final", inv["result"])
        self.assertIn("evidence", inv["result"])
        self.assertEqual(inv["result"]["run_id"], inv["execution_id"])
        self.assertIn("evidence", inv["evidence"])
        self.assertIn("final", inv["evidence"])
        # Linked report artifact with provenance metadata.
        self.assertTrue(inv["artifact_id"])
        report = self.svc.get_artifact(self.owner["id"], inv["artifact_id"])
        self.assertEqual(report["artifact_type"], "report")
        self.assertEqual(report["metadata"]["investigation_id"], inv["id"])
        self.assertEqual(report["metadata"]["execution_id"], inv["execution_id"])
        self.assertEqual(report["metadata"]["validation_status"], inv["validation_status"])
        # Listed and viewable by project members, hidden from outsiders/anonymous.
        listed = self.svc.list_investigations(self.viewer["id"], self.project["id"])
        self.assertEqual([i["id"] for i in listed["investigations"]], [inv["id"]])
        self.assertEqual(self.svc.get_investigation(self.viewer["id"], inv["id"])["id"],
                         inv["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_investigation(self.outsider["id"], inv["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_investigation(None, inv["id"])
        with self.assertRaises(NotFoundError):
            self.svc.list_investigations(self.outsider["id"], self.project["id"])
        # Viewer cannot run.
        with self.assertRaises(ForbiddenError):
            self.svc.run_investigation(self.viewer["id"], self.project["id"],
                                       "engineering", n_candidates=5)
        # Activity recorded.
        actions = [e["action"] for e in
                   self.svc.get_project_activity(self.owner["id"], self.project["id"])["events"]]
        self.assertIn("investigation.completed", actions)

    def test_parent_investigation_must_be_in_same_project(self):
        first = self.svc.run_investigation(self.owner["id"], self.project["id"],
                                           "engineering", seed=1, n_candidates=5)
        child = self.svc.run_investigation(
            self.owner["id"], self.project["id"], "engineering", seed=2,
            n_candidates=5, parent_investigation_ids=[first["id"]])
        self.assertEqual(child["parent_investigation_ids"], [first["id"]])
        other_project = self.svc.create_project(self.owner["id"], "Other Lab")
        other_inv = self.svc.run_investigation(self.owner["id"], other_project["id"],
                                               "engineering", seed=1, n_candidates=5)
        with self.assertRaises(NotFoundError):
            self.svc.run_investigation(
                self.owner["id"], self.project["id"], "engineering", seed=1,
                n_candidates=5, parent_investigation_ids=[other_inv["id"]])
        with self.assertRaises(ValidationError):
            self.svc.run_investigation(
                self.owner["id"], self.project["id"], "engineering", seed=1,
                n_candidates=5, parent_investigation_ids="not-a-list")

    def test_investigation_config_validation(self):
        with self.assertRaises(ValidationError):
            self.svc.run_investigation(self.owner["id"], self.project["id"], "nonsense")
        with self.assertRaises(ValidationError):
            self.svc.run_investigation(self.owner["id"], self.project["id"], "engineering",
                                       n_candidates=0)
        with self.assertRaises(ValidationError):
            self.svc.run_investigation(self.owner["id"], self.project["id"], "engineering",
                                       n_candidates=501)
        with self.assertRaises(ValidationError):
            self.svc.run_investigation(self.owner["id"], self.project["id"], "engineering",
                                       seed="x")
        with self.assertRaises(ValidationError):
            self.svc.run_investigation(self.owner["id"], self.project["id"], "engineering",
                                       tolerance=-1.0)
        with self.assertRaises(ValidationError):
            self.svc.run_investigation(self.owner["id"], self.project["id"], "engineering",
                                       adaptive="yes")
        with self.assertRaises(ValidationError):
            self.svc.run_investigation(self.owner["id"], self.project["id"], "engineering",
                                       model="gpt-unknown")

    def test_mock_model_is_advisory_and_marked(self):
        inv = self.svc.run_investigation(
            self.owner["id"], self.project["id"], "engineering", seed=1,
            n_candidates=8, model="mock")
        self.assertTrue(inv["ai_assisted"])
        model_info = inv["result"]["extensions"]["model"]
        self.assertTrue(model_info["executed"])
        self.assertTrue(model_info["mock"])
        # AI assistance is advisory and must not overwrite evaluator validation.
        self.assertIn(inv["validation_status"],
                      ("evaluator_validated", "abstained", "unvalidated"))
        self.assertIn("ai_assistance", inv["result"]["extensions"])
        self.assertTrue(inv["result"]["extensions"]["ai_assistance"])

    def test_private_project_sharing_is_denied_and_never_leaks(self):
        private_inv = self.svc.run_investigation(
            self.owner["id"], self.project["id"], "engineering", seed=1, n_candidates=5)
        with self.assertRaises(ForbiddenError):
            self.svc.share_investigation(self.owner["id"], private_inv["id"], True)
        with self.assertRaises(NotFoundError):
            self.svc.get_public_investigation(private_inv["id"])
        # Even if someone flips the DB flag, private project must never be public.
        with self.svc.db.transaction() as conn:
            conn.execute("UPDATE investigations SET shared_public = 1 WHERE id = ?",
                         (private_inv["id"],))
        with self.assertRaises(NotFoundError):
            self.svc.get_public_investigation(private_inv["id"])
        # Discovery, public artifact, activity, comments all hide the private project.
        self.assertNotIn("Research Lab",
                         [p["name"] for p in self.svc.discover_projects()["projects"]])
        with self.assertRaises(NotFoundError):
            self.svc.get_artifact(None, private_inv["artifact_id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_project(None, self.project["id"])

    def test_public_sharing_requires_public_project_and_admin_and_toggles(self):
        public_project = self.svc.create_project(
            self.owner["id"], "Open Investigation", "Public work", "public",
            category="Science")
        self.join_project(public_project["id"], self.owner["id"], self.contributor, "contributor")
        inv = self.svc.run_investigation(self.contributor["id"], public_project["id"],
                                         "engineering", seed=2, n_candidates=8)
        # Contributor cannot share; owner can.
        with self.assertRaises(ForbiddenError):
            self.svc.share_investigation(self.contributor["id"], inv["id"], True)
        with self.assertRaises(NotFoundError):
            self.svc.get_public_investigation(inv["id"])
        shared = self.svc.share_investigation(self.owner["id"], inv["id"], True)
        self.assertTrue(shared["shared_public"])
        public_view = self.svc.get_public_investigation(inv["id"])
        self.assertEqual(public_view["id"], inv["id"])
        self.assertEqual(public_view["project"]["slug"], public_project["slug"])
        self.assertIn("final", public_view)
        self.assertIn("evidence", public_view)
        # Public response must not contain private account fields or raw secrets.
        dumped = json.dumps(public_view)
        for forbidden in ("password_hash", "password_salt", "token_hash",
                          "bob@example.com", "owner@example.com"):
            self.assertNotIn(forbidden, dumped)
        self.assertNotIn("email", public_view["initiator"])
        # Unshare immediately removes public access.
        unshared = self.svc.share_investigation(self.owner["id"], inv["id"], False)
        self.assertFalse(unshared["shared_public"])
        with self.assertRaises(NotFoundError):
            self.svc.get_public_investigation(inv["id"])
        # Archived public project cannot share and revokes public access.
        self.svc.share_investigation(self.owner["id"], inv["id"], True)
        self.svc.archive_project(self.owner["id"], public_project["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_public_investigation(inv["id"])
        self.svc.restore_project(self.owner["id"], public_project["id"])
        self.assertEqual(self.svc.get_public_investigation(inv["id"])["id"], inv["id"])
        with self.assertRaises(ValidationError):
            self.svc.share_investigation(self.owner["id"], inv["id"], "yes")

    def test_public_project_with_private_target_artifacts_stays_scoped(self):
        public_project = self.svc.create_project(
            self.owner["id"], "Public Hub", visibility="public")
        private_project = self.svc.create_project(
            self.owner["id"], "Private Wing", visibility="private")
        public_inv = self.svc.run_investigation(self.owner["id"], public_project["id"],
                                                "engineering", seed=1, n_candidates=5)
        private_inv = self.svc.run_investigation(self.owner["id"], private_project["id"],
                                                 "engineering", seed=1, n_candidates=5)
        self.svc.share_investigation(self.owner["id"], public_inv["id"], True)
        self.assertEqual(self.svc.get_public_investigation(public_inv["id"])["id"],
                         public_inv["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_public_investigation(private_inv["id"])
        # Public project's auto report is readable anonymously; private wing's is not.
        self.assertEqual(self.svc.get_artifact(None, public_inv["artifact_id"])["artifact_type"],
                         "report")
        with self.assertRaises(NotFoundError):
            self.svc.get_artifact(None, private_inv["artifact_id"])


class TestAPIAndHTTPWorkflow(PlatformTestCase):
    def test_health_metadata_and_error_handling(self):
        status, data, headers = self.call("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["schema_version"], 22)
        self.assertIn("Content-Security-Policy", headers)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        status, domains, _ = self.call("GET", "/api/domains")
        self.assertEqual(status, 200)
        self.assertIn("engineering", {d["name"] for d in domains["domains"]})
        status, models, _ = self.call("GET", "/api/models")
        self.assertEqual(status, 200)
        self.assertIn("adapters", models)
        status, data, _ = self.call("GET", "/api/nope")
        self.assertEqual(status, 404)
        self.assertEqual(data["error"]["code"], "not_found")
        status, data, _ = self.call("DELETE", "/api/health")
        self.assertEqual(status, 405)
        status, data, _ = self.call("POST", "/api/auth/register", raw_body=b"{bad json")
        self.assertEqual(status, 400)
        status, data, _ = self.call("POST", "/api/auth/register", raw_body=b"[]")
        self.assertEqual(status, 400)
        status, data, _ = self.call("GET", "/api/projects")
        self.assertEqual(status, 401)
        status, data, _ = self.call("GET", "/api/projects", token="invalid-token")
        self.assertEqual(status, 401)
        status, data, _ = self.call("GET", "/api/projects/../secrets")
        self.assertEqual(status, 404)

    def test_full_end_to_end_workflow_via_api(self):
        # Register three users.
        status, alice, _ = self.call("POST", "/api/auth/register", body={
            "username": "alice", "email": "alice@example.com",
            "password": "password123", "display_name": "Alice"})
        self.assertEqual(status, 201)
        status, bob, _ = self.call("POST", "/api/auth/register", body={
            "username": "bob", "email": "bob@example.com", "password": "password123"})
        self.assertEqual(status, 201)
        status, carol, _ = self.call("POST", "/api/auth/register", body={
            "username": "carol", "email": "carol@example.com", "password": "password123"})
        self.assertEqual(status, 201)
        at, bt, ct = alice["token"], bob["token"], carol["token"]
        # Spoofed user id in registration body is ignored.
        status, spoof, _ = self.call("POST", "/api/auth/register", body={
            "username": "dave", "email": "dave@example.com", "password": "password123",
            "id": alice["user"]["id"], "role": "owner"})
        self.assertEqual(status, 201)
        self.assertNotEqual(spoof["user"]["id"], alice["user"]["id"])
        # Login + me.
        status, login, _ = self.call("POST", "/api/auth/login", body={
            "identifier": "alice", "password": "password123"})
        self.assertEqual(status, 200)
        status, me, _ = self.call("GET", "/api/auth/me", token=login["token"])
        self.assertEqual(status, 200)
        self.assertEqual(me["user"]["username"], "alice")
        self.assertTrue(me["user"]["is_self"])
        # Organization + team + invites.
        status, org, _ = self.call("POST", "/api/organizations", token=at, body={
            "name": "Global Lab", "description": "Research"})
        self.assertEqual(status, 201)
        status, team, _ = self.call("POST", "/api/organizations/%s/teams" % org["id"],
                                    token=at, body={"name": "Alpha Team"})
        self.assertEqual(status, 201)
        status, inv, _ = self.call("POST", "/api/teams/%s/invitations" % team["id"],
                                   token=at, body={"email": "bob@example.com",
                                                   "role": "contributor"})
        self.assertEqual(status, 201)
        self.assertIn("token", inv)
        status, accepted, _ = self.call("POST", "/api/invitations/accept", token=bt,
                                        body={"token": inv["token"]})
        self.assertEqual(status, 200)
        self.assertTrue(accepted["accepted"])
        self.assertEqual(accepted["role"], "contributor")
        status, inv2, _ = self.call("POST", "/api/organizations/%s/invitations" % org["id"],
                                    token=at, body={"email": "carol@example.com",
                                                    "role": "viewer"})
        self.assertEqual(status, 201)
        status, _, _ = self.call("POST", "/api/invitations/accept", token=ct,
                                 body={"token": inv2["token"]})
        self.assertEqual(status, 200)
        # Project with team visibility.
        status, project, _ = self.call("POST", "/api/projects", token=at, body={
            "name": "Fusion Grid", "description": "Energy problem",
            "visibility": "team", "org_id": org["id"], "team_id": team["id"],
            "category": "Energy", "tags": "fusion,grid"})
        self.assertEqual(status, 201)
        pid = project["id"]
        self.assertEqual(project["visibility"], "team")
        # Carol (org viewer, not team) cannot see team project; bob (team member) can.
        status, _, _ = self.call("GET", "/api/projects/" + pid, token=ct)
        self.assertEqual(status, 404)
        status, pv, _ = self.call("GET", "/api/projects/" + pid, token=bt)
        self.assertEqual(status, 200)
        self.assertEqual(pv["permissions"]["role"], "viewer")
        # Bob (team contributor) can invite himself? No: add bob as explicit contributor.
        status, pinv, _ = self.call("POST", "/api/projects/%s/invitations" % pid,
                                    token=at, body={"email": "bob@example.com",
                                                    "role": "contributor"})
        self.assertEqual(status, 201)
        status, _, _ = self.call("POST", "/api/invitations/accept", token=bt,
                                 body={"token": pinv["token"]})
        self.assertEqual(status, 200)
        # Alice uploads a file artifact via base64 API.
        file_bytes = b"measurement,value\nfusion,42\n"
        status, art, _ = self.call("POST", "/api/projects/%s/artifacts" % pid, token=at,
                                   body={
            "artifact_type": "dataset", "title": "Measurements",
            "description": "Raw dataset",
            "filename": "measurements.csv",
            "content_base64": base64.b64encode(file_bytes).decode("ascii"),
            "metadata": {"unit": "MW"}})
        self.assertEqual(status, 201)
        self.assertEqual(art["current_version"], 1)
        status, dl, dl_headers = self.call("GET", "/api/files/%s/download" % art["file"]["id"],
                                           token=bt)
        self.assertEqual(status, 200)
        self.assertEqual(dl, file_bytes)
        self.assertIn("attachment;", dl_headers["Content-Disposition"])
        # Invalid uploads rejected over API.
        status, err, _ = self.call("POST", "/api/projects/%s/artifacts" % pid, token=at,
                                   body={"artifact_type": "file", "title": "Bad",
                                         "filename": "evil.exe",
                                         "content_base64": base64.b64encode(b"x").decode()})
        self.assertEqual(status, 400)
        status, err, _ = self.call("POST", "/api/projects/%s/artifacts" % pid, token=at,
                                   body={"artifact_type": "document", "title": "Bad",
                                         "content_base64": "!!!not-base64!!!"})
        self.assertEqual(status, 400)
        status, err, _ = self.call("POST", "/api/projects/%s/artifacts" % pid, token=ct,
                                   body={"artifact_type": "document", "title": "No access"})
        self.assertEqual(status, 404)
        # Bob creates a new version; alice's stale base conflicts with 409.
        status, art_v2, _ = self.call("PATCH", "/api/artifacts/" + art["id"], token=bt,
                                      body={"base_version": 1, "title": "Measurements v2",
                                            "change_message": "rename"})
        self.assertEqual(status, 200)
        self.assertEqual(art_v2["current_version"], 2)
        status, conflict, _ = self.call("PATCH", "/api/artifacts/" + art["id"], token=at,
                                        body={"base_version": 1, "title": "Lost"})
        self.assertEqual(status, 409)
        self.assertEqual(conflict["error"]["code"], "version_conflict")
        # Version compare and restore.
        status, versions, _ = self.call("GET", "/api/artifacts/%s/versions" % art["id"],
                                        token=bt)
        self.assertEqual(status, 200)
        self.assertEqual(versions["current_version"], 2)
        status, cmp, _ = self.call(
            "GET", "/api/artifacts/%s/versions/compare?v1=1&v2=2" % art["id"], token=bt)
        self.assertEqual(status, 200)
        self.assertTrue(cmp["title_changed"])
        status, restored, _ = self.call("POST", "/api/artifacts/%s/restore" % art["id"],
                                        token=bt, body={"version": 1, "base_version": 2})
        self.assertEqual(status, 200)
        self.assertEqual(restored["current_version"], 3)
        # Discussion + comment + mention with spoofed author ignored.
        status, disc, _ = self.call("POST", "/api/projects/%s/discussions" % pid, token=bt,
                                    body={"title": "Kickoff", "body": "Hello @alice"})
        self.assertEqual(status, 201)
        status, comment, _ = self.call("POST", "/api/comments", token=bt, body={
            "target_type": "discussion", "target_id": disc["id"], "body": "My comment",
            "author_id": alice["user"]["id"]})
        self.assertEqual(status, 201)
        self.assertEqual(comment["author"]["id"], bob["user"]["id"])
        status, disc_detail, _ = self.call("GET", "/api/discussions/" + disc["id"], token=at)
        self.assertEqual(status, 200)
        self.assertEqual(disc_detail["comments"][0]["author"]["username"], "bob")
        # Carol still has no access to the team project's discussion.
        status, _, _ = self.call("GET", "/api/discussions/" + disc["id"], token=ct)
        self.assertEqual(status, 404)
        # Task assignment and status update.
        status, task, _ = self.call("POST", "/api/projects/%s/tasks" % pid, token=at,
                                    body={"title": "Run validation",
                                          "assignee_id": bob["user"]["id"]})
        self.assertEqual(status, 201)
        status, task2, _ = self.call("PATCH", "/api/tasks/" + task["id"], token=bt,
                                     body={"status": "done"})
        self.assertEqual(status, 200)
        self.assertEqual(task2["status"], "done")
        # Run investigation and fetch it.
        status, inv, _ = self.call("POST", "/api/projects/%s/investigations" % pid,
                                   token=bt, body={"domain": "engineering", "seed": 1,
                                                   "n_candidates": 8,
                                                   "title": "Fusion study"})
        self.assertEqual(status, 201)
        self.assertIn("execution_id", inv)
        status, inv_detail, _ = self.call("GET", "/api/investigations/" + inv["id"],
                                          token=bt)
        self.assertEqual(status, 200)
        self.assertEqual(inv_detail["result"]["run_id"], inv_detail["execution_id"])
        # Carol is an org viewer but not a team member or project member: hidden.
        status, _, _ = self.call("GET", "/api/investigations/" + inv["id"], token=ct)
        self.assertEqual(status, 404)
        # Review workflow.
        status, review, _ = self.call("POST", "/api/projects/%s/reviews" % pid, token=bt,
                                      body={"target_type": "artifact", "target_id": art["id"],
                                            "reviewer_id": alice["user"]["id"]})
        self.assertEqual(status, 201)
        status, decided, _ = self.call("POST", "/api/reviews/%s/decision" % review["id"],
                                       token=at, body={"decision": "approved",
                                                       "comment": "Verified"})
        self.assertEqual(status, 200)
        self.assertEqual(decided["status"], "approved")
        # Notifications for alice include task/review/mention items.
        status, notes, _ = self.call("GET", "/api/notifications?unread=true", token=at)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(notes["unread_count"], 1)
        # Activity.
        status, activity, _ = self.call("GET", "/api/projects/%s/activity" % pid, token=at)
        self.assertEqual(status, 200)
        actions = [e["action"] for e in activity["events"]]
        for expected in ("project.created", "artifact.created", "artifact.version_created",
                         "discussion.created", "comment.created", "task.created",
                         "investigation.completed", "review.requested", "review.decided"):
            self.assertIn(expected, actions)
        # Make public, share investigation publicly, and verify anonymous access.
        status, updated, _ = self.call("PATCH", "/api/projects/" + pid, token=at,
                                       body={"visibility": "public"})
        self.assertEqual(status, 200)
        self.assertEqual(updated["visibility"], "public")
        status, discover, _ = self.call("GET", "/api/discover/projects?q=Fusion")
        self.assertEqual(status, 200)
        self.assertEqual([p["name"] for p in discover["projects"]], ["Fusion Grid"])
        status, anon_project, _ = self.call("GET", "/api/projects/" + pid)
        self.assertEqual(status, 200)
        self.assertEqual(anon_project["name"], "Fusion Grid")
        status, anon_art, _ = self.call("GET", "/api/artifacts/" + art["id"])
        self.assertEqual(status, 200)
        # Investigation is NOT public until explicitly shared.
        status, _, _ = self.call("GET", "/api/public/investigations/" + inv["id"])
        self.assertEqual(status, 404)
        status, shared, _ = self.call("POST", "/api/investigations/%s/share" % inv["id"],
                                      token=at, body={"share_public": True})
        self.assertEqual(status, 200)
        self.assertTrue(shared["shared_public"])
        status, pub_inv, _ = self.call("GET", "/api/public/investigations/" + inv["id"])
        self.assertEqual(status, 200)
        self.assertEqual(pub_inv["id"], inv["id"])
        self.assertNotIn("email", pub_inv["initiator"])
        # Private project data never appears in discovery or anonymous access.
        status, private, _ = self.call("POST", "/api/projects", token=at, body={
            "name": "Hidden Project", "visibility": "private"})
        self.assertEqual(status, 201)
        status, secret_art, _ = self.call(
            "POST", "/api/projects/%s/artifacts" % private["slug"], token=at,
            body={"artifact_type": "document", "title": "Secret", "content_text": "x"})
        self.assertEqual(status, 201)
        status, _, _ = self.call("GET", "/api/artifacts/" + secret_art["id"])
        self.assertEqual(status, 404)
        status, _, _ = self.call("GET", "/api/projects/" + private["id"])
        self.assertEqual(status, 404)
        status, discover, _ = self.call("GET", "/api/discover/projects?q=Hidden")
        self.assertEqual(discover["projects"], [])
        # Logout revokes token.
        status, _, _ = self.call("POST", "/api/auth/logout", token=login["token"], body={})
        self.assertEqual(status, 200)
        status, _, _ = self.call("GET", "/api/auth/me", token=login["token"])
        self.assertEqual(status, 401)

    def test_api_static_web_app_and_http_server(self):
        httpd, svc = create_server(port=0, service=self.svc)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = "http://127.0.0.1:%d" % port

        def http_get(path):
            with opener.open(base + path) as resp:
                return resp.status, dict(resp.headers), resp.read()

        def http_json(method, path, body=None, token=None):
            data = json.dumps(body).encode("utf-8") if body is not None else None
            req = urllib.request.Request(base + path, data=data, method=method)
            req.add_header("Content-Type", "application/json")
            if token:
                req.add_header("Authorization", "Bearer " + token)
            try:
                with opener.open(req) as resp:
                    return resp.status, dict(resp.headers), json.loads(resp.read().decode())
            except urllib.error.HTTPError as exc:
                return exc.code, dict(exc.headers), json.loads(exc.read().decode())

        try:
            status, headers, body = http_get("/")
            self.assertEqual(status, 200)
            html = body.decode("utf-8")
            self.assertIn("CHAOSMIND", html)
            self.assertIn("/static/app.js", html)
            self.assertIn("Content-Security-Policy", headers)
            status, headers, js = http_get("/static/app.js")
            self.assertEqual(status, 200)
            self.assertIn("/api/auth/login", js.decode("utf-8"))
            status, headers, css = http_get("/static/styles.css")
            self.assertEqual(status, 200)
            self.assertIn(".topbar", css.decode("utf-8"))
            status, headers, health = http_get("/api/health")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(health)["status"], "ok")
            # Register, login, create project over real HTTP.
            status, _, reg = http_json("POST", "/api/auth/register", {
                "username": "httpalice", "email": "httpalice@example.com",
                "password": "password123"})
            self.assertEqual(status, 201)
            token = reg["token"]
            status, _, proj = http_json("POST", "/api/projects", {
                "name": "HTTP Project", "visibility": "public"}, token=token)
            self.assertEqual(status, 201)
            status, _, disc = http_get("/api/discover/projects?q=HTTP")
            self.assertEqual([p["name"] for p in json.loads(disc)["projects"]],
                             ["HTTP Project"])
            # Spoofed body id ignored over HTTP too.
            status, _, other = http_json("POST", "/api/projects", {
                "name": "Spoof Attempt", "owner_id": "someone-else"}, token=token)
            self.assertEqual(status, 201)
            self.assertEqual(other["owner"]["username"], "httpalice")
            # Static traversal rejected.
            try:
                opener.open(base + "/static/../api.py")
                self.fail("traversal should not be served")
            except urllib.error.HTTPError as exc:
                self.assertEqual(exc.code, 404)
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)

    def test_python_310_static_syntax_compatibility(self):
        root = pathlib.Path(__file__).resolve().parents[1] / "src" / "chaosmind" / "collab"
        files = list(root.glob("*.py")) + [root / "static" / "index.html"]
        py_files = list(root.glob("*.py"))
        self.assertGreaterEqual(len(py_files), 14)
        for path in py_files:
            source = path.read_text(encoding="utf-8")
            ast.parse(source, filename=str(path), feature_version=(3, 10))
        self.assertTrue((root / "static" / "app.js").exists())
        self.assertTrue((root / "static" / "styles.css").exists())


def at_user_id(user):
    return user["id"]


if __name__ == "__main__":
    unittest.main()
