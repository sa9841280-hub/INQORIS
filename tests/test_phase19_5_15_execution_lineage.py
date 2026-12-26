"""Phase 19.5.15 execution lineage tests.

Real SQLite files, the real migration list and the real HTTP server.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_15_execution_lineage -v
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid

from chaosmind.collab.db import Database
from chaosmind.collab.execution_lifecycle import get_execution
from chaosmind.collab.migrations import MIGRATIONS
from chaosmind.collab.server import create_server


def _build_old_database(path, max_version):
    """Handwritten old database: apply only migrations up to max_version."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, "
            "name TEXT NOT NULL, applied_at TEXT NOT NULL)")
        for version, name, sql in MIGRATIONS:
            if version > max_version:
                continue
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations(version, name, applied_at) "
                "VALUES (?, ?, datetime('now'))", (version, name))
        conn.commit()
    finally:
        conn.close()


class MigrationLineageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-15-mig-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")

    def test_01_fresh_database_reaches_version_32_with_parent_column(self):
        db = Database(self.db_path)
        try:
            self.assertEqual(db.schema_version(), 32)
        finally:
            db.close()
        conn = sqlite3.connect(self.db_path)
        try:
            columns = {row[1] for row in conn.execute(
                "PRAGMA table_info(workflow_executions)")}
            self.assertIn("parent_execution_id", columns)
            indexes = {row[1] for row in conn.execute(
                "PRAGMA index_list(workflow_executions)")}
            self.assertIn("idx_workflow_executions_parent", indexes)
        finally:
            conn.close()

    def test_02_upgrade_from_30_keeps_rows_with_null_parent(self):
        _build_old_database(self.db_path, 30)
        row_id = str(uuid.uuid4())
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO workflow_executions (id, project_id, actor_id, "
                "domain, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'succeeded', ?, ?)",
                (row_id, "p-old", "u-old", "software_debugging",
                 "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z"))
            conn.commit()
        finally:
            conn.close()
        db = Database(self.db_path)
        self.addCleanup(db.close)
        self.assertEqual(db.schema_version(), 32)
        row = get_execution(db, row_id)
        self.assertEqual(row["id"], row_id)
        self.assertEqual(row["status"], "succeeded")
        self.assertIsNone(row["parent_execution_id"])


class LineageApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-15-api-")
        self.addCleanup(self.tmp.cleanup)
        self.previous_roots = os.environ.get("CHAOSMIND_ANALYSIS_ROOTS")
        os.environ["CHAOSMIND_ANALYSIS_ROOTS"] = self.tmp.name
        self.addCleanup(self._restore_roots)
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.owner_token, self.owner_id = self._new_user("line-owner", "lowner@example.com")
        status, _, project = self._json("POST", "/api/projects", {
            "name": "Lineage Project", "visibility": "private"},
            token=self.owner_token)
        self.assertEqual(status, 201, project)
        self.project_id = project["id"]
        self.outsider_token, self.outsider_id = self._new_user(
            "line-outsider", "loutsider@example.com")
        status, _, other = self._json("POST", "/api/projects", {
            "name": "Other Lineage", "visibility": "private"},
            token=self.outsider_token)
        self.assertEqual(status, 201, other)
        self.other_project_id = other["id"]

    def _restore_roots(self):
        if self.previous_roots is None:
            os.environ.pop("CHAOSMIND_ANALYSIS_ROOTS", None)
        else:
            os.environ["CHAOSMIND_ANALYSIS_ROOTS"] = self.previous_roots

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

    def _new_user(self, username, email):
        status, _, reg = self._json("POST", "/api/auth/register", {
            "username": username, "email": email, "password": "password123"})
        self.assertEqual(status, 201, reg)
        token = reg["token"]
        return token, self.svc.authenticate(token)["id"]

    def _json(self, method, path, body=None, token=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with self.opener.open(req) as resp:
                return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), json.loads(exc.read().decode("utf-8"))

    def _create(self, key, parent=None, token=None, project=None):
        body = {"domain": "software_debugging", "request": {},
                "idempotency_key": key}
        if parent is not None:
            body["parent_execution_id"] = parent
        return self._json(
            "POST", "/api/projects/%s/executions" % (project or self.project_id),
            body, token=token or self.owner_token)

    # ------------------------------------------------------------------ tests
    def test_03_create_with_parent_stores_and_returns_it(self):
        status, _, parent = self._create("lin-p1")
        self.assertEqual(status, 201, parent)
        self.assertIsNone(parent["parent_execution_id"])
        status, _, child = self._create("lin-c1", parent=parent["id"])
        self.assertEqual(status, 201, child)
        self.assertEqual(child["parent_execution_id"], parent["id"])
        row = get_execution(self.svc.db, child["id"])
        self.assertEqual(row["parent_execution_id"], parent["id"])
        status, _, got = self._json(
            "GET", "/api/executions/%s" % child["id"], None, token=self.owner_token)
        self.assertEqual(status, 200, got)
        self.assertEqual(got["parent_execution_id"], parent["id"])
        status, _, listed = self._json(
            "GET", "/api/projects/%s/executions?limit=50" % self.project_id,
            None, token=self.owner_token)
        self.assertEqual(status, 200, listed)
        by_id = {item["id"]: item for item in listed["results"]}
        self.assertEqual(by_id[child["id"]]["parent_execution_id"], parent["id"])

    def test_04_children_route_lists_the_child_and_gates_access(self):
        status, _, parent = self._create("lin-p2")
        self.assertEqual(status, 201, parent)
        status, _, child = self._create("lin-c2", parent=parent["id"])
        self.assertEqual(status, 201, child)
        status, _, body = self._json(
            "GET", "/api/executions/%s/children" % parent["id"], None,
            token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["count"], 1, body)
        entry = body["children"][0]
        self.assertEqual(entry["id"], child["id"])
        self.assertEqual(entry["operation"], "workflow.execution")
        self.assertEqual(entry["status"], "queued")
        self.assertEqual(entry["attempt_count"], 0)
        self.assertTrue(entry["created_at"])
        status, _, body = self._json(
            "GET", "/api/executions/%s/children" % parent["id"], None,
            token=self.outsider_token)
        self.assertEqual(status, 403, body)
        status, _, body = self._json(
            "GET", "/api/executions/%s/children" % parent["id"], None)
        self.assertIn(status, (401, 403), body)
        status, _, body = self._json(
            "GET", "/api/executions/%s/children" % str(uuid.uuid4()), None,
            token=self.owner_token)
        self.assertEqual(status, 404, body)

    def test_05_bad_parent_id_is_refused(self):
        status, _, body = self._create("lin-bad", parent=str(uuid.uuid4()))
        self.assertEqual(status, 404, body)
        self.assertIn("parent execution not found", body["error"]["message"])
        status, _, body = self._create("lin-bad2", parent="")
        self.assertEqual(status, 400, body)
        status, _, body = self._json(
            "POST", "/api/projects/%s/executions" % self.project_id,
            {"domain": "software_debugging", "request": {},
             "idempotency_key": "lin-bad3", "parent_execution_id": 7},
            token=self.owner_token)
        self.assertEqual(status, 400, body)
        # A refused create does not reserve the idempotency key.
        status, _, body = self._create("lin-bad")
        self.assertEqual(status, 201, body)

    def test_06_parent_in_another_project_is_refused(self):
        status, _, other = self._create(
            "lin-other", token=self.outsider_token, project=self.other_project_id)
        self.assertEqual(status, 201, other)
        status, _, body = self._create("lin-cross", parent=other["id"])
        self.assertEqual(status, 400, body)
        self.assertIn("different project", body["error"]["message"])

    def test_07_cycle_and_depth_are_refused(self):
        status, _, a = self._create("lin-a")
        self.assertEqual(status, 201, a)
        status, _, b = self._create("lin-b", parent=a["id"])
        self.assertEqual(status, 201, b)
        # A real cycle only exists if the data is corrupt: b -> a and a -> b.
        with self.svc.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE workflow_executions SET parent_execution_id = ? WHERE id = ?",
                (b["id"], a["id"]))
            conn.commit()
        status, _, body = self._create("lin-cycle", parent=a["id"])
        self.assertEqual(status, 400, body)
        self.assertIn("cycle", body["error"]["message"])
        with self.svc.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE workflow_executions SET parent_execution_id = NULL WHERE id = ?",
                (a["id"],))
            conn.commit()
        # A chain of 8 rows is allowed; a ninth level is refused.
        last = b["id"]
        for index in range(3, 9):
            status, _, body = self._create("lin-depth-%d" % index, parent=last)
            self.assertEqual(status, 201, body)
            last = body["id"]
        deep = get_execution(self.svc.db, last)
        self.assertEqual(deep["parent_execution_id"] is not None, True)
        status, _, body = self._create("lin-depth-9", parent=last)
        self.assertEqual(status, 400, body)
        self.assertIn("depth limit of 8", body["error"]["message"])

    def test_08_children_route_writes_no_audit_row(self):
        status, _, parent = self._create("lin-audit")
        self.assertEqual(status, 201, parent)
        before = self._audit_count()
        status, _, body = self._json(
            "GET", "/api/executions/%s/children" % parent["id"], None,
            token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertEqual(self._audit_count(), before)

    def _audit_count(self):
        with self.svc.db.transaction() as conn:
            return conn.execute(
                "SELECT COUNT(*) AS n FROM activity_events "
                "WHERE action LIKE 'execution.%'").fetchone()["n"]


if __name__ == "__main__":
    unittest.main()
