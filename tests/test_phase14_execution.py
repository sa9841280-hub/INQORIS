"""Tests for the Phase 14 execution adapters and experiment runs."""

import hashlib
import json
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from chaosmind.collab.db import Database
from chaosmind.collab.errors import (
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from chaosmind.collab.execution_adapters import (
    AdapterNotFoundError,
    ExecutionAdapter,
    ExecutionOutcome,
    ExecutionRequest,
    MAX_INPUT_BYTES,
    MAX_TIMEOUT_SECONDS,
    get_adapter,
    list_adapters,
    register_adapter,
)
from chaosmind.collab.migrations import MIGRATIONS
from chaosmind.collab.service import PlatformService
from chaosmind.core.workflow import WorkflowError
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
    "('inv-1', 'proj-1', 'user-1', 'exec-1', 'engineering', 'active', "
    "'{}', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', "
    "'Study', 'Q?', 'active')"
)

EXPERIMENT_SQL = (
    "INSERT INTO experiments (id, project_id, investigation_id, title, "
    "state, execution_mode, inputs_json, parameters_json, "
    "config_fingerprint, created_by, created_at, updated_at) VALUES "
    "('exp-1', 'proj-1', 'inv-1', 'Old experiment', 'planned', 'simulated', "
    "'{\"x\":1}', '{}', 'old-fingerprint', 'user-1', "
    "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
)

RUN_COLUMNS = [
    "id", "experiment_id", "run_number", "adapter_id", "adapter_version",
    "execution_mode", "status", "started_at", "finished_at", "duration_ms",
    "seed", "inputs_json", "parameters_json", "config_fingerprint",
    "output_json", "metrics_json", "warnings_json", "error_json",
    "parent_run_id", "created_by", "real_world_claim",
]


class _ProbeAdapter(ExecutionAdapter):
    def __init__(self, adapter_id, supported_modes=("simulated",),
                 deterministic=False):
        self.adapter_id = adapter_id
        self.adapter_version = "1"
        self.supported_modes = supported_modes
        self._deterministic = deterministic

    def capabilities(self):
        return {"deterministic": self._deterministic,
                "max_timeout_seconds": MAX_TIMEOUT_SECONDS}

    def validate_inputs(self, request):
        return None

    def execute(self, request):
        return ExecutionOutcome(
            status="completed", output={"ok": True}, metrics={}, warnings=[],
            error=None, adapter_id=self.adapter_id,
            adapter_version=self.adapter_version, duration_ms=0,
            deterministic=self._deterministic)


class _SleepingAdapter(_ProbeAdapter):
    def execute(self, request):
        time.sleep(3.0)
        return super().execute(request)


class _RaisingAdapter(_ProbeAdapter):
    def execute(self, request):
        raise RuntimeError("adapter exploded")


def _ensure_adapter(adapter):
    try:
        return get_adapter(adapter.adapter_id)
    except AdapterNotFoundError:
        return register_adapter(adapter)


