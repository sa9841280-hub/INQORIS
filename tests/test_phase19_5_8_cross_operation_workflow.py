"""Phase 19.5.8 cross-operation workflow tests.

Uses real SQLite, the real HTTP server and real files in a temporary directory
set as CHAOSMIND_ANALYSIS_ROOTS. No mocks.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from chaosmind.collab.db import Database
from chaosmind.collab.execution_lifecycle import get_execution
from chaosmind.collab.migrations import MIGRATIONS
from chaosmind.collab.operation_workflows import get_workflow
from chaosmind.collab.operations import get
from chaosmind.collab.server import create_server


class CrossOperationWorkflowTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-8-")
        self.addCleanup(self.tmp.cleanup)
        self.base_root = os.path.join(self.tmp.name, "analysis_root")
        self.outside_root = os.path.join(self.tmp.name, "outside_root")
        os.makedirs(os.path.join(self.base_root, "pkg"))
        os.makedirs(self.outside_root)
        self.old_env = os.environ.get("CHAOSMIND_ANALYSIS_ROOTS")
        os.environ["CHAOSMIND_ANALYSIS_ROOTS"] = self.base_root

        def _restore_env():
            if self.old_env is None:
                os.environ.pop("CHAOSMIND_ANALYSIS_ROOTS", None)
            else:
                os.environ["CHAOSMIND_ANALYSIS_ROOTS"] = self.old_env

        self.addCleanup(_restore_env)
        self._write("pkg/__init__.py", "")
        self._write(
            "pkg/math_utils.py",
            "def add(left, right):\n"
            "    return left + right\n")
        self._write(
            "pkg/app.py",
            "from pkg.math_utils import add\n"
            "\n"
            "\n"
            "def total():\n"
            "    return add(1)\n")
        self.out_dir = os.path.join(self.base_root, "reports")
        self.review_op = get("code.review.static")
        self.report_op = get("code.review.report")
        self.workflow_op = get("workflow.code.review")

        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.base_url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        status, _, reg = self._json("POST", "/api/auth/register", {
            "username": "workflowuser", "email": "workflow@example.com",
            "password": "password123"})
        self.assertEqual(status, 201, reg)
        self.token = reg["token"]
        status, _, project = self._json("POST", "/api/projects", {
            "name": "Workflow Project", "visibility": "private"},
            token=self.token)
        self.assertEqual(status, 201, project)
        self.project_id = project["id"]

    def _stop_server(self):
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        try:
            self.httpd.server_close()
        except Exception:
            pass
        self.thread.join(timeout=5)
        try:
            self.svc.close()
        except Exception:
            pass

    def _write(self, relative, text):
        path = os.path.join(self.base_root, *relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def _json(self, method, path, body=None, token=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with self.opener.open(req) as resp:
                return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), json.loads(exc.read().decode("utf-8"))

    def _create(self, key, request, operation="workflow.code.review"):
        return self._json(
            "POST", "/api/projects/%s/executions" % self.project_id,
            {"domain": "software_debugging", "request": request,
             "idempotency_key": key, "max_attempts": 3,
             "operation": operation},
            token=self.token)

    def _run(self, execution_id):
        return self._json(
            "POST", "/api/executions/%s/run" % execution_id, {},
            token=self.token)

    def _retry(self, execution_id):
        return self._json(
            "POST", "/api/executions/%s/retry" % execution_id, {},
            token=self.token)

    def _steps(self, execution_id):
        status, _, body = self._json(
            "GET", "/api/executions/%s/steps" % execution_id,
            token=self.token)
        self.assertEqual(status, 200, body)
        return body["steps"]

    def _row(self, execution_id):
        with self.svc.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?",
                (execution_id,)).fetchone()
        return dict(row) if row is not None else None

    def _step_rows(self, execution_id):
        with self.svc.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM workflow_execution_steps WHERE execution_id = ? "
                "ORDER BY rowid ASC", (execution_id,)).fetchall()
        return [dict(row) for row in rows]

    def _review(self):
        return self.review_op.run({}, {"root": self.base_root})


class ReportOperationTests(CrossOperationWorkflowTestBase):
    def valid_report_request(self, **overrides):
        request = {
            "review": {"summary": {"findings": 0}, "findings": []},
            "out_dir": self.out_dir,
        }
        request.update(overrides)
        return request

    def test_01_report_validate_rejects_non_object_unknown_key_and_bad_review(self):
        for request in (None, [], "x", 1):
            self.assertEqual(self.report_op.validate(request),
                             ["request must be an object"])
        errors = self.report_op.validate(self.valid_report_request(bogus=1))
        self.assertIn("unknown request key: bogus", errors)
        for review, expected in (
            (None, "review is required"),
            ("x", "review must be an object"),
            ({"findings": []}, "review.summary must be an object"),
            ({"summary": {}}, "review.findings must be a list"),
        ):
            errors = self.report_op.validate(self.valid_report_request(review=review))
            self.assertIn(expected, errors, review)

    def test_02_report_validate_rejects_bad_out_dir_and_title(self):
        for request, expected in (
            (self.valid_report_request(out_dir=""), "out_dir is required"),
            (self.valid_report_request(out_dir="reports"), "out_dir must be an absolute path"),
            (self.valid_report_request(out_dir=self.outside_root),
             "out_dir is outside the allowed analysis roots"),
            (self.valid_report_request(title=None), "title must be a string"),
            (self.valid_report_request(title=5), "title must be a string"),
        ):
            errors = self.report_op.validate(request)
            self.assertIn(expected, errors, request)
        self.assertEqual(self.report_op.validate(self.valid_report_request(
            title="A title")), [])

    def test_03_report_run_writes_real_file_and_matches_sha256(self):
        review = self._review()
        result = self.report_op.run({}, {
            "review": review, "out_dir": self.out_dir,
            "title": "Fixture report"})
        path = result["report_path"]
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(os.path.dirname(path), os.path.realpath(self.out_dir))
        with open(path, "rb") as handle:
            raw = handle.read()
        self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["bytes"], len(raw))
        self.assertEqual(result["summary"], review["summary"])
        self.assertEqual(result["findings"], len(review["findings"]))
        self.assertTrue(result["generated_at"].endswith("Z"))
        text = raw.decode("utf-8")
        self.assertIn("# Fixture report", text)
        self.assertIn("pkg/app.py:5", text)
        self.assertIn("missing required argument 'right'", text)
        self.assertNotIn("No findings.", text)

    def test_04_unknown_workflow_name_uses_registry_error_with_known_names(self):
        with self.assertRaises(LookupError) as ctx:
            get_workflow("workflow.nope")
        message = str(ctx.exception)
        self.assertIn("workflow.nope", message)
        self.assertIn("workflow.code.review", message)
        with self.assertRaises(LookupError) as ctx:
            get("workflow.nope")
        self.assertIn("workflow.code.review", str(ctx.exception))


class WorkflowHttpTests(CrossOperationWorkflowTestBase):
    def test_05_real_two_step_workflow_succeeds_and_writes_report(self):
        status, _, created = self._create("workflow-e2e", {
            "root": self.base_root, "out_dir": self.out_dir,
            "title": "Two step review"})
        self.assertEqual(status, 201, created)
        self.assertEqual(created["operation"], "workflow.code.review")
        execution_id = created["id"]
        status, _, ran = self._run(execution_id)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "succeeded")
        row = self._row(execution_id)
        self.assertEqual(row["operation"], "workflow.code.review")
        result = json.loads(row["result_json"])
        self.assertEqual(result["workflow"], "workflow.code.review")
        self.assertEqual(result["status"], "succeeded")
        self.assertGreaterEqual(result["summary"]["findings"], 1)
        self.assertGreaterEqual(result["findings"], 1)
        self.assertTrue(os.path.isfile(result["report_path"]))
        with open(result["report_path"], "rb") as handle:
            raw = handle.read()
        self.assertEqual(result["report_sha256"], hashlib.sha256(raw).hexdigest())
        text = raw.decode("utf-8")
        self.assertIn("Two step review", text)
        self.assertIn("pkg/app.py:5", text)
        self.assertIn("missing required argument 'right'", text)

        steps = self._steps(execution_id)
        self.assertEqual([item["step_name"] for item in steps],
                         ["review", "report"])
        self.assertEqual([item["operation"] for item in steps],
                         ["code.review.static", "code.review.report"])
        self.assertEqual([item["status"] for item in steps],
                         ["succeeded", "succeeded"])
        self.assertEqual([item["attempt"] for item in steps], [1, 1])
        self.assertNotIn("input_json", steps[0])
        self.assertNotIn("output_json", steps[0])

    def test_06_failing_first_step_marks_report_skipped_and_no_report(self):
        missing_root = os.path.join(self.base_root, "missing_root")
        status, _, created = self._create("workflow-bad-review", {
            "root": missing_root, "out_dir": self.out_dir})
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        status, _, ran = self._run(execution_id)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "failed")
        row = self._row(execution_id)
        self.assertEqual(row["status"], "failed")
        error = json.loads(row["error_json"])
        self.assertIn("workflow step 'review' failed", error["message"])
        self.assertIn("existing directory", error["message"])
        steps = self._steps(execution_id)
        self.assertEqual([item["step_name"] for item in steps], ["review", "report"])
        self.assertEqual([item["status"] for item in steps], ["failed", "skipped"])
        self.assertEqual(steps[0]["attempt"], 1)
        self.assertIn("existing directory", steps[0]["error"])
        self.assertIn("review", steps[1]["error"])
        self.assertFalse(os.path.isdir(self.out_dir))

    def test_07_failing_second_step_then_retry_reuses_succeeded_review(self):
        os.makedirs(os.path.dirname(self.out_dir), exist_ok=True)
        with open(self.out_dir, "w", encoding="utf-8") as handle:
            handle.write("block the report directory")
        status, _, created = self._create("workflow-bad-report", {
            "root": self.base_root, "out_dir": self.out_dir})
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        status, _, ran = self._run(execution_id)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "failed")
        first_steps = self._step_rows(execution_id)
        self.assertEqual([item["status"] for item in first_steps],
                         ["succeeded", "failed"])
        self.assertEqual([item["attempt"] for item in first_steps], [1, 1])
        review_started = first_steps[0]["started_at"]
        review_output = first_steps[0]["output_json"]
        self.assertIn("cannot create report directory", first_steps[1]["error"])
        self.assertTrue(os.path.isfile(self.out_dir))

        os.remove(self.out_dir)
        status, _, retried = self._retry(execution_id)
        self.assertEqual(status, 200, retried)
        self.assertEqual(retried["status"], "succeeded")
        second_steps = self._step_rows(execution_id)
        self.assertEqual([item["status"] for item in second_steps],
                         ["succeeded", "succeeded"])
        self.assertEqual(second_steps[0]["attempt"], 1)
        self.assertEqual(second_steps[0]["started_at"], review_started)
        self.assertEqual(second_steps[0]["output_json"], review_output)
        self.assertEqual(second_steps[1]["attempt"], 2)
        result = json.loads(self._row(execution_id)["result_json"])
        self.assertTrue(os.path.isfile(result["report_path"]))
        with open(result["report_path"], "r", encoding="utf-8") as handle:
            self.assertIn("missing required argument 'right'", handle.read())

    def test_08_workflow_request_validation_fails_before_step_rows(self):
        status, _, created = self._create("workflow-invalid", {
            "root": self.base_root, "out_dir": "relative_reports"})
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        status, _, ran = self._run(execution_id)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "failed")
        row = self._row(execution_id)
        self.assertIn("out_dir must be an absolute path",
                      json.loads(row["error_json"])["message"])
        self.assertEqual(self._step_rows(execution_id), [])
        self.assertEqual(self._steps(execution_id), [])

    def test_09_steps_endpoint_for_non_workflow_is_empty(self):
        status, _, created = self._create(
            "not-a-workflow", {"root": self.base_root},
            operation="code.review.static")
        self.assertEqual(status, 201, created)
        self.assertEqual(self._steps(created["id"]), [])


class WorkflowMigrationTests(CrossOperationWorkflowTestBase):
    def test_10_fresh_schema_30_and_upgrade_from_28(self):
        fresh = Database(os.path.join(self.tmp.name, "fresh.sqlite"))
        self.addCleanup(fresh.close)
        self.assertEqual(fresh.schema_version(), 36)
        conn = fresh.connect()
        versions = [row[0] for row in conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version")]
        self.assertEqual(versions, list(range(1, 36)))
        columns = {row[1] for row in conn.execute(
            "PRAGMA table_info(workflow_execution_steps)")}
        self.assertEqual(columns, {
            "execution_id", "step_name", "operation", "status", "attempt",
            "input_json", "output_json", "error", "started_at", "finished_at",
        })

        path = os.path.join(self.tmp.name, "upgrade.sqlite")
        raw = sqlite3.connect(path)
        try:
            raw.executescript(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
            raw.commit()
            for version, name, sql in MIGRATIONS:
                if version > 28:
                    break
                raw.executescript(sql)
                raw.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))", (version, name))
            raw.execute(
                "INSERT INTO users (id, username, email, display_name, bio, "
                "password_hash, password_salt, password_iterations, is_active, "
                "created_at, updated_at) VALUES "
                "('user-old', 'olduser', 'old@example.com', 'Old User', '', "
                "'h', 's', 0, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
            raw.execute(
                "INSERT INTO projects (id, slug, name, description, owner_id, "
                "org_id, team_id, visibility, status, category, tags_json, "
                "created_at, updated_at, archived_at) VALUES "
                "('proj-old', 'proj-old', 'Old Project', '', 'user-old', NULL, "
                "NULL, 'private', 'active', NULL, '[]', "
                "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', NULL)")
            raw.execute(
                "INSERT INTO workflow_executions (id, project_id, actor_id, "
                "domain, status, idempotency_key, request_json, created_at, "
                "updated_at) VALUES ('exec-old', 'proj-old', 'user-old', "
                "'software_debugging', 'queued', 'old-key', '{}', "
                "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
            raw.commit()
            self.assertEqual(
                raw.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 28)
        finally:
            raw.close()
        upgraded = Database(path)
        self.addCleanup(upgraded.close)
        self.assertEqual(upgraded.schema_version(), 36)
        old = get_execution(upgraded, "exec-old")
        self.assertEqual(old["operation"], "workflow.execution")
        with upgraded.transaction() as conn:
            table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name='workflow_execution_steps'").fetchone()
        self.assertIsNotNone(table)


if __name__ == "__main__":
    unittest.main()
