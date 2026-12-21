"""Tests for the Phase 14 experiment model and orchestration."""

import hashlib
import json
import os
import sqlite3
import tempfile
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
    VersionConflictError,
)
from chaosmind.collab.migrations import MIGRATIONS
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
    "'Study', 'Q?', ?)"
)

REF_SQL = (
    "INSERT INTO investigation_refs (id, investigation_id, target_type, "
    "target_id, label, note, linked_by, created_at) VALUES "
    "('ref-1', 'inv-1', 'external', 'ext-1', 'External item', NULL, "
    "'user-1', '2026-01-02T00:00:00Z')"
)

EXPERIMENT_STATES = (
    "draft", "planned", "queued", "running", "completed", "failed",
    "cancelled",
)

ALLOWED_TRANSITIONS = {
    "draft": ["planned", "cancelled"],
    "planned": ["queued", "cancelled"],
    "queued": ["running", "cancelled"],
    "running": ["completed", "failed", "cancelled"],
    "failed": ["queued"],
    "completed": [],
    "cancelled": [],
}

PATH_TO_STATE = {
    "draft": [],
    "planned": ["planned"],
    "queued": ["planned", "queued"],
    "running": ["planned", "queued", "running"],
    "completed": ["planned", "queued", "running", "completed"],
    "failed": ["planned", "queued", "running", "failed"],
    "cancelled": ["cancelled"],
}


class ExperimentServiceTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.project = self._create_project(
            self.alice, "Experiment Project", org_id=self.org["id"])
        self.investigation = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"], "Thermal study",
            "Why does cell 3 overheat?")
        self.other_project = self._create_project(
            self.alice, "Other Project", org_id=self.org["id"])
        self.other_investigation = self.svc.create_investigation_record(
            self.alice["id"], self.other_project["id"], "Other study",
            "Other question?")

    def _join_project(self, user, role):
        inv = self.svc.invite_project_member(
            self.alice["id"], self.project["id"], user["email"], role)
        self.svc.accept_invitation(user["id"], inv["token"])

    def _create(self, **kwargs):
        payload = {"project_id": self.project["id"],
                   "investigation_id": self.investigation["id"],
                   "title": "Baseline run"}
        payload.update(kwargs)
        return self.svc.create_experiment(self.alice["id"], **payload)

    def _move(self, exp, to_state, reason=None, actor=None):
        actor = actor or self.alice
        return self.svc.transition_experiment(
            actor["id"], exp["id"], to_state, reason=reason)

    def _in_state(self, target):
        exp = self._create(title="State " + target)
        for step in PATH_TO_STATE[target]:
            reason = "cancel it" if step == "cancelled" else None
            self._move(exp, step, reason=reason)
        return exp

    def _events(self, exp, actor=None):
        actor = actor or self.alice
        return self.svc.list_experiment_state_events(actor["id"], exp["id"])

    def test_create_all_fields_json_round_trip_and_fingerprint(self):
        inputs = {"voltage": 4.2, "temp": {"start": 25, "steps": [1, 2]}}
        parameters = {"seed": 7, "budget": 10}
        exp = self._create(
            title="Thermal margin", objective="Measure thermal margin",
            hypothesis_id="hyp-1", group_id="grp-1", strategy="all",
            execution_mode="automated", inputs=inputs,
            parameters=parameters, constraints={"max_cost": 5},
            success_criteria=["cell temp below 50C"],
            metrics=["max_temp", "cost"])
        self.assertEqual(exp["title"], "Thermal margin")
        self.assertEqual(exp["objective"], "Measure thermal margin")
        self.assertEqual(exp["hypothesis_id"], "hyp-1")
        self.assertEqual(exp["group_id"], "grp-1")
        self.assertEqual(exp["strategy"], "all")
        self.assertEqual(exp["state"], "draft")
        self.assertEqual(exp["execution_mode"], "automated")
        self.assertEqual(exp["inputs"], inputs)
        self.assertEqual(exp["parameters"], parameters)
        self.assertEqual(exp["constraints"], {"max_cost": 5})
        self.assertEqual(exp["success_criteria"], ["cell temp below 50C"])
        self.assertEqual(exp["metrics"], ["max_temp", "cost"])
        self.assertEqual(exp["version"], 1)
        self.assertIsNone(exp["archived_at"])
        self.assertEqual(exp["project_id"], self.project["id"])
        self.assertEqual(exp["investigation_id"], self.investigation["id"])
        self.assertEqual(exp["created_by"], self.alice["id"])
        self.assertEqual(len(exp["config_fingerprint"]), 16)
        got = self.svc.get_experiment(self.alice["id"], exp["id"])
        self.assertEqual(got, exp)
        same = self._create(title="Same inputs",
                            inputs=inputs, parameters=parameters)
        self.assertEqual(same["config_fingerprint"],
                         exp["config_fingerprint"])
        changed = self._create(title="Changed inputs",
                               inputs=inputs,
                               parameters={"seed": 8, "budget": 10})
        self.assertNotEqual(changed["config_fingerprint"],
                            exp["config_fingerprint"])
        changed_inputs = self._create(title="Changed inputs",
                                      inputs={"voltage": 3.9},
                                      parameters=parameters)
        self.assertNotEqual(changed_inputs["config_fingerprint"],
                            exp["config_fingerprint"])
        minimal = self._create(title="Minimal")
        self.assertEqual(minimal["objective"], None)
        self.assertEqual(minimal["hypothesis_id"], None)
        self.assertEqual(minimal["group_id"], None)
        self.assertEqual(minimal["strategy"], "manual")
        self.assertEqual(minimal["state"], "draft")
        self.assertEqual(minimal["execution_mode"], "simulated")
        self.assertEqual(minimal["inputs"], {})
        self.assertEqual(minimal["parameters"], {})
        self.assertEqual(minimal["constraints"], {})
        self.assertEqual(minimal["success_criteria"], [])
        self.assertEqual(minimal["metrics"], [])
        with self.svc.db.transaction() as conn:
            ref = conn.execute(
                "SELECT * FROM investigation_refs "
                "WHERE investigation_id = ? AND target_type = 'experiment' "
                "AND target_id = ?",
                (self.investigation["id"], exp["id"])).fetchone()
            self.assertIsNotNone(ref)
            self.assertEqual(ref["label"], "Thermal margin")
            self.assertEqual(ref["linked_by"], self.alice["id"])
            activity = conn.execute(
                "SELECT COUNT(*) AS n FROM activity_events "
                "WHERE action = 'experiment.created' AND target_id = ?",
                (exp["id"],)).fetchone()["n"]
            self.assertEqual(activity, 1)

    def test_investigation_and_permission_checks(self):
        with self.assertRaises(NotFoundError):
            self.svc.create_experiment(
                self.alice["id"], self.project["id"],
                self.other_investigation["id"], "Wrong investigation")
        with self.assertRaises(NotFoundError):
            self.svc.create_experiment(
                self.alice["id"], self.project["id"], "missing-inv",
                "Missing investigation")
        exp = self._create()
        dave = self._reg("dave")
        with self.assertRaises(NotFoundError):
            self.svc.create_experiment(
                dave["id"], self.project["id"],
                self.investigation["id"], "Outsider experiment")
        with self.assertRaises(NotFoundError):
            self.svc.get_experiment(dave["id"], exp["id"])
        with self.assertRaises(NotFoundError):
            self.svc.list_experiments(dave["id"], self.project["id"])
        self._join_project(self.bob, "viewer")
        with self.assertRaises(ForbiddenError):
            self.svc.create_experiment(
                self.bob["id"], self.project["id"],
                self.investigation["id"], "Viewer experiment")
        self.assertEqual(
            self.svc.get_experiment(self.bob["id"], exp["id"])["id"],
            exp["id"])
        listed = self.svc.list_experiments(
            self.bob["id"], self.project["id"])
        self.assertEqual(listed["total"], 1)
        with self.assertRaises(ForbiddenError):
            self.svc.update_experiment(
                self.bob["id"], exp["id"], title="Viewer edit")
        with self.assertRaises(ForbiddenError):
            self._move(exp, "planned", actor=self.bob)
        other = self._create(title="Other", project_id=self.other_project["id"],
                             investigation_id=self.other_investigation["id"])
        with self.assertRaises(ForbiddenError):
            self.svc.add_experiment_dependency(
                self.bob["id"], exp["id"], other["id"])
        with self.assertRaises(ForbiddenError):
            self.svc.archive_experiment(
                self.bob["id"], exp["id"], "no longer needed")
        self.assertEqual(
            self.svc.get_experiment(self.alice["id"], exp["id"])["state"],
            "draft")

    def test_contributor_limits_and_admin_cancel_and_retry(self):
        self._join_project(self.bob, "contributor")
        exp = self.svc.create_experiment(
            self.bob["id"], self.project["id"],
            self.investigation["id"], "Contributor run")
        self.assertEqual(exp["state"], "draft")
        updated = self.svc.update_experiment(
            self.bob["id"], exp["id"], title="Contributor edit")
        self.assertEqual(updated["title"], "Contributor edit")
        self.assertEqual(self._move(exp, "planned", actor=self.bob)["state"],
                         "planned")
        self.assertEqual(
            self._move(exp, "queued", actor=self.bob)["state"], "queued")
        self.assertEqual(
            self._move(exp, "running", actor=self.bob)["state"], "running")
        failed = self._move(exp, "failed", actor=self.bob)
        self.assertEqual(failed["state"], "failed")
        with self.assertRaises(ForbiddenError):
            self._move(exp, "queued", reason="retry now", actor=self.bob)
        self.assertEqual(
            self.svc.get_experiment(self.alice["id"], exp["id"])["state"],
            "failed")
        with self.assertRaises(ValidationError):
            self._move(exp, "queued")
        with self.assertRaises(ValidationError):
            self._move(exp, "queued", reason="ab")
        retried = self._move(exp, "queued", reason="retry now")
        self.assertEqual(retried["state"], "queued")
        cancel = self._in_state("planned")
        with self.assertRaises(ForbiddenError):
            self._move(cancel, "cancelled", reason="cancel it",
                       actor=self.bob)
        with self.assertRaises(ValidationError):
            self._move(cancel, "cancelled")
        with self.assertRaises(ValidationError):
            self._move(cancel, "cancelled", reason="ab")
        cancelled = self._move(cancel, "cancelled", reason="cancel it")
        self.assertEqual(cancelled["state"], "cancelled")
        done = self._in_state("running")
        self.assertEqual(
            self._move(done, "completed", actor=self.bob)["state"], "completed")

    def test_every_allowed_transition_succeeds(self):
        for start in EXPERIMENT_STATES:
            for target in ALLOWED_TRANSITIONS[start]:
                exp = self._in_state(start)
                if target == "cancelled":
                    reason = "cancel it"
                elif start == "failed" and target == "queued":
                    reason = "retry now"
                else:
                    reason = None
                before = self._events(exp)["total"]
                result = self._move(exp, target, reason=reason)
                self.assertEqual(result["state"], target)
                stored = self.svc.get_experiment(self.alice["id"], exp["id"])
                self.assertEqual(stored["state"], target)
                self.assertEqual(self._events(exp)["total"], before + 1)

    def test_every_refused_transition_changes_nothing(self):
        for start in EXPERIMENT_STATES:
            for target in EXPERIMENT_STATES:
                if target in ALLOWED_TRANSITIONS[start]:
                    continue
                exp = self._in_state(start)
                before = self._events(exp)["total"]
                with self.assertRaises(ValidationError):
                    self._move(exp, target, reason="try it")
                stored = self.svc.get_experiment(self.alice["id"], exp["id"])
                self.assertEqual(stored["state"], start)
                self.assertEqual(self._events(exp)["total"], before)
        exp = self._create()
        with self.assertRaises(ValidationError):
            self._move(exp, "bogus")

    def test_queued_requires_completed_dependencies(self):
        dep = self._create(title="Dependency")
        exp = self._create(title="Main")
        self.svc.add_experiment_dependency(
            self.alice["id"], exp["id"], dep["id"])
        self._move(exp, "planned")
        with self.assertRaises(ValidationError) as ctx:
            self._move(exp, "queued")
        self.assertIn(dep["id"], str(ctx.exception))
        self.assertEqual(
            self.svc.get_experiment(self.alice["id"], exp["id"])["state"],
            "planned")
        for step in ("planned", "queued", "running", "completed"):
            self._move(dep, step)
        self.assertEqual(self._move(exp, "queued")["state"], "queued")
        dep2 = self._create(title="Failed dependency")
        exp2 = self._create(title="Second main")
        self.svc.add_experiment_dependency(
            self.alice["id"], exp2["id"], dep2["id"])
        self._move(exp2, "planned")
        for step in ("planned", "queued", "running", "failed"):
            self._move(dep2, step)
        with self.assertRaises(ValidationError) as ctx:
            self._move(exp2, "queued")
        self.assertIn(dep2["id"], str(ctx.exception))
        self._move(dep2, "queued", reason="retry now")
        self._move(dep2, "running")
        self._move(dep2, "completed")
        self.assertEqual(self._move(exp2, "queued")["state"], "queued")

    def test_dependency_rules(self):
        a = self._create(title="A")
        b = self._create(title="B")
        c = self._create(
            title="C", project_id=self.other_project["id"],
            investigation_id=self.other_investigation["id"])
        added = self.svc.add_experiment_dependency(
            self.alice["id"], a["id"], b["id"])
        self.assertEqual(added["experiment_id"], a["id"])
        self.assertEqual(added["depends_on_id"], b["id"])
        listed = self.svc.list_experiment_dependencies(
            self.alice["id"], a["id"])
        self.assertEqual(listed["dependencies"], [b["id"]])
        self.assertEqual(listed["total"], 1)
        with self.assertRaises(ConflictError):
            self.svc.add_experiment_dependency(
                self.alice["id"], a["id"], b["id"])
        with self.assertRaises(ValidationError):
            self.svc.add_experiment_dependency(
                self.alice["id"], a["id"], a["id"])
        with self.assertRaises(ValidationError):
            self.svc.add_experiment_dependency(
                self.alice["id"], b["id"], a["id"])
        with self.assertRaises(ValidationError):
            self.svc.add_experiment_dependency(
                self.alice["id"], a["id"], c["id"])
        with self.assertRaises(NotFoundError):
            self.svc.add_experiment_dependency(
                self.alice["id"], a["id"], "missing-exp")
        removed = self.svc.remove_experiment_dependency(
            self.alice["id"], a["id"], b["id"])
        self.assertTrue(removed["removed"])
        self.assertEqual(
            self.svc.list_experiment_dependencies(
                self.alice["id"], a["id"])["total"], 0)
        with self.assertRaises(NotFoundError):
            self.svc.remove_experiment_dependency(
                self.alice["id"], a["id"], b["id"])
        self._join_project(self.bob, "contributor")
        added = self.svc.add_experiment_dependency(
            self.bob["id"], a["id"], b["id"])
        self.assertEqual(added["depends_on_id"], b["id"])
        removed = self.svc.remove_experiment_dependency(
            self.bob["id"], a["id"], b["id"])
        self.assertTrue(removed["removed"])

    def test_update_version_conflict_and_immutable_fields(self):
        exp = self._create(inputs={"x": 1}, parameters={"seed": 1})
        old_fingerprint = exp["config_fingerprint"]
        updated = self.svc.update_experiment(
            self.alice["id"], exp["id"], base_version=1,
            title="Renamed", inputs={"x": 2})
        self.assertEqual(updated["title"], "Renamed")
        self.assertEqual(updated["inputs"], {"x": 2})
        self.assertEqual(updated["parameters"], {"seed": 1})
        self.assertEqual(updated["version"], 2)
        self.assertNotEqual(updated["config_fingerprint"], old_fingerprint)
        with self.assertRaises(VersionConflictError) as ctx:
            self.svc.update_experiment(
                self.alice["id"], exp["id"], base_version=1,
                title="Stale edit")
        self.assertEqual(ctx.exception.details.get("current_version"), 2)
        stored = self.svc.get_experiment(self.alice["id"], exp["id"])
        self.assertEqual(stored["title"], "Renamed")
        self.assertEqual(stored["version"], 2)
        with self.assertRaises(ValidationError):
            self.svc.update_experiment(
                self.alice["id"], exp["id"], state="running")
        with self.assertRaises(ValidationError):
            self.svc.update_experiment(
                self.alice["id"], exp["id"], execution_mode="automated")
        with self.assertRaises(ValidationError):
            self.svc.update_experiment(
                self.alice["id"], exp["id"], unknown_field="x")
        stored = self.svc.get_experiment(self.alice["id"], exp["id"])
        self.assertEqual(stored["state"], "draft")
        self.assertEqual(stored["execution_mode"], "simulated")
        self.assertEqual(stored["version"], 2)
        with self.assertRaises(ValidationError):
            self.svc.set_execution_mode(
                self.alice["id"], exp["id"], "bogus")
        changed = self.svc.set_execution_mode(
            self.alice["id"], exp["id"], "external", base_version=2)
        self.assertEqual(changed["execution_mode"], "external")
        self.assertEqual(changed["version"], 3)
        again = self.svc.update_experiment(
            self.alice["id"], exp["id"], title="Third")
        self.assertEqual(again["version"], 4)

    def test_history_rows_and_activity(self):
        exp = self._create(title="History run")
        steps = (
            ("planned", None),
            ("queued", None),
            ("running", None),
            ("failed", "test run failed"),
            ("queued", "retry now"),
            ("running", None),
            ("completed", None),
        )
        for to_state, reason in steps:
            self._move(exp, to_state, reason=reason)
        events = self._events(exp)
        self.assertEqual(events["total"], len(steps))
        expected_from = ["draft", "planned", "queued", "running", "failed",
                         "queued", "running"]
        for item, (to_state, reason), from_state in zip(
                events["items"], steps, expected_from):
            self.assertEqual(item["experiment_id"], exp["id"])
            self.assertEqual(item["from_state"], from_state)
            self.assertEqual(item["to_state"], to_state)
            self.assertEqual(item["actor_id"], self.alice["id"])
            self.assertEqual(item["reason"], reason)
            self.assertTrue(item["created_at"])
        stamps = [item["created_at"] for item in events["items"]]
        self.assertEqual(stamps, sorted(stamps))
        with self.svc.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM experiment_state_events "
                "WHERE experiment_id = ? ORDER BY created_at ASC, rowid ASC",
                (exp["id"],)).fetchall()
            self.assertEqual(len(rows), len(steps))
            activity = conn.execute(
                "SELECT COUNT(*) AS n FROM activity_events "
                "WHERE action = 'experiment.transitioned' AND target_id = ?",
                (exp["id"],)).fetchone()["n"]
            self.assertEqual(activity, len(steps))
            created = conn.execute(
                "SELECT COUNT(*) AS n FROM activity_events "
                "WHERE action = 'experiment.created' AND target_id = ?",
                (exp["id"],)).fetchone()["n"]
            self.assertEqual(created, 1)
        self._join_project(self.bob, "viewer")
        viewer_events = self._events(exp, actor=self.bob)
        self.assertEqual(viewer_events["total"], len(steps))
        dave = self._reg("dave")
        with self.assertRaises(NotFoundError):
            self._events(exp, actor=dave)

    def test_outsider_on_completed_experiment_gets_not_found_not_validation(self):
        exp = self._in_state("completed")
        dave = self._reg("dave")
        with self.assertRaises(NotFoundError):
            self._move(exp, "planned", actor=dave)
        with self.assertRaises(NotFoundError):
            self._move(exp, "cancelled", reason="cancel it", actor=dave)
        stored = self.svc.get_experiment(self.alice["id"], exp["id"])
        self.assertEqual(stored["state"], "completed")

    def test_dependency_added_writes_activity(self):
        a = self._create(title="A")
        b = self._create(title="B")
        self._join_project(self.bob, "contributor")
        self.svc.add_experiment_dependency(
            self.bob["id"], a["id"], b["id"])
        with self.svc.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM activity_events WHERE action = ? "
                "AND target_id = ?",
                ("experiment.dependency_added", a["id"])).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor_id"], self.bob["id"])
        self.assertEqual(rows[0]["project_id"], self.project["id"])
        self.assertEqual(rows[0]["org_id"], self.org["id"])

    def test_dependency_removed_writes_activity(self):
        a = self._create(title="A")
        b = self._create(title="B")
        self.svc.add_experiment_dependency(
            self.alice["id"], a["id"], b["id"])
        self._join_project(self.bob, "contributor")
        self.svc.remove_experiment_dependency(
            self.bob["id"], a["id"], b["id"])
        with self.svc.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM activity_events WHERE action = ? "
                "AND target_id = ?",
                ("experiment.dependency_removed", a["id"])).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor_id"], self.bob["id"])
        self.assertEqual(rows[0]["project_id"], self.project["id"])
        self.assertEqual(rows[0]["org_id"], self.org["id"])

    def test_archive_rules(self):
        exp = self._create(title="Archive me")
        self._join_project(self.bob, "contributor")
        with self.assertRaises(ForbiddenError):
            self.svc.archive_experiment(
                self.bob["id"], exp["id"], "no longer needed")
        with self.assertRaises(ValidationError):
            self.svc.archive_experiment(self.alice["id"], exp["id"])
        with self.assertRaises(ValidationError):
            self.svc.archive_experiment(self.alice["id"], exp["id"], "ab")
        with self.assertRaises(ValidationError):
            self.svc.archive_experiment(self.alice["id"], exp["id"], " no ")
        archived = self.svc.archive_experiment(
            self.alice["id"], exp["id"], "no longer needed")
        self.assertEqual(archived["state"], "draft")
        self.assertIsNotNone(archived["archived_at"])
        self.assertEqual(archived["version"], 2)
        with self.assertRaises(ValidationError):
            self._move(exp, "planned")
        with self.assertRaises(ValidationError):
            self.svc.update_experiment(
                self.alice["id"], exp["id"], title="After archive")
        with self.assertRaises(ValidationError):
            self.svc.set_execution_mode(
                self.alice["id"], exp["id"], "automated")
        second = self.svc.archive_experiment(
            self.alice["id"], exp["id"], "still archived")
        self.assertEqual(second["archived_at"], archived["archived_at"])
        alive = self._create(title="Alive")
        listed = self.svc.list_experiments(
            self.alice["id"], self.project["id"])
        ids = [item["id"] for item in listed["items"]]
        self.assertIn(alive["id"], ids)
        self.assertNotIn(exp["id"], ids)
        all_listed = self.svc.list_experiments(
            self.alice["id"], self.project["id"], include_archived=True)
        self.assertIn(exp["id"], [i["id"] for i in all_listed["items"]])
        drafted = self.svc.list_experiments(
            self.alice["id"], self.project["id"], state="draft")
        self.assertEqual([i["id"] for i in drafted["items"]], [alive["id"]])
        with self.assertRaises(ValidationError):
            self.svc.list_experiments(
                self.alice["id"], self.project["id"], state="bogus")
        got = self.svc.get_experiment(self.alice["id"], exp["id"])
        self.assertIsNotNone(got["archived_at"])
        grouped = self._create(title="Grouped", group_id="grp-a")
        filtered = self.svc.list_experiments(
            self.alice["id"], self.project["id"], group_id="grp-a")
        self.assertEqual([i["id"] for i in filtered["items"]],
                         [grouped["id"]])
        by_inv = self.svc.list_experiments(
            self.alice["id"], self.project["id"],
            investigation_id=self.investigation["id"])
        self.assertEqual(by_inv["total"], 2)


class ExperimentMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _path(self, name):
        return os.path.join(self.tmp.name, name)

    @staticmethod
    def _digest(conn, table):
        rows = [list(r) for r in conn.execute(
            "SELECT * FROM %s ORDER BY 1" % table)]
        payload = json.dumps(rows, sort_keys=True, default=str).encode("utf-8")
        return len(rows), hashlib.sha256(payload).hexdigest()

    def test_fresh_database_reaches_version_24(self):
        db = Database(self._path("fresh.sqlite"))
        try:
            self.assertEqual(db.schema_version(), 24)
            conn = db.connect()
            versions = [r[0] for r in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version")]
            self.assertEqual(versions, list(range(1, 25)))
            self.assertEqual(len(versions), len(set(versions)))
            experiment_columns = [r[1] for r in conn.execute(
                "PRAGMA table_info(experiments)")]
            self.assertEqual(experiment_columns, [
                "id", "project_id", "investigation_id", "group_id", "title",
                "objective", "hypothesis_id", "strategy", "state",
                "execution_mode", "inputs_json", "parameters_json",
                "constraints_json", "success_criteria_json", "metrics_json",
                "config_fingerprint", "created_by", "created_at",
                "updated_at", "archived_at", "version"])
            self.assertEqual(
                [r[1] for r in conn.execute(
                    "PRAGMA table_info(experiment_dependencies)")],
                ["experiment_id", "depends_on_id", "created_at"])
            self.assertEqual(
                [r[1] for r in conn.execute(
                    "PRAGMA table_info(experiment_state_events)")],
                ["id", "experiment_id", "from_state", "to_state",
                 "actor_id", "reason", "created_at"])
            indexes = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'")}
            for name in (
                    "idx_experiments_project_state",
                    "idx_experiments_investigation_id",
                    "idx_experiments_group_id",
                    "idx_experiment_state_events_experiment_id"):
                self.assertIn(name, indexes)
            self.assertEqual(
                [r[2] for r in conn.execute(
                    "PRAGMA index_info('idx_experiments_project_state')")],
                ["project_id", "state"])
            self.assertEqual(
                [r[2] for r in conn.execute(
                    "PRAGMA index_info("
                    "'idx_experiment_state_events_experiment_id')")],
                ["experiment_id", "created_at"])
            for table in ("experiments", "experiment_dependencies",
                          "experiment_state_events"):
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM %s" % table).fetchone()[0], 0)
        finally:
            db.close()

    def _build_version_21_database(self, path):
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
            conn.execute(USER_SQL)
            conn.execute(PROJECT_SQL)
            conn.execute(INVESTIGATION_SQL,
                         ("inv-1", "exec-1", "active", "active"))
            conn.execute(REF_SQL)
            conn.commit()
            for version, name, sql in MIGRATIONS:
                if version == 21:
                    conn.executescript(sql)
                    conn.execute(
                        "INSERT INTO schema_migrations(version, name, "
                        "applied_at) VALUES (?, ?, datetime('now'))",
                        (version, name))
            conn.commit()
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 21)
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn("experiments", tables)
            self.assertNotIn("experiment_dependencies", tables)
            self.assertNotIn("experiment_state_events", tables)
            return {table: self._digest(conn, table) for table in (
                "projects", "investigations",
                "investigation_lifecycle_events", "investigation_refs")}
        finally:
            conn.close()

    def test_upgrade_from_21_preserves_rows_and_adds_tables(self):
        path = self._path("upgrade.sqlite")
        before = self._build_version_21_database(path)
        self.assertGreater(before["investigations"][0], 0)
        self.assertGreater(before["investigation_refs"][0], 0)
        self.assertGreater(before["investigation_lifecycle_events"][0], 0)
        db = Database(path)
        try:
            self.assertEqual(db.schema_version(), 24)
            conn = db.connect()
            after = {table: self._digest(conn, table) for table in (
                "projects", "investigations",
                "investigation_lifecycle_events", "investigation_refs")}
            self.assertEqual(after, before)
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ("experiments", "experiment_dependencies",
                          "experiment_state_events"):
                self.assertIn(table, tables)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM %s" % table).fetchone()[0], 0)
            self.assertEqual(
                [r[1] for r in conn.execute(
                    "PRAGMA table_info(experiments)")],
                ["id", "project_id", "investigation_id", "group_id", "title",
                 "objective", "hypothesis_id", "strategy", "state",
                 "execution_mode", "inputs_json", "parameters_json",
                 "constraints_json", "success_criteria_json",
                 "metrics_json", "config_fingerprint", "created_by",
                 "created_at", "updated_at", "archived_at", "version"])
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 24)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