class ExecutionAdapterUnitTests(unittest.TestCase):
    def _request(self, **overrides):
        values = {
            "experiment_id": "exp-test",
            "inputs": {"x": 1},
            "parameters": {"family": "easy", "strategy": "all"},
            "metrics": [],
            "timeout_seconds": 10,
            "seed": 12345,
            "execution_mode": "simulated",
        }
        values.update(overrides)
        return ExecutionRequest(**values)

    def test_deterministic_simulation_repeatable_and_parameter_sensitive(self):
        adapter = get_adapter("deterministic_simulation")
        request = self._request()
        first = adapter.execute(request)
        second = adapter.execute(self._request())
        self.assertEqual(first.status, "completed")
        self.assertEqual(second.status, "completed")
        self.assertTrue(first.deterministic)
        self.assertEqual(first.output["digest"], second.output["digest"])
        self.assertEqual(first.output["seed"], second.output["seed"])
        self.assertEqual(first.output["seed"], 12345)
        self.assertEqual(first.output["evidence_label"], "SIMULATED")
        self.assertIs(first.output["real_world_validation"], False)
        self.assertEqual(first.output["execution_mode"], "simulated")
        changed = adapter.execute(self._request(
            parameters={"family": "easy", "strategy": "first_k:2"}))
        self.assertEqual(changed.status, "completed")
        self.assertNotEqual(first.output["digest"], changed.output["digest"])
        changed_family = adapter.execute(self._request(
            parameters={"family": "hard", "strategy": "all"}))
        self.assertNotEqual(first.output["digest"],
                            changed_family.output["digest"])

    def test_non_serialisable_inputs_raise_on_validate_and_fail_outcome(self):
        adapter = get_adapter("deterministic_simulation")
        request = self._request(inputs={"bad": object()})
        with self.assertRaises(ValidationError):
            adapter.validate_inputs(request)
        outcome = adapter.execute(request)
        self.assertEqual(outcome.status, "failed")
        self.assertIsNotNone(outcome.error)
        self.assertEqual(outcome.error["type"], "ValidationError")

    def test_solver_workflow_completes_and_converts_workflow_error(self):
        adapter = get_adapter("solver_workflow")
        request = ExecutionRequest(
            experiment_id="exp-auto", inputs={"domain": "engineering"},
            parameters={"n_candidates": 4}, metrics=[], timeout_seconds=20,
            seed=7, execution_mode="automated")
        outcome = adapter.execute(request)
        self.assertEqual(outcome.status, "completed")
        self.assertIn("digest", outcome.output)
        self.assertIn("problem_name", outcome.output)
        self.assertIn("n_candidates", outcome.metrics)
        with mock.patch(
                "chaosmind.collab.execution_adapters.solve_problem",
                side_effect=WorkflowError("boom from solver")):
            failed = adapter.execute(request)
        self.assertEqual(failed.status, "failed")
        self.assertIn("boom from solver", failed.error["message"])
        self.assertEqual(failed.error["type"], "WorkflowError")

    def test_registry_and_no_external_adapter(self):
        adapters = list_adapters()
        ids = {item["adapter_id"] for item in adapters}
        self.assertIn("deterministic_simulation", ids)
        self.assertIn("solver_workflow", ids)
        for item in adapters:
            self.assertNotIn("external", item["supported_modes"])
        probe = _ProbeAdapter("test_registry_probe_adapter")
        _ensure_adapter(probe)
        self.assertIs(get_adapter("test_registry_probe_adapter"), probe)
        with self.assertRaises(ValidationError):
            register_adapter(_ProbeAdapter("test_registry_probe_adapter"))
        with self.assertRaises(ValidationError):
            register_adapter(_ProbeAdapter(
                "test_bad_mode_adapter", supported_modes=("bogus",)))
        with self.assertRaises(AdapterNotFoundError):
            get_adapter("missing-adapter-id")
        self.assertNotIn("external",
                         get_adapter("deterministic_simulation")
                         .supported_modes)


class ExecutionReproducibilityTests(unittest.TestCase):
    def _run_on_new_database(self, parameters):
        with tempfile.TemporaryDirectory() as td:
            svc = PlatformService(
                db_path=os.path.join(td, "platform.db"),
                storage_dir=os.path.join(td, "uploads"))
            try:
                alice = svc.register(
                    "alice", "alice@example.com", "password123")["user"]["id"]
                project = svc.create_project(alice, "Repro Project")
                inv = svc.create_investigation_record(
                    alice, project["id"], "Repro study",
                    "Is the output stable?")
                svc.transition_investigation_record(
                    inv["id"], project["id"], alice, "active")
                exp = svc.create_experiment(
                    alice, project["id"], inv["id"], "Repro experiment",
                    group_id="repro-group", inputs={"x": 1},
                    parameters=parameters)
                svc.transition_experiment(alice, exp["id"], "planned")
                run = svc.start_experiment_run(alice, exp["id"])
                return {
                    "experiment_id": exp["id"],
                    "run_number": run["run_number"],
                    "seed": run["seed"],
                    "digest": run["output"]["digest"],
                    "run_fingerprint": run["config_fingerprint"],
                    "experiment_fingerprint": exp["config_fingerprint"],
                }
            finally:
                svc.close()

    def test_same_config_on_two_databases_gives_same_seed_and_digest(self):
        params = {"family": "easy", "strategy": "all"}
        first = self._run_on_new_database(params)
        second = self._run_on_new_database(params)
        self.assertNotEqual(first["experiment_id"], second["experiment_id"])
        self.assertEqual(first["run_number"], 1)
        self.assertEqual(first["seed"], second["seed"])
        self.assertEqual(first["run_fingerprint"], second["run_fingerprint"])
        self.assertEqual(first["experiment_fingerprint"],
                         second["experiment_fingerprint"])
        self.assertEqual(first["digest"], second["digest"])

    def test_changed_config_parameter_changes_seed_and_digest(self):
        base = self._run_on_new_database(
            {"family": "easy", "strategy": "all"})
        changed = self._run_on_new_database(
            {"family": "easy", "strategy": "first_k:2"})
        self.assertNotEqual(base["experiment_fingerprint"],
                            changed["experiment_fingerprint"])
        self.assertNotEqual(base["seed"], changed["seed"])
        self.assertNotEqual(base["digest"], changed["digest"])


class ExecutionServiceTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.project = self._create_project(
            self.alice, "Execution Project", org_id=self.org["id"])
        self.investigation = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"], "Thermal study",
            "Why does cell 3 overheat?")
        self.dave = self._reg("dave")

    def _join_project(self, user, role):
        inv = self.svc.invite_project_member(
            self.alice["id"], self.project["id"], user["email"], role)
        self.svc.accept_invitation(user["id"], inv["token"])

    def _create(self, **kwargs):
        payload = {"project_id": self.project["id"],
                   "investigation_id": self.investigation["id"],
                   "title": "Execution run"}
        payload.update(kwargs)
        return self.svc.create_experiment(self.alice["id"], **payload)

    def _planned(self, **kwargs):
        exp = self._create(**kwargs)
        return self.svc.transition_experiment(
            self.alice["id"], exp["id"], "planned")

    def _run(self, exp, actor=None, **kwargs):
        actor = actor or self.alice
        return self.svc.start_experiment_run(
            actor["id"], exp["id"], **kwargs)

    def test_simulation_run_records_labels_and_blocks_real_world_claim(self):
        exp = self._planned(
            inputs={"x": 1},
            parameters={"family": "easy", "strategy": "all"})
        run = self._run(exp)
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["adapter_id"], "deterministic_simulation")
        self.assertEqual(run["adapter_version"], "1")
        self.assertEqual(run["execution_mode"], "simulated")
        self.assertEqual(run["run_number"], 1)
        self.assertIsInstance(run["seed"], int)
        self.assertIsNotNone(run["finished_at"])
        self.assertFalse(run["real_world_claim"])
        self.assertEqual(run["output"]["evidence_label"], "SIMULATED")
        self.assertIs(run["output"]["real_world_validation"], False)
        self.assertEqual(run["output"]["execution_mode"], "simulated")
        self.assertTrue(run["output"]["digest"])
        done = self.svc.get_experiment(self.alice["id"], exp["id"])
        self.assertEqual(done["state"], "completed")
        latest = self.svc.get_latest_experiment_run(
            self.alice["id"], exp["id"])
        self.assertEqual(latest["id"], run["id"])
        with self.assertRaises(sqlite3.IntegrityError):
            with self.svc.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO experiment_runs (id, experiment_id, "
                    "run_number, adapter_id, adapter_version, "
                    "execution_mode, status, started_at, seed, "
                    "inputs_json, parameters_json, config_fingerprint, "
                    "created_by, real_world_claim) VALUES "
                    "('bad-run', ?, 99, 'deterministic_simulation', '1', "
                    "'simulated', 'completed', '2026-01-01T00:00:00Z', 1, "
                    "'{}', '{}', 'fp', ?, 1)",
                    (exp["id"], self.alice["id"]))
        with self.svc.db.transaction() as conn:
            self.assertIsNone(conn.execute(
                "SELECT id FROM experiment_runs WHERE id = 'bad-run'"
            ).fetchone())

    def test_solver_workflow_service_run_and_failure_no_crash(self):
        exp = self._planned(
            execution_mode="automated",
            inputs={"domain": "engineering"},
            parameters={"n_candidates": 4})
        run = self._run(exp)
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["adapter_id"], "solver_workflow")
        self.assertEqual(run["execution_mode"], "automated")
        self.assertEqual(run["output"]["execution_mode"], "automated")
        self.assertTrue(run["output"]["digest"])
        exp2 = self._planned(
            execution_mode="automated", inputs={"domain": "engineering"},
            parameters={"n_candidates": 4})
        with mock.patch(
                "chaosmind.collab.execution_adapters.solve_problem",
                side_effect=WorkflowError("solver could not continue")):
            failed = self._run(exp2)
        self.assertEqual(failed["status"], "failed")
        self.assertIn("solver could not continue",
                      failed["error"]["message"])
        failed_exp = self.svc.get_experiment(self.alice["id"], exp2["id"])
        self.assertEqual(failed_exp["state"], "failed")

    def test_external_mode_refused(self):
        exp = self._planned(execution_mode="external")
        with self.assertRaises(ValidationError) as cm:
            self._run(exp)
        self.assertIn("no external adapter is installed", str(cm.exception))
        unchanged = self.svc.get_experiment(self.alice["id"], exp["id"])
        self.assertEqual(unchanged["state"], "planned")
        runs = self.svc.list_experiment_runs(self.alice["id"], exp["id"])
        self.assertEqual(runs["total"], 0)

    def test_timeout_marks_run_timeout_and_experiment_failed(self):
        _ensure_adapter(_SleepingAdapter(
            "test_sleeping_adapter", deterministic=False))
        exp = self._planned()
        run = self._run(exp, adapter_id="test_sleeping_adapter",
                        timeout_seconds=1)
        self.assertEqual(run["status"], "timeout")
        self.assertEqual(run["error"]["code"], "timeout")
        self.assertTrue(any("daemon worker thread" in w
                            for w in run["warnings"]))
        failed_exp = self.svc.get_experiment(self.alice["id"], exp["id"])
        self.assertEqual(failed_exp["state"], "failed")
        events = self.svc.list_experiment_state_events(
            self.alice["id"], exp["id"])
        last = events["items"][-1]
        self.assertEqual(last["to_state"], "failed")
        self.assertEqual(last["reason"], "execution timed out")

    def test_timeout_is_clamped_and_warning_recorded(self):
        exp = self._planned()
        run = self._run(exp, timeout_seconds=10000)
        self.assertEqual(run["status"], "completed")
        self.assertTrue(any("timeout clamped to 300 seconds" in w
                            for w in run["warnings"]))

    def test_raising_adapter_records_failed_run_with_error(self):
        _ensure_adapter(_RaisingAdapter("test_raising_adapter"))
        exp = self._planned()
        run = self._run(exp, adapter_id="test_raising_adapter")
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["error"]["type"], "RuntimeError")
        self.assertIn("adapter exploded", run["error"]["message"])
        failed_exp = self.svc.get_experiment(self.alice["id"], exp["id"])
        self.assertEqual(failed_exp["state"], "failed")

    def test_oversize_inputs_refused(self):
        big = "a" * (MAX_INPUT_BYTES + 100)
        exp = self._planned(inputs={"blob": big})
        with self.assertRaises(ValidationError) as cm:
            self._run(exp)
        self.assertIn("64 KB", str(cm.exception))
        self.assertEqual(self.svc.list_experiment_runs(
            self.alice["id"], exp["id"])["total"], 0)
        exp2 = self._planned(parameters={"blob": big})
        with self.assertRaises(ValidationError):
            self._run(exp2)

    def test_no_update_or_delete_method_for_runs(self):
        for name in ("update_experiment_run", "delete_experiment_run",
                     "remove_experiment_run", "edit_experiment_run"):
            self.assertFalse(hasattr(self.svc, name))
        names = [n for n in dir(self.svc)
                 if "experiment_run" in n and (
                     n.startswith("update") or n.startswith("delete")
                     or n.startswith("remove"))]
        self.assertEqual(names, [])

    def test_run_numbers_increment_and_parent_run_recorded(self):
        _ensure_adapter(_RaisingAdapter("test_raising_adapter"))
        exp = self._planned()
        run1 = self._run(exp, adapter_id="test_raising_adapter")
        self.assertEqual(run1["status"], "failed")
        self.assertEqual(run1["run_number"], 1)
        run2 = self._run(exp, adapter_id="test_raising_adapter",
                         parent_run_id=run1["id"])
        self.assertEqual(run2["status"], "failed")
        self.assertEqual(run2["run_number"], 2)
        self.assertEqual(run2["parent_run_id"], run1["id"])
        listed = self.svc.list_experiment_runs(self.alice["id"], exp["id"])
        self.assertEqual(listed["total"], 2)
        self.assertEqual([i["run_number"] for i in listed["items"]], [1, 2])
        latest = self.svc.get_latest_experiment_run(
            self.alice["id"], exp["id"])
        self.assertEqual(latest["id"], run2["id"])
        fetched = self.svc.get_experiment_run(self.alice["id"], run1["id"])
        self.assertEqual(fetched["id"], run1["id"])
        with self.assertRaises(NotFoundError):
            self._run(exp, adapter_id="test_raising_adapter",
                      parent_run_id="missing-parent-run")

    def test_viewer_cannot_start_and_outsider_gets_not_found(self):
        self._join_project(self.bob, "viewer")
        exp = self._planned()
        with self.assertRaises(ForbiddenError):
            self._run(exp, actor=self.bob)
        with self.assertRaises(NotFoundError):
            self._run(exp, actor=self.dave)
        run = self._run(exp)
        listed = self.svc.list_experiment_runs(self.bob["id"], exp["id"])
        self.assertEqual(listed["total"], 1)
        got = self.svc.get_experiment_run(self.bob["id"], run["id"])
        self.assertEqual(got["id"], run["id"])
        with self.assertRaises(NotFoundError):
            self.svc.list_experiment_runs(self.dave["id"], exp["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_experiment_run(self.dave["id"], run["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_latest_experiment_run(self.dave["id"], exp["id"])
        exp2 = self._planned()
        with self.assertRaises(ForbiddenError):
            self._run(exp2, actor=self.bob)

    def test_run_started_and_completed_write_activity_rows(self):
        exp = self._planned(
            inputs={"x": 1},
            parameters={"family": "easy", "strategy": "all"})
        run = self._run(exp)
        with self.svc.db.transaction() as conn:
            started = conn.execute(
                "SELECT * FROM activity_events WHERE action = ? "
                "AND target_id = ?",
                ("experiment.run_started", run["id"])).fetchall()
            completed = conn.execute(
                "SELECT * FROM activity_events WHERE action = ? "
                "AND target_id = ?",
                ("experiment.run_completed", run["id"])).fetchall()
        self.assertEqual(len(started), 1)
        self.assertEqual(len(completed), 1)
        for row in (started[0], completed[0]):
            self.assertEqual(row["actor_id"], self.alice["id"])
            self.assertEqual(row["project_id"], self.project["id"])
            self.assertEqual(row["org_id"], self.org["id"])
            self.assertEqual(row["target_type"], "experiment_run")

    def test_failed_run_writes_run_failed_activity_row(self):
        _ensure_adapter(_RaisingAdapter("test_raising_adapter"))
        exp = self._planned()
        run = self._run(exp, adapter_id="test_raising_adapter")
        self.assertEqual(run["status"], "failed")
        with self.svc.db.transaction() as conn:
            failed = conn.execute(
                "SELECT * FROM activity_events WHERE action = ? "
                "AND target_id = ?",
                ("experiment.run_failed", run["id"])).fetchall()
            completed = conn.execute(
                "SELECT * FROM activity_events WHERE action = ? "
                "AND target_id = ?",
                ("experiment.run_completed", run["id"])).fetchall()
            started = conn.execute(
                "SELECT * FROM activity_events WHERE action = ? "
                "AND target_id = ?",
                ("experiment.run_started", run["id"])).fetchall()
        self.assertEqual(len(failed), 1)
        self.assertEqual(len(completed), 0)
        self.assertEqual(len(started), 1)
        self.assertEqual(failed[0]["actor_id"], self.alice["id"])
        self.assertEqual(failed[0]["project_id"], self.project["id"])
        self.assertEqual(failed[0]["org_id"], self.org["id"])

    def test_set_execution_mode_refused_after_run_exists(self):
        exp = self._planned()
        self._run(exp)
        with self.assertRaises(ValidationError):
            self.svc.set_execution_mode(
                self.alice["id"], exp["id"], "automated")
        exp2 = self._create()
        changed = self.svc.set_execution_mode(
            self.alice["id"], exp2["id"], "automated")
        self.assertEqual(changed["execution_mode"], "automated")


class ExecutionAPITests(WorkspaceAPITests):
    def test_start_list_and_get_experiment_run_routes(self):
        project = self._create_project()
        investigation = self.svc.create_investigation_record(
            self.alice_id, project["id"], "API study", "Why?")
        exp = self.svc.create_experiment(
            self.alice_id, project["id"], investigation["id"], "API run")
        self.svc.transition_experiment(self.alice_id, exp["id"], "planned")
        st, _, body = self._post(
            f"/api/experiments/{exp['id']}/runs", {},
            token=self.alice_token)
        self.assertEqual(st, 201)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["status"], "completed")
        self.assertEqual(data["adapter_id"], "deterministic_simulation")
        st, _, body = self._get(
            f"/api/experiments/{exp['id']}/runs", token=self.alice_token)
        self.assertEqual(st, 200)
        listed = json.loads(body.decode("utf-8"))
        self.assertEqual(listed["total"], 1)
        st, _, body = self._get(
            f"/api/experiment-runs/{data['id']}", token=self.alice_token)
        self.assertEqual(st, 200)
        fetched = json.loads(body.decode("utf-8"))
        self.assertEqual(fetched["id"], data["id"])
        st, _, _ = self._post(
            f"/api/experiments/{exp['id']}/runs", {}, token=None)
        self.assertEqual(st, 401)


class ExecutionMigrationTests(unittest.TestCase):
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
            columns = [r[1] for r in conn.execute(
                "PRAGMA table_info(experiment_runs)")]
            self.assertEqual(columns, RUN_COLUMNS)
            table_sql = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' "
                "AND name='experiment_runs'").fetchone()[0]
            self.assertIn("real_world_claim = 0", table_sql)
            self.assertIn("UNIQUE (experiment_id, run_number)", table_sql)
            indexes = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'")}
            self.assertIn("idx_experiment_runs_experiment_run", indexes)
            self.assertIn("idx_experiment_runs_status", indexes)
            self.assertEqual(
                [r[2] for r in conn.execute(
                    "PRAGMA index_info("
                    "'idx_experiment_runs_experiment_run')")],
                ["experiment_id", "run_number"])
            self.assertEqual(
                [r[2] for r in conn.execute(
                    "PRAGMA index_info('idx_experiment_runs_status')")],
                ["status"])
        finally:
            db.close()

    def _build_version_22_database(self, path):
        conn = sqlite3.connect(path)
        try:
            conn.executescript(SCHEMA_MIGRATIONS_DDL)
            conn.commit()
            for version, name, sql in MIGRATIONS:
                if version > 22:
                    break
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))", (version, name))
            conn.execute(USER_SQL)
            conn.execute(PROJECT_SQL)
            conn.execute(INVESTIGATION_SQL)
            conn.execute(EXPERIMENT_SQL)
            conn.commit()
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 22)
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("experiments", tables)
            self.assertNotIn("experiment_runs", tables)
            return {table: self._digest(conn, table) for table in (
                "projects", "investigations", "experiments")}
        finally:
            conn.close()

    def test_upgrade_from_22_preserves_rows_and_adds_experiment_runs(self):
        path = self._path("upgrade.sqlite")
        before = self._build_version_22_database(path)
        self.assertEqual(before["experiments"][0], 1)
        db = Database(path)
        try:
            self.assertEqual(db.schema_version(), 24)
            conn = db.connect()
            after = {table: self._digest(conn, table) for table in (
                "projects", "investigations", "experiments")}
            self.assertEqual(after, before)
            self.assertEqual(
                [r[1] for r in conn.execute(
                    "PRAGMA table_info(experiment_runs)")],
                RUN_COLUMNS)
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM experiment_runs").fetchone()[0], 0)
            row = conn.execute(
                "SELECT id, state, execution_mode FROM experiments "
                "WHERE id = 'exp-1'").fetchone()
            self.assertEqual(tuple(row), ("exp-1", "planned", "simulated"))
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 24)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
