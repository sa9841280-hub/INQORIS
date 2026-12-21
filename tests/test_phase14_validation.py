"""Tests for the Phase 14 comparison and validation engine."""

import hashlib
import inspect
import json
import os
import sqlite3
import tempfile
import time
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from chaosmind.collab.execution_adapters import (
    AdapterNotFoundError,
    ExecutionAdapter,
    ExecutionOutcome,
    MAX_TIMEOUT_SECONDS,
    get_adapter,
    register_adapter,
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
    "('inv-1', 'proj-1', 'user-1', 'exec-1', 'engineering', 'active', "
    "'{}', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', "
    "'Study', 'Q?', 'active')"
)

EXPERIMENT_SQL = (
    "INSERT INTO experiments (id, project_id, investigation_id, title, "
    "state, execution_mode, inputs_json, parameters_json, "
    "config_fingerprint, created_by, created_at, updated_at) VALUES "
    "('exp-1', 'proj-1', 'inv-1', 'Old experiment', 'planned', 'simulated', "
    "'{}', '{}', 'old-fingerprint', 'user-1', "
    "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
)

RUN_SQL = (
    "INSERT INTO experiment_runs (id, experiment_id, run_number, "
    "adapter_id, adapter_version, execution_mode, status, started_at, seed, "
    "inputs_json, parameters_json, config_fingerprint, created_by) VALUES "
    "('run-1', 'exp-1', 1, 'deterministic_simulation', '1', 'simulated', "
    "'completed', '2026-01-01T00:00:00Z', 1, '{}', '{}', 'fp', 'user-1')"
)

VALIDATION_COLUMNS = [
    "id", "experiment_id", "run_id", "project_id", "kind", "overall",
    "criteria_json", "notes", "validated_by", "created_at",
]

METRICS = [
    {"name": "accuracy", "direction": "higher_is_better", "unit": "ratio"},
    {"name": "latency_ms", "direction": "lower_is_better", "unit": "ms"},
]


class _OutputAdapter(ExecutionAdapter):
    adapter_id = "test_metric_adapter"
    adapter_version = "1"
    supported_modes = ("simulated",)

    def capabilities(self):
        return {"deterministic": True,
                "max_timeout_seconds": MAX_TIMEOUT_SECONDS}

    def validate_inputs(self, request):
        return None

    def execute(self, request):
        output = request.inputs.get("output", {})
        if not isinstance(output, dict):
            output = {}
        return ExecutionOutcome(
            status="completed", output=output, metrics={}, warnings=[],
            error=None, adapter_id=self.adapter_id,
            adapter_version=self.adapter_version, duration_ms=0,
            deterministic=True)


class _FailAdapter(_OutputAdapter):
    adapter_id = "test_metric_fail_adapter"

    def execute(self, request):
        raise RuntimeError("metric adapter failure")


class _TimeoutAdapter(_OutputAdapter):
    adapter_id = "test_metric_timeout_adapter"

    def execute(self, request):
        time.sleep(0.4)
        return super().execute(request)


def _ensure_adapter(adapter):
    try:
        return get_adapter(adapter.adapter_id)
    except AdapterNotFoundError:
        return register_adapter(adapter)


class ValidationServiceTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        _ensure_adapter(_OutputAdapter())
        _ensure_adapter(_FailAdapter())
        _ensure_adapter(_TimeoutAdapter())
        self.project = self._create_project(
            self.alice, "Validation Project", org_id=self.org["id"])
        self.investigation = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"], "Thermal study",
            "Why does cell 3 overheat?")
        self.other_project = self._create_project(
            self.alice, "Other Validation Project", org_id=self.org["id"])
        self.other_investigation = self.svc.create_investigation_record(
            self.alice["id"], self.other_project["id"], "Other study",
            "Other question?")
        self.dave = self._reg("dave")

    def _join_project(self, user, role):
        inv = self.svc.invite_project_member(
            self.alice["id"], self.project["id"], user["email"], role)
        self.svc.accept_invitation(user["id"], inv["token"])

    def _org_admin(self, username):
        user = self._reg(username)
        self._join_org(self.org["id"], self.alice["id"], user, "admin")
        return user

    def _activity_rows(self, action, target_id):
        with self.svc.db.transaction() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM activity_events WHERE action = ? "
                "AND target_id = ?", (action, target_id)).fetchall()]

    def _experiment(self, output=None, *, group_id="grp-a", metrics=None,
                    success_criteria=None, project=None,
                    investigation=None):
        project = project or self.project
        investigation = investigation or self.investigation
        exp = self.svc.create_experiment(
            self.alice["id"], project["id"], investigation["id"],
            "Run experiment", group_id=group_id,
            inputs={"output": output if output is not None else {}},
            metrics=metrics or [],
            success_criteria=success_criteria or [])
        return self.svc.transition_experiment(
            self.alice["id"], exp["id"], "planned")

    def _run(self, output, *, group_id="grp-a", metrics=None,
             success_criteria=None, project=None, investigation=None,
             adapter_id="test_metric_adapter", timeout_seconds=None):
        exp = self._experiment(
            output, group_id=group_id, metrics=metrics,
            success_criteria=success_criteria, project=project,
            investigation=investigation)
        return self.svc.start_experiment_run(
            self.alice["id"], exp["id"], adapter_id=adapter_id,
            timeout_seconds=timeout_seconds)

    def _validation_row(self, validation_id):
        with self.svc.db.transaction() as conn:
            return dict(conn.execute(
                "SELECT * FROM experiment_validations WHERE id = ?",
                (validation_id,)).fetchone())

    def test_compare_higher_lower_missing_and_all_missing(self):
        run1 = self._run({"accuracy": 0.8, "latency_ms": 10},
                         metrics=METRICS)
        run2 = self._run({"accuracy": 0.9, "latency_ms": 20},
                         metrics=METRICS)
        comparison = self.svc.compare_experiment_runs(
            self.alice["id"], self.project["id"], [run1["id"], run2["id"]])
        by_name = {m["name"]: m for m in comparison["metrics"]}
        self.assertEqual(by_name["accuracy"]["best_run_id"], run2["id"])
        self.assertEqual(by_name["latency_ms"]["best_run_id"], run1["id"])
        self.assertEqual(comparison["uncertainty"]["runs_compared"], 2)
        self.assertAlmostEqual(
            comparison["uncertainty"]["per_metric_spread"]["accuracy"], 0.1)
        missing_req = [
            {"name": "accuracy", "direction": "higher_is_better",
             "unit": "ratio"},
            {"name": "latency_ms", "direction": "lower_is_better",
             "unit": "ms"},
            {"name": "cost", "direction": "lower_is_better", "unit": "usd"},
            {"name": "ghost", "direction": "higher_is_better", "unit": None},
        ]
        run3 = self._run({"accuracy": 0.7, "latency_ms": 5, "cost": 3},
                         metrics=missing_req)
        run4 = self._run({"accuracy": 0.75, "latency_ms": 6},
                         metrics=missing_req)
        extra = self.svc.compare_experiment_runs(
            self.alice["id"], self.project["id"],
            [run3["id"], run4["id"]], metrics=missing_req)
        extra_by_name = {m["name"]: m for m in extra["metrics"]}
        cost = extra_by_name["cost"]
        self.assertEqual(cost["best_run_id"], run3["id"])
        cost_values = {v["run_id"]: v["value"] for v in cost["values"]}
        self.assertEqual(cost_values[run4["id"]], None)
        self.assertIn(run4["id"], cost["missing"])
        latency_values = {
            v["run_id"]: v["value"]
            for v in extra_by_name["latency_ms"]["values"]}
        self.assertEqual(latency_values[run4["id"]], 6)
        ghost = extra_by_name["ghost"]
        self.assertIsNone(ghost["best_run_id"])
        self.assertEqual(set(ghost["missing"]),
                         {run3["id"], run4["id"]})
        self.assertTrue(any(
            item["metric"] == "cost" and item["run_id"] == run4["id"]
            for item in extra["missing_data"]))
        self.assertGreaterEqual(
            extra["uncertainty"]["runs_with_missing_data"], 1)

    def test_compare_missing_never_zero_for_lower_direction(self):
        run1 = self._run({"latency_ms": 10}, metrics=METRICS)
        run2 = self._run({}, metrics=METRICS)
        comparison = self.svc.compare_experiment_runs(
            self.alice["id"], self.project["id"], [run1["id"], run2["id"]])
        latency = {m["name"]: m for m in comparison["metrics"]}["latency_ms"]
        self.assertEqual(latency["best_run_id"], run1["id"])
        values = {v["run_id"]: v["value"] for v in latency["values"]}
        self.assertIsNone(values[run2["id"]])

    def test_compare_deterministic_and_ordered_by_run_number_then_id(self):
        run_a = self._run({"accuracy": 0.5, "latency_ms": 10},
                          metrics=METRICS)
        run_b = self._run({"accuracy": 0.6, "latency_ms": 20},
                          metrics=METRICS)
        first = self.svc.compare_experiment_runs(
            self.alice["id"], self.project["id"], [run_a["id"], run_b["id"]])
        second = self.svc.compare_experiment_runs(
            self.alice["id"], self.project["id"], [run_b["id"], run_a["id"]])
        self.assertEqual(json.dumps(first), json.dumps(second))
        expected_order = [row["id"] for row in sorted(
            (run_a, run_b), key=lambda r: (r["run_number"], r["id"]))]
        actual_order = [v["run_id"]
                        for v in first["metrics"][0]["values"]]
        self.assertEqual(actual_order, expected_order)

    def test_compare_refused_across_projects_groups_and_incomplete_runs(self):
        run_a = self._run({"accuracy": 0.5}, group_id="grp-a",
                          metrics=METRICS)
        run_b = self._run({"accuracy": 0.6}, group_id="grp-b",
                          metrics=METRICS)
        with self.assertRaises(ValidationError) as cm:
            self.svc.compare_experiment_runs(
                self.alice["id"], self.project["id"],
                [run_a["id"], run_b["id"]])
        self.assertIn("group", str(cm.exception).lower())
        other_run = self._run(
            {"accuracy": 0.7}, project=self.other_project,
            investigation=self.other_investigation, group_id="grp-a",
            metrics=METRICS)
        with self.assertRaises(ValidationError) as cm:
            self.svc.compare_experiment_runs(
                self.alice["id"], self.project["id"],
                [run_a["id"], other_run["id"]])
        self.assertIn("project", str(cm.exception).lower())
        failed_run = self._run(
            {}, group_id="grp-a", adapter_id="test_metric_fail_adapter")
        with self.assertRaises(ValidationError) as cm:
            self.svc.compare_experiment_runs(
                self.alice["id"], self.project["id"],
                [run_a["id"], failed_run["id"]])
        self.assertIn("failed", str(cm.exception))
        timeout_run = self._run(
            {}, group_id="grp-a", adapter_id="test_metric_timeout_adapter",
            timeout_seconds=0.05)
        with self.assertRaises(ValidationError) as cm:
            self.svc.compare_experiment_runs(
                self.alice["id"], self.project["id"],
                [run_a["id"], timeout_run["id"]])
        self.assertIn("timeout", str(cm.exception))

    def test_report_renders_tables_and_no_real_world_validation_line(self):
        run1 = self._run({"accuracy": 0.8, "latency_ms": 10},
                         metrics=METRICS)
        run2 = self._run({"accuracy": 0.9, "latency_ms": 20},
                         metrics=METRICS)
        comparison = self.svc.compare_experiment_runs(
            self.alice["id"], self.project["id"], [run1["id"], run2["id"]])
        report = self.svc.render_experiment_comparison_report(comparison)
        self.assertEqual(report.count("## Metric:"), 2)
        self.assertIn("## Metric: accuracy", report)
        self.assertIn("## Metric: latency_ms", report)
        self.assertIn("| Run | Experiment | Value |", report)
        self.assertIn("## Missing data", report)
        self.assertIn("never a real-world validation", report)

    def test_criteria_overall_states_and_optional_criterion(self):
        run = self._run({"accuracy": 0.9, "latency_ms": 12},
                        success_criteria=[
                            {"name": "accuracy high",
                             "metric": "accuracy", "operator": ">=",
                             "value": 0.8, "required": True},
                            {"name": "latency low",
                             "metric": "latency_ms", "operator": "<=",
                             "value": 15, "required": True}])
        met = self.svc.evaluate_experiment_run(self.alice["id"], run["id"])
        self.assertEqual(met["overall"], "met")
        self.assertEqual(met["kind"], "automated")
        failed = self.svc.evaluate_experiment_run(
            self.alice["id"], run["id"], criteria=[
                {"name": "accuracy strict", "metric": "accuracy",
                 "operator": ">", "value": 0.95, "required": True}])
        self.assertEqual(failed["overall"], "not_met")
        missing = self.svc.evaluate_experiment_run(
            self.alice["id"], run["id"], criteria=[
                {"name": "speed", "metric": "not_present",
                 "operator": ">=", "value": 1, "required": True}])
        self.assertEqual(missing["overall"], "insufficient_data")
        entry = missing["criteria"][0]
        self.assertIsNone(entry["observed"])
        self.assertIsNone(entry["met"])
        self.assertEqual(entry["reason"], "metric missing")
        optional = self.svc.evaluate_experiment_run(
            self.alice["id"], run["id"], criteria=[
                {"name": "accuracy required", "metric": "accuracy",
                 "operator": ">=", "value": 0.8, "required": True},
                {"name": "optional stretch", "metric": "accuracy",
                 "operator": ">", "value": 0.99, "required": False}])
        self.assertEqual(optional["overall"], "met")
        self.assertFalse(optional["criteria"][1]["met"])
        text_run = self._run({"note": "high"})
        non_numeric = self.svc.evaluate_experiment_run(
            self.alice["id"], text_run["id"], criteria=[
                {"name": "bad value", "metric": "note",
                 "operator": ">=", "value": 1, "required": True}])
        self.assertEqual(non_numeric["overall"], "insufficient_data")
        self.assertEqual(non_numeric["criteria"][0]["observed"], "high")
        self.assertIsNone(non_numeric["criteria"][0]["met"])
        self.assertEqual(non_numeric["criteria"][0]["reason"],
                         "value not numeric")

    def test_criteria_operator_coverage_and_no_run_output(self):
        run = self._run({"x": 10})
        cases = (
            (">=", 10, None, True),
            ("<=", 10, None, True),
            (">", 9, None, True),
            ("<", 11, None, True),
            ("==", 10, None, True),
            ("within_tolerance", 10, 0, True),
            ("within_tolerance", 12, 1, False),
        )
        for operator, value, tolerance, expected_met in cases:
            criterion = {"name": "c", "metric": "x", "operator": operator,
                         "value": value, "required": True}
            if tolerance is not None:
                criterion["tolerance"] = tolerance
            result = self.svc.evaluate_experiment_run(
                self.alice["id"], run["id"], criteria=[criterion])
            self.assertEqual(result["criteria"][0]["met"], expected_met,
                             msg=operator)
            self.assertEqual(result["overall"],
                             "met" if expected_met else "not_met")
        empty = self._run({})
        none_result = self.svc.evaluate_experiment_run(
            self.alice["id"], empty["id"], criteria=[
                {"name": "c", "metric": "x", "operator": ">=",
                 "value": 1, "required": True}])
        self.assertEqual(none_result["overall"], "insufficient_data")
        self.assertEqual(none_result["criteria"][0]["reason"],
                         "no run output")
        failed_run = self._run(
            {}, adapter_id="test_metric_fail_adapter")
        with self.assertRaises(ValidationError) as cm:
            self.svc.evaluate_experiment_run(
                self.alice["id"], failed_run["id"], criteria=[])
        self.assertIn("failed", str(cm.exception))
        timeout_run = self._run(
            {}, adapter_id="test_metric_timeout_adapter",
            timeout_seconds=0.05)
        with self.assertRaises(ValidationError) as cm:
            self.svc.evaluate_experiment_run(
                self.alice["id"], timeout_run["id"], criteria=[])
        self.assertIn("timeout", str(cm.exception))

    def test_kind_cannot_be_set_by_automated_path(self):
        run = self._run({"accuracy": 0.9})
        params = inspect.signature(
            self.svc.evaluate_experiment_run).parameters
        self.assertEqual(list(params), ["actor_id", "run_id", "criteria"])
        result = self.svc.evaluate_experiment_run(
            self.alice["id"], run["id"], criteria=[
                {"name": "a", "metric": "accuracy", "operator": ">=",
                 "value": 0.5, "required": True, "kind": "human_review"}])
        self.assertEqual(result["kind"], "automated")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.svc.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO experiment_validations (id, experiment_id, "
                    "run_id, project_id, kind, overall, criteria_json, notes, "
                    "validated_by, created_at) VALUES ('bad-kind', ?, ?, ?, "
                    "'bogus', 'met', '[]', NULL, ?, "
                    "'2026-01-01T00:00:00Z')",
                    (run["experiment_id"], run["id"], self.project["id"],
                     self.alice["id"]))

    def test_human_review_requires_admin_and_adds_new_row(self):
        self._join_project(self.bob, "contributor")
        run = self._run({"accuracy": 0.9})
        auto = self.svc.evaluate_experiment_run(self.alice["id"], run["id"])
        with self.assertRaises(ForbiddenError):
            self.svc.record_human_review(
                self.bob["id"], auto["id"], "bob cannot review")
        with self.assertRaises(NotFoundError):
            self.svc.record_human_review(
                self.dave["id"], auto["id"], "outsider")
        reviewed = self.svc.record_human_review(
            self.carol["id"], auto["id"], "checked values")
        self.assertNotEqual(reviewed["id"], auto["id"])
        self.assertEqual(reviewed["validated_by"], self.carol["id"])
        self.assertEqual(reviewed["kind"], "human_review")
        self.assertEqual(reviewed["overall"], auto["overall"])
        self.assertEqual(reviewed["run_id"], auto["run_id"])
        self.assertEqual(reviewed["notes"], "checked values")
        old = self._validation_row(auto["id"])
        self.assertEqual(old["kind"], "automated")
        self.assertIsNone(old["notes"])

    def test_independent_verification_requires_different_admin(self):
        self._join_project(self.bob, "contributor")
        erin = self._org_admin("erin")
        run = self._run({"accuracy": 0.9})
        auto = self.svc.evaluate_experiment_run(self.alice["id"], run["id"])
        reviewed = self.svc.record_human_review(
            erin["id"], auto["id"], "erin human review")
        self.assertEqual(reviewed["validated_by"], erin["id"])
        with self.assertRaises(ForbiddenError) as cm:
            self.svc.record_independent_verification(
                self.alice["id"], reviewed["id"], "creator cannot verify")
        self.assertIn("creator", str(cm.exception).lower())
        verified = self.svc.record_independent_verification(
            self.carol["id"], reviewed["id"], "independent check")
        self.assertNotEqual(verified["id"], reviewed["id"])
        self.assertEqual(verified["kind"], "independent_verification")
        self.assertEqual(verified["overall"], reviewed["overall"])
        self.assertEqual(verified["run_id"], run["id"])
        self.assertEqual(self._validation_row(reviewed["id"])["kind"],
                         "human_review")
        self.assertEqual(self._validation_row(auto["id"])["kind"],
                         "automated")
        run2 = self._run({"accuracy": 0.95})
        auto2 = self.svc.evaluate_experiment_run(
            self.alice["id"], run2["id"])
        carol_review = self.svc.record_human_review(
            self.carol["id"], auto2["id"], "carol review")
        with self.assertRaises(ForbiddenError) as cm:
            self.svc.record_independent_verification(
                self.carol["id"], carol_review["id"], "self verify")
        self.assertIn("human review", str(cm.exception).lower())
        with self.assertRaises(ForbiddenError):
            self.svc.record_independent_verification(
                self.alice["id"], carol_review["id"], "creator")
        with self.assertRaises(ForbiddenError):
            self.svc.record_independent_verification(
                self.bob["id"], carol_review["id"], "not admin")

    def test_human_review_refused_for_experiment_creator(self):
        run = self._run({"accuracy": 0.9})
        auto = self.svc.evaluate_experiment_run(self.alice["id"], run["id"])
        with self.assertRaises(ForbiddenError) as cm:
            self.svc.record_human_review(
                self.alice["id"], auto["id"], "creator cannot review")
        self.assertIn("creator", str(cm.exception).lower())
        listed = self.svc.list_experiment_validations(
            self.alice["id"], run["experiment_id"])
        self.assertEqual(listed["total"], 1)

    def test_human_review_refused_for_run_starter(self):
        exp = self._experiment({"accuracy": 0.9})
        run = self.svc.start_experiment_run(
            self.carol["id"], exp["id"], adapter_id="test_metric_adapter")
        self.assertEqual(run["created_by"], self.carol["id"])
        auto = self.svc.evaluate_experiment_run(self.alice["id"], run["id"])
        with self.assertRaises(ForbiddenError) as cm:
            self.svc.record_human_review(
                self.carol["id"], auto["id"], "starter cannot review")
        self.assertIn("starter", str(cm.exception).lower())
        listed = self.svc.list_experiment_validations(
            self.alice["id"], run["experiment_id"])
        self.assertEqual(listed["total"], 1)

    def test_human_review_allowed_for_independent_admin(self):
        erin = self._org_admin("erin")
        run = self._run({"accuracy": 0.9})
        auto = self.svc.evaluate_experiment_run(self.alice["id"], run["id"])
        reviewed = self.svc.record_human_review(
            erin["id"], auto["id"], "independent admin review")
        self.assertNotEqual(reviewed["id"], auto["id"])
        self.assertEqual(reviewed["kind"], "human_review")
        self.assertEqual(reviewed["validated_by"], erin["id"])
        self.assertEqual(reviewed["overall"], auto["overall"])
        listed = self.svc.list_experiment_validations(
            self.alice["id"], run["experiment_id"])
        self.assertEqual(listed["total"], 2)

    def test_compare_hidden_project_run_is_not_found_and_group_mismatch_is_validation_error(self):
        run_a = self._run({"accuracy": 0.9}, group_id="grp-a")
        dave_project = self.svc.create_project(
            self.dave["id"], "Dave Project")
        with self.assertRaises(NotFoundError) as missing:
            self.svc.compare_experiment_runs(
                self.dave["id"], dave_project["id"], ["missing-run"])
        with self.assertRaises(NotFoundError) as hidden:
            self.svc.compare_experiment_runs(
                self.dave["id"], dave_project["id"], [run_a["id"]])
        self.assertEqual(str(missing.exception), str(hidden.exception))
        run_b = self._run({"accuracy": 0.8}, group_id="grp-b")
        with self.assertRaises(ValidationError) as cm:
            self.svc.compare_experiment_runs(
                self.alice["id"], self.project["id"],
                [run_a["id"], run_b["id"]])
        self.assertIn("group", str(cm.exception).lower())

    def test_validation_recorded_activity(self):
        run = self._run({"accuracy": 0.9})
        auto = self.svc.evaluate_experiment_run(self.alice["id"], run["id"])
        rows = self._activity_rows("experiment.validation_recorded", auto["id"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor_id"], self.alice["id"])
        self.assertEqual(rows[0]["project_id"], self.project["id"])
        self.assertEqual(rows[0]["org_id"], self.org["id"])

    def test_human_review_recorded_activity(self):
        erin = self._org_admin("erin")
        run = self._run({"accuracy": 0.9})
        auto = self.svc.evaluate_experiment_run(self.alice["id"], run["id"])
        review = self.svc.record_human_review(
            erin["id"], auto["id"], "activity review")
        rows = self._activity_rows("experiment.review_recorded", review["id"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor_id"], erin["id"])
        self.assertEqual(rows[0]["project_id"], self.project["id"])
        self.assertEqual(rows[0]["org_id"], self.org["id"])

    def test_independent_verification_recorded_activity(self):
        erin = self._org_admin("erin")
        run = self._run({"accuracy": 0.9})
        auto = self.svc.evaluate_experiment_run(self.alice["id"], run["id"])
        review = self.svc.record_human_review(
            erin["id"], auto["id"], "activity review")
        verified = self.svc.record_independent_verification(
            self.carol["id"], review["id"], "activity verification")
        rows = self._activity_rows(
            "experiment.verification_recorded", verified["id"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor_id"], self.carol["id"])
        self.assertEqual(rows[0]["project_id"], self.project["id"])
        self.assertEqual(rows[0]["org_id"], self.org["id"])

    def test_evidence_linked_activity(self):
        self.svc.add_investigation_ref(
            self.alice["id"], self.investigation["id"], "hypothesis",
            "hyp-activity", label="H")
        run = self._run({"accuracy": 0.9})
        self.svc.link_run_evidence(
            self.alice["id"], run["id"], "hyp-activity", "supports",
            "activity note")
        rows = self._activity_rows("experiment.evidence_linked", run["id"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor_id"], self.alice["id"])
        self.assertEqual(rows[0]["project_id"], self.project["id"])
        self.assertEqual(rows[0]["org_id"], self.org["id"])

    def test_no_update_or_delete_methods_for_runs_validations_evidence(self):
        names = [n for n in dir(self.svc) if any(
            prefix in n for prefix in
            ("update", "delete", "remove")) and any(
            token in n for token in
            ("experiment_run", "validation", "evidence"))]
        self.assertEqual(names, [])
        for name in (
                "update_experiment_run", "delete_experiment_run",
                "update_experiment_validation",
                "delete_experiment_validation",
                "update_validation", "delete_validation",
                "update_run_evidence", "delete_run_evidence",
                "remove_run_evidence"):
            self.assertFalse(hasattr(self.svc, name))

    def test_evidence_links_supports_contradicts_and_refusals(self):
        self.svc.add_investigation_ref(
            self.alice["id"], self.investigation["id"], "hypothesis",
            "hyp-1", label="H1")
        run1 = self._run({"accuracy": 0.9})
        run2 = self._run({"accuracy": 0.4})
        link1 = self.svc.link_run_evidence(
            self.alice["id"], run1["id"], "hyp-1", "supports",
            "consistent with H1")
        self.assertEqual(link1["target_type"], "evidence")
        self.assertEqual(link1["target_id"], run1["id"])
        self.assertEqual(link1["label"], "supports")
        self.assertEqual(link1["relation"], "supports")
        self.assertEqual(link1["note"], "consistent with H1")
        listed1 = self.svc.list_run_evidence(self.alice["id"], run1["id"])
        self.assertEqual(listed1["total"], 1)
        self.assertEqual(listed1["items"][0]["relation"], "supports")
        self.assertEqual(listed1["items"][0]["note"], "consistent with H1")
        with self.assertRaises(ValidationError):
            self.svc.add_investigation_ref(
                self.alice["id"], self.investigation["id"], "evidence",
                run1["id"], label="contradicts")
        with self.assertRaises(ValidationError):
            self.svc.remove_investigation_ref(
                self.alice["id"], self.investigation["id"], link1["id"])
        self.assertEqual(
            self.svc.list_run_evidence(self.alice["id"], run1["id"])
            ["total"], 1)
        link2 = self.svc.link_run_evidence(
            self.alice["id"], run2["id"], "hyp-1", "contradicts",
            "opposite of H1")
        self.assertEqual(link2["label"], "contradicts")
        listed2 = self.svc.list_run_evidence(self.alice["id"], run2["id"])
        self.assertEqual(listed2["items"][0]["relation"], "contradicts")
        self.assertEqual(listed2["items"][0]["note"], "opposite of H1")
        with self.assertRaises(ValidationError) as cm:
            self.svc.link_run_evidence(
                self.alice["id"], run1["id"], "hyp-missing", "supports")
        self.assertIn("hypothesis", str(cm.exception).lower())
        with self.assertRaises(ValidationError):
            self.svc.link_run_evidence(
                self.alice["id"], run1["id"], "hyp-1", "neutral")
        with self.assertRaises(ConflictError):
            self.svc.link_run_evidence(
                self.alice["id"], run1["id"], "hyp-1", "contradicts")
        failed_run = self._run({}, adapter_id="test_metric_fail_adapter")
        with self.assertRaises(ValidationError) as cm:
            self.svc.link_run_evidence(
                self.alice["id"], failed_run["id"], "hyp-1", "supports")
        self.assertIn("failed", str(cm.exception))
        with self.svc.db.transaction() as conn:
            ref = conn.execute(
                "SELECT target_type, target_id, label FROM investigation_refs "
                "WHERE investigation_id = ? AND target_type = 'evidence' "
                "AND target_id = ?",
                (self.investigation["id"], run1["id"])).fetchone()
            self.assertEqual(tuple(ref), ("evidence", run1["id"], "supports"))

    def test_grants_viewer_reads_comparison_not_validations_outsider_404(self):
        self._join_project(self.bob, "viewer")
        run1 = self._run({"accuracy": 0.8}, metrics=METRICS)
        run2 = self._run({"accuracy": 0.9}, metrics=METRICS)
        comparison = self.svc.compare_experiment_runs(
            self.bob["id"], self.project["id"], [run1["id"], run2["id"]])
        self.assertEqual(len(comparison["metrics"]), 2)
        self.assertEqual(
            self.svc.list_run_evidence(self.bob["id"], run1["id"])["total"],
            0)
        with self.assertRaises(ForbiddenError):
            self.svc.evaluate_experiment_run(self.bob["id"], run1["id"])
        with self.assertRaises(NotFoundError):
            self.svc.compare_experiment_runs(
                self.dave["id"], self.project["id"],
                [run1["id"], run2["id"]])
        with self.assertRaises(NotFoundError):
            self.svc.evaluate_experiment_run(self.dave["id"], run1["id"])
        with self.assertRaises(NotFoundError):
            self.svc.list_run_evidence(self.dave["id"], run1["id"])


class ValidationMigrationTests(unittest.TestCase):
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
            columns = [r[1] for r in conn.execute(
                "PRAGMA table_info(experiment_validations)")]
            self.assertEqual(columns, VALIDATION_COLUMNS)
            table_sql = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' "
                "AND name='experiment_validations'").fetchone()[0]
            self.assertIn("kind IN ('automated','human_review',"
                          "'independent_verification')", table_sql)
            self.assertIn("overall IN ('met','not_met','insufficient_data')",
                          table_sql)
            indexes = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'")}
            self.assertIn("idx_experiment_validations_experiment_id",
                          indexes)
            self.assertIn("idx_experiment_validations_run_id", indexes)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM experiment_validations")
                .fetchone()[0], 0)
        finally:
            db.close()

    def _build_version_23_database(self, path):
        conn = sqlite3.connect(path)
        try:
            conn.executescript(SCHEMA_MIGRATIONS_DDL)
            conn.commit()
            for version, name, sql in MIGRATIONS:
                if version > 23:
                    break
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))", (version, name))
            conn.execute(USER_SQL)
            conn.execute(PROJECT_SQL)
            conn.execute(INVESTIGATION_SQL)
            conn.execute(EXPERIMENT_SQL)
            conn.execute(RUN_SQL)
            conn.commit()
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 23)
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("experiment_runs", tables)
            self.assertNotIn("experiment_validations", tables)
            return {table: self._digest(conn, table) for table in (
                "projects", "investigations", "experiments",
                "experiment_runs")}
        finally:
            conn.close()

    def test_upgrade_from_23_preserves_rows_and_adds_validations(self):
        path = self._path("upgrade.sqlite")
        before = self._build_version_23_database(path)
        self.assertEqual(before["experiment_runs"][0], 1)
        db = Database(path)
        try:
            self.assertEqual(db.schema_version(), 24)
            conn = db.connect()
            after = {table: self._digest(conn, table) for table in (
                "projects", "investigations", "experiments",
                "experiment_runs")}
            self.assertEqual(after, before)
            self.assertEqual(
                [r[1] for r in conn.execute(
                    "PRAGMA table_info(experiment_validations)")],
                VALIDATION_COLUMNS)
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM experiment_validations").fetchone()[0],
                0)
            row = conn.execute(
                "SELECT id, status FROM experiment_runs "
                "WHERE id = 'run-1'").fetchone()
            self.assertEqual(tuple(row), ("run-1", "completed"))
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 24)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
