"""Tests for the Phase 14 investigation lifecycle engine."""

import json
import os
import sqlite3
import tempfile
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.errors import (
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from chaosmind.collab.migrations import MIGRATIONS
from tests.test_phase12_workspace_api import WorkspaceAPITests
from tests.test_phase12_workspaces import WorkspaceTestCase


SCHEMA_MIGRATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
)

USER_SQL = (
    "INSERT INTO users (id, username, email, display_name, bio, "
    "password_hash, password_salt, password_iterations, is_active, "
    "created_at, updated_at) VALUES "
    "('user-1', 'u1', 'u1@x', 'User One', '', 'h', 's', 0, 1, "
    "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
)

PROJECT_SQL = (
    "INSERT INTO projects (id, slug, name, description, owner_id, "
    "org_id, team_id, visibility, status, category, tags_json, "
    "created_at, updated_at, archived_at) VALUES "
    "('proj-1', 'p1', 'P1', 'd', 'user-1', NULL, NULL, 'private', "
    "'active', NULL, '[]', '2026-01-01T00:00:00Z', "
    "'2026-01-01T00:00:00Z', NULL)"
)

INVESTIGATION_SQL = (
    "INSERT INTO investigations (id, project_id, initiator_id, "
    "execution_id, domain, status, result_json, created_at, updated_at, "
    "title, question, lifecycle_state) VALUES "
    "(?, 'proj-1', 'user-1', ?, 'engineering', ?, '{}', "
    "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', "
    "'Thermal study', 'Why does cell 3 overheat?', ?)"
)

STATUS_FOR = {
    "draft": "pending",
    "active": "active",
    "concluded": "completed",
    "cancelled": "cancelled",
    "archived": "archived",
}


class LifecycleServiceTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.project = self._create_project(
            self.alice, "Lifecycle Project", org_id=self.org["id"])

    def _create(self, **kwargs):
        payload = {"title": "Thermal study",
                   "question": "Why does cell 3 overheat?"}
        payload.update(kwargs)
        return self.svc.create_investigation_record(
            self.alice["id"], self.project["id"], **payload)

    def _join_project(self, user, role):
        inv = self.svc.invite_project_member(
            self.alice["id"], self.project["id"], user["email"], role)
        self.svc.accept_invitation(user["id"], inv["token"])

    def _transition(self, record, to_state, reason=None, actor=None):
        actor = actor or self.alice
        return self.svc.transition_investigation_record(
            record["id"], self.project["id"], actor["id"], to_state,
            reason=reason)

    def _events(self, record):
        return self.svc.list_investigation_lifecycle_events(
            self.alice["id"], record["id"])

    def test_every_allowed_transition_succeeds_with_matching_status(self):
        cases = (
            ("draft", "active", None),
            ("draft", "cancelled", "cancel it"),
            ("draft", "archived", "archive it"),
            ("active", "concluded", None),
            ("active", "cancelled", "cancel it"),
            ("active", "archived", "archive it"),
            ("concluded", "active", "reopen it"),
            ("concluded", "archived", "archive it"),
            ("cancelled", "active", "reopen it"),
            ("cancelled", "archived", "archive it"),
        )
        for start, to_state, reason in cases:
            rec = self._create(lifecycle_state=start)
            self.assertEqual(rec["lifecycle_state"], start)
            self.assertEqual(rec["status"], STATUS_FOR[start])
            result = self._transition(rec, to_state, reason=reason)
            self.assertEqual(result["lifecycle_state"], to_state)
            self.assertEqual(result["status"], STATUS_FOR[to_state])
            stored = self.svc.get_investigation_record(
                self.alice["id"], rec["id"])
            self.assertEqual(stored["lifecycle_state"], to_state)
            self.assertEqual(stored["status"], STATUS_FOR[to_state])
            if to_state == "archived":
                self.assertIsNotNone(stored["archived_at"])
            else:
                self.assertIsNone(stored["archived_at"])
            with self.svc.db.transaction() as conn:
                row = conn.execute(
                    "SELECT status, lifecycle_state FROM investigations "
                    "WHERE id = ?", (rec["id"],)).fetchone()
                self.assertEqual(row["status"], STATUS_FOR[to_state])
                self.assertEqual(row["lifecycle_state"], to_state)

    def test_archived_restore_returns_to_state_before_archiving(self):
        for start, reason in (("active", "archive it"),
                              ("concluded", "archive it"),
                              ("cancelled", "archive it"),
                              ("draft", "archive it")):
            rec = self._create(lifecycle_state=start)
            archived = self._transition(rec, "archived", reason=reason)
            self.assertEqual(archived["lifecycle_state"], "archived")
            wrong = "concluded" if start != "concluded" else "active"
            with self.assertRaises(ValidationError):
                self._transition(archived, wrong, reason="restore it")
            restored = self._transition(
                archived, start, reason="restore it")
            self.assertEqual(restored["lifecycle_state"], start)
            self.assertEqual(restored["status"], STATUS_FOR[start])
            self.assertIsNone(restored["archived_at"])

    def test_disallowed_transitions_are_refused_and_change_nothing(self):
        cases = (
            ("draft", "concluded", "try it"),
            ("active", "draft", "try it"),
            ("concluded", "cancelled", "try it"),
            ("cancelled", "concluded", "try it"),
            ("concluded", "draft", "try it"),
            ("cancelled", "draft", "try it"),
            ("draft", "draft", "try it"),
            ("active", "active", "try it"),
            ("concluded", "concluded", "try it"),
            ("cancelled", "cancelled", "try it"),
        )
        for start, to_state, reason in cases:
            rec = self._create(lifecycle_state=start)
            before = self._events(rec)["total"]
            with self.assertRaises(ValidationError):
                self._transition(rec, to_state, reason=reason)
            stored = self.svc.get_investigation_record(
                self.alice["id"], rec["id"])
            self.assertEqual(stored["lifecycle_state"], start)
            self.assertEqual(stored["status"], STATUS_FOR[start])
            self.assertEqual(self._events(rec)["total"], before)
        rec = self._create(lifecycle_state="active")
        archived = self._transition(rec, "archived", reason="archive it")
        with self.assertRaises(ValidationError):
            self._transition(archived, "archived", reason="restore it")
        with self.assertRaises(ValidationError):
            self._transition(archived, "concluded", reason="restore it")
        stored = self.svc.get_investigation_record(
            self.alice["id"], rec["id"])
        self.assertEqual(stored["lifecycle_state"], "archived")
        self.assertEqual(self._events(rec)["total"], 1)
        with self.assertRaises(ValidationError):
            self._transition(rec, "bogus", reason="try it")

    def test_run_investigation_is_concluded_from_birth(self):
        inv = self.svc.run_investigation(
            self.alice["id"], self.project["id"], "engineering",
            seed=0, n_candidates=5)
        record = self.svc.get_investigation_record(
            self.alice["id"], inv["id"])
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["lifecycle_state"], "concluded")
        self.assertEqual(inv["status"], "completed")
        with self.svc.db.transaction() as conn:
            row = conn.execute(
                "SELECT status, lifecycle_state FROM investigations "
                "WHERE id = ?", (inv["id"],)).fetchone()
            self.assertEqual(row["status"], "completed")
            self.assertEqual(row["lifecycle_state"], "concluded")

    def test_viewer_is_refused_every_transition(self):
        self._join_project(self.bob, "viewer")
        for start, to_state, reason in (
                ("draft", "active", None),
                ("active", "concluded", None),
                ("active", "cancelled", "cancel it"),
                ("active", "archived", "archive it")):
            rec = self._create(lifecycle_state=start)
            with self.assertRaises(ForbiddenError):
                self._transition(rec, to_state, reason=reason,
                                 actor=self.bob)
            stored = self.svc.get_investigation_record(
                self.alice["id"], rec["id"])
            self.assertEqual(stored["lifecycle_state"], start)
            self.assertEqual(self._events(rec)["total"], 0)

    def test_contributor_has_only_two_transitions(self):
        self._join_project(self.bob, "contributor")
        rec = self._create()
        started = self._transition(rec, "active", actor=self.bob)
        self.assertEqual(started["lifecycle_state"], "active")
        self.assertEqual(started["status"], "active")
        for to_state, reason in (("cancelled", "cancel it"),
                                 ("archived", "archive it")):
            with self.assertRaises(ForbiddenError):
                self._transition(rec, to_state, reason=reason,
                                 actor=self.bob)
        concluded = self._transition(rec, "concluded", actor=self.bob)
        self.assertEqual(concluded["lifecycle_state"], "concluded")
        self.assertEqual(concluded["status"], "completed")
        with self.assertRaises(ForbiddenError):
            self._transition(rec, "active", reason="reopen it",
                             actor=self.bob)
        stored = self.svc.get_investigation_record(
            self.alice["id"], rec["id"])
        self.assertEqual(stored["lifecycle_state"], "concluded")

    def test_admin_can_reopen_cancel_archive_and_restore(self):
        self._join_project(self.carol, "admin")
        rec = self._create(lifecycle_state="active")
        cancelled = self._transition(
            rec, "cancelled", reason="cancel it", actor=self.carol)
        self.assertEqual(cancelled["lifecycle_state"], "cancelled")
        reopened = self._transition(
            rec, "active", reason="reopen it", actor=self.carol)
        self.assertEqual(reopened["lifecycle_state"], "active")
        concluded = self._transition(rec, "concluded", actor=self.carol)
        self.assertEqual(concluded["lifecycle_state"], "concluded")
        reopened = self._transition(
            rec, "active", reason="reopen it", actor=self.carol)
        self.assertEqual(reopened["lifecycle_state"], "active")
        archived = self._transition(
            rec, "archived", reason="archive it", actor=self.carol)
        self.assertEqual(archived["lifecycle_state"], "archived")
        restored = self._transition(
            archived, "active", reason="restore it", actor=self.carol)
        self.assertEqual(restored["lifecycle_state"], "active")
        self.assertEqual(restored["status"], "active")

    def test_outsider_gets_not_found(self):
        dave = self._reg("dave")
        rec = self._create()
        with self.assertRaises(NotFoundError):
            self._transition(rec, "active", actor=dave)
        with self.assertRaises(NotFoundError):
            self.svc.list_investigation_lifecycle_events(
                dave["id"], rec["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_investigation_lifecycle_state(dave["id"], rec["id"])
        with self.assertRaises(NotFoundError):
            self.svc.transition_investigation_record(
                "missing-record", self.project["id"], self.alice["id"],
                "active")
        with self.assertRaises(ValidationError):
            self._transition(rec, "bogus")
        self.assertEqual(self._events(rec)["total"], 0)

    def test_reason_rules(self):
        rec = self._create(lifecycle_state="active")
        with self.assertRaises(ValidationError):
            self._transition(rec, "cancelled")
        with self.assertRaises(ValidationError):
            self._transition(rec, "cancelled", reason="ab")
        with self.assertRaises(ValidationError):
            self._transition(rec, "cancelled", reason=" a b ")
        with self.assertRaises(ValidationError):
            self._transition(rec, "archived")
        with self.assertRaises(ValidationError):
            self._transition(rec, "archived", reason="  x  ")
        self.assertEqual(
            self.svc.get_investigation_record(
                self.alice["id"], rec["id"])["lifecycle_state"], "active")
        done = self._transition(rec, "concluded")
        self.assertEqual(done["lifecycle_state"], "concluded")
        with self.assertRaises(ValidationError):
            self._transition(rec, "active")
        with self.assertRaises(ValidationError):
            self._transition(rec, "active", reason="no")
        reopened = self._transition(rec, "active", reason="reopen now")
        self.assertEqual(reopened["lifecycle_state"], "active")
        archived = self._transition(rec, "archived", reason="archive now")
        self.assertEqual(archived["lifecycle_state"], "archived")
        with self.assertRaises(ValidationError):
            self._transition(archived, "active")
        with self.assertRaises(ValidationError):
            self._transition(archived, "active", reason="ab")
        restored = self._transition(archived, "active", reason="restore now")
        self.assertEqual(restored["lifecycle_state"], "active")
        cancelled = self._transition(rec, "cancelled", reason=" cancel ")
        self.assertEqual(cancelled["lifecycle_state"], "cancelled")
        with self.assertRaises(ValidationError):
            self._transition(cancelled, "active")
        reopened = self._transition(cancelled, "active", reason="reopen it")
        self.assertEqual(reopened["lifecycle_state"], "active")
        draft = self._create()
        active = self._transition(draft, "active")
        self.assertEqual(active["lifecycle_state"], "active")
        self.assertEqual(self._events(draft)["total"], 1)
        self.assertIsNone(self._events(draft)["items"][0]["reason"])

    def test_history_rows_record_every_transition(self):
        rec = self._create()
        steps = (
            ("active", None),
            ("cancelled", "not needed"),
            ("active", "reopen now"),
            ("concluded", None),
            ("archived", "archive it"),
            ("concluded", "restore it"),
        )
        for to_state, reason in steps:
            self._transition(rec, to_state, reason=reason)
        events = self._events(rec)
        self.assertEqual(events["total"], len(steps))
        self.assertEqual(len(events["items"]), len(steps))
        expected_from = ["draft", "active", "cancelled", "active",
                         "concluded", "archived"]
        for item, (to_state, reason), from_state in zip(
                events["items"], steps, expected_from):
            self.assertEqual(item["investigation_id"], rec["id"])
            self.assertEqual(item["from_state"], from_state)
            self.assertEqual(item["to_state"], to_state)
            self.assertEqual(item["actor_id"], self.alice["id"])
            self.assertEqual(item["reason"], reason)
            self.assertTrue(item["created_at"])
            self.assertIsInstance(item["metadata"], dict)
        stamps = [item["created_at"] for item in events["items"]]
        self.assertEqual(stamps, sorted(stamps))
        with self.svc.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM investigation_lifecycle_events "
                "WHERE investigation_id = ? ORDER BY created_at ASC, rowid ASC",
                (rec["id"],)).fetchall()
            self.assertEqual(len(rows), len(steps))
            activity = conn.execute(
                "SELECT COUNT(*) AS n FROM activity_events "
                "WHERE action = 'investigation.transitioned' "
                "AND target_id = ?", (rec["id"],)).fetchone()["n"]
            self.assertEqual(activity, len(steps))

    def test_create_investigation_writes_activity(self):
        rec = self._create(title="Activity study")
        with self.svc.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM activity_events WHERE action = ? "
                "AND target_id = ?",
                ("investigation.created", rec["id"])).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor_id"], self.alice["id"])
        self.assertEqual(rows[0]["project_id"], self.project["id"])
        self.assertEqual(rows[0]["org_id"], self.org["id"])
        self.assertEqual(rows[0]["target_type"], "investigation")

    def test_update_refuses_direct_lifecycle_change(self):
        rec = self._create()
        with self.assertRaises(ValidationError) as ctx:
            self.svc.update_investigation_record(
                self.alice["id"], rec["id"], lifecycle_state="active")
        self.assertIn("transition", str(ctx.exception))
        stored = self.svc.get_investigation_record(
            self.alice["id"], rec["id"])
        self.assertEqual(stored["lifecycle_state"], "draft")
        self.assertEqual(stored["status"], "pending")
        self.assertEqual(self._events(rec)["total"], 0)
        state = self.svc.get_investigation_lifecycle_state(
            self.alice["id"], rec["id"])
        self.assertEqual(state, {"investigation_id": rec["id"],
                                 "lifecycle_state": "draft",
                                 "status": "pending"})


class LifecycleAPITests(WorkspaceAPITests):
    def setUp(self):
        super().setUp()
        self.project = self.svc.create_project(
            self.alice_id, "Lifecycle API Project", org_id=self.org["id"])
        self.rec = self.svc.create_investigation_record(
            self.alice_id, self.project["id"],
            "Thermal study", "Why does cell 3 overheat?")

    def _transition_path(self, investigation_id=None):
        return ("/api/projects/%s/investigation-records/%s/transition"
                % (self.project["id"], investigation_id or self.rec["id"]))

    def test_transition_and_events_routes(self):
        st, _, raw = self._post(
            self._transition_path(), {"to_state": "active"},
            token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["lifecycle_state"], "active")
        self.assertEqual(data["status"], "active")
        st, _, raw = self._get(
            "/api/investigation-records/%s/lifecycle-events" % self.rec["id"],
            token=self.alice_token)
        self.assertEqual(st, 200)
        events = json.loads(raw.decode("utf-8"))
        self.assertEqual(events["total"], 1)
        self.assertEqual(events["items"][0]["from_state"], "draft")
        self.assertEqual(events["items"][0]["to_state"], "active")
        self.assertEqual(events["items"][0]["actor_id"], self.alice_id)
        st, _, raw = self._post(
            self._transition_path(), {"to_state": "concluded"},
            token=self.alice_token)
        self.assertEqual(st, 200)
        st, _, raw = self._post(
            self._transition_path(), {"to_state": "active"},
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            self._transition_path(),
            {"to_state": "active", "reason": "reopen now"},
            token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["lifecycle_state"], "active")
        st, _, _ = self._post(
            self._transition_path(), {"to_state": "bogus"},
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, _ = self._post(
            self._transition_path(), {}, token=self.alice_token)
        self.assertEqual(st, 400)

    def test_transition_route_refuses_viewer_and_outsider(self):
        bob_id, bob_token = self._register("bob")
        inv = self.svc.invite_project_member(
            self.alice_id, self.project["id"], "bob@example.com", "viewer")
        self.svc.accept_invitation(bob_id, inv["token"])
        st, _, _ = self._post(
            self._transition_path(), {"to_state": "active"},
            token=bob_token)
        self.assertEqual(st, 403)
        dave_id, dave_token = self._register("dave")
        st, _, _ = self._post(
            self._transition_path(), {"to_state": "active"},
            token=dave_token)
        self.assertEqual(st, 404)
        st, _, _ = self._get(
            "/api/investigation-records/%s/lifecycle-events" % self.rec["id"],
            token=dave_token)
        self.assertEqual(st, 404)
        st, _, _ = self._get(
            "/api/investigation-records/%s/lifecycle-events" % self.rec["id"])
        self.assertEqual(st, 401)
        st, _, raw = self._get(
            "/api/investigation-records/%s/lifecycle-events" % self.rec["id"],
            token=bob_token)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw.decode("utf-8"))["total"], 0)

    def test_archive_route_needs_a_reason(self):
        st, _, _ = self._post(
            "/api/investigation-records/%s/archive" % self.rec["id"],
            {}, token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            "/api/investigation-records/%s/archive" % self.rec["id"],
            {"reason": "no longer needed"}, token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["lifecycle_state"], "archived")
        self.assertEqual(data["status"], "archived")
        st, _, raw = self._get(
            "/api/investigation-records/%s/lifecycle-events" % self.rec["id"],
            token=self.alice_token)
        self.assertEqual(st, 200)
        events = json.loads(raw.decode("utf-8"))
        self.assertEqual(events["total"], 1)
        self.assertEqual(events["items"][0]["reason"], "no longer needed")


class LifecycleMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _path(self, name):
        return os.path.join(self.tmp.name, name)

    def test_fresh_database_reaches_version_21(self):
        db = Database(self._path("fresh.sqlite"))
        try:
            self.assertEqual(db.schema_version(), 24)
            conn = db.connect()
            versions = [r[0] for r in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version")]
            self.assertEqual(versions, list(range(1, 25)))
            self.assertEqual(len(versions), len(set(versions)))
            columns = [r[1] for r in conn.execute(
                "PRAGMA table_info(investigation_lifecycle_events)")]
            self.assertEqual(columns, [
                "id", "investigation_id", "from_state", "to_state",
                "actor_id", "reason", "metadata_json", "created_at"])
            indexes = [r[2] for r in conn.execute(
                "PRAGMA index_info("
                "'idx_investigation_lifecycle_events_investigation_id')")]
            self.assertEqual(indexes, ["investigation_id", "created_at"])
            self.assertIsNotNone(conn.execute(
                "SELECT id FROM users WHERE id = 'system:migration-21'"
            ).fetchone())
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM investigation_lifecycle_events"
            ).fetchone()[0], 0)
        finally:
            db.close()

    def _build_version_20_database(self, path):
        conn = sqlite3.connect(path)
        try:
            conn.executescript(SCHEMA_MIGRATIONS_DDL)
            conn.commit()
            for version, name, sql in MIGRATIONS:
                if version > 20:
                    break
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))", (version, name))
            conn.commit()
            conn.execute(USER_SQL)
            conn.execute(PROJECT_SQL)
            conn.execute(INVESTIGATION_SQL,
                         ("inv-active", "exec-a", "active", "active"))
            conn.execute(INVESTIGATION_SQL,
                         ("inv-done", "exec-d", "completed", "concluded"))
            conn.commit()
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 20)
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn("investigation_lifecycle_events", tables)
            snapshot = {}
            for row in conn.execute(
                    "SELECT id, project_id, initiator_id, execution_id, "
                    "domain, status, lifecycle_state, title, question, "
                    "result_json, created_at, updated_at "
                    "FROM investigations ORDER BY id"):
                snapshot[row[0]] = tuple(row)
            return snapshot
        finally:
            conn.close()

    def test_upgrade_from_20_backfills_one_row_per_investigation(self):
        path = self._path("upgrade.sqlite")
        before = self._build_version_20_database(path)
        self.assertEqual(set(before.keys()), {"inv-active", "inv-done"})
        db = Database(path)
        try:
            self.assertEqual(db.schema_version(), 24)
            conn = db.connect()
            after = {}
            for row in conn.execute(
                    "SELECT id, project_id, initiator_id, execution_id, "
                    "domain, status, lifecycle_state, title, question, "
                    "result_json, created_at, updated_at "
                    "FROM investigations ORDER BY id"):
                after[row[0]] = tuple(row)
            self.assertEqual(after, before)
            events = [dict(r) for r in conn.execute(
                "SELECT * FROM investigation_lifecycle_events "
                "ORDER BY investigation_id")]
            self.assertEqual(len(events), 2)
            by_inv = {e["investigation_id"]: e for e in events}
            for inv_id, lifecycle in (("inv-active", "active"),
                                      ("inv-done", "concluded")):
                event = by_inv[inv_id]
                self.assertEqual(event["from_state"], "draft")
                self.assertEqual(event["to_state"], lifecycle)
                self.assertEqual(event["actor_id"], "system:migration-21")
                self.assertEqual(event["reason"],
                                 "backfilled at migration 21")
                self.assertTrue(event["created_at"])
                metadata = json.loads(event["metadata_json"])
                self.assertTrue(metadata["backfilled"])
                self.assertEqual(metadata["migration"], 21)
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 24)
            with self.assertRaises(sqlite3.IntegrityError):
                with db.transaction() as tx:
                    tx.execute(
                        "INSERT INTO investigation_lifecycle_events (id, "
                        "investigation_id, from_state, to_state, actor_id, "
                        "reason, metadata_json, created_at) VALUES "
                        "('bad', 'inv-active', 'active', 'concluded', "
                        "'missing-user', NULL, '{}', '2026-01-01T00:00:00Z')")
            with db.transaction() as tx:
                tx.execute(
                    "DELETE FROM investigations WHERE id = 'inv-active'")
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM investigation_lifecycle_events "
                "WHERE investigation_id = 'inv-active'").fetchone()[0], 0)
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM investigation_lifecycle_events "
                "WHERE investigation_id = 'inv-done'").fetchone()[0], 1)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
