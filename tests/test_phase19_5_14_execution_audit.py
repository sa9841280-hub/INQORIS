"""Phase 19.5.14: one audit row on every successful execution route.

Real SQLite and the real HTTP server. The rows come from the existing
``activity_events`` writer.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_14_execution_audit -v
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from chaosmind.collab.server import create_server
from chaosmind.collab.workflow_execution import start_execution


class ExecutionAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-14audit-")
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
        self.owner_token, self.owner_id = self._new_user("audit-owner", "aowner@example.com")
        status, _, project = self._json("POST", "/api/projects", {
            "name": "Audit Project", "visibility": "private"}, token=self.owner_token)
        self.assertEqual(status, 201, project)
        self.project_id = project["id"]
        self.outsider_token, self.outsider_id = self._new_user(
            "audit-outsider", "aoutsider@example.com")

    # ------------------------------------------------------------------ setup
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

    def _create(self, key, request=None, body=None):
        payload = body if body is not None else {
            "domain": "software_debugging", "request": request or {},
            "idempotency_key": key}
        status, _, data = self._json(
            "POST", "/api/projects/%s/executions" % self.project_id,
            payload, token=self.owner_token)
        self.assertEqual(status, 201, data)
        return data["id"]

    def _failed(self, key):
        eid = self._create(key, request={"parts": [{"title": "no id"}]})
        status, _, body = self._json(
            "POST", "/api/executions/%s/run" % eid, {}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["status"], "failed")
        return eid

    def _rows(self, action=None):
        with self.svc.db.transaction() as conn:
            if action is None:
                rows = conn.execute(
                    "SELECT * FROM activity_events WHERE action LIKE 'execution.%' "
                    "ORDER BY created_at, id").fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM activity_events WHERE action = ? "
                    "ORDER BY created_at, id", (action,)).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------ tests
    def test_01_create_writes_one_row(self):
        eid = self._create("audit-c1")
        rows = self._rows("execution.created")
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        self.assertEqual(row["actor_id"], self.owner_id)
        self.assertEqual(row["project_id"], self.project_id)
        self.assertEqual(row["target_type"], "execution")
        self.assertEqual(row["target_id"], eid)
        self.assertIn("created", row["summary"])
        meta = json.loads(row["metadata_json"])
        self.assertEqual(meta["outcome"], "created")
        self.assertEqual(meta["operation"], "workflow.execution")
        self.assertTrue(row["created_at"])

    def test_02_run_writes_one_row(self):
        eid = self._create("audit-r1")
        status, _, body = self._json(
            "POST", "/api/executions/%s/run" % eid, {}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        rows = self._rows("execution.run")
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["actor_id"], self.owner_id)
        self.assertEqual(rows[0]["project_id"], self.project_id)
        self.assertEqual(rows[0]["target_id"], eid)
        self.assertEqual(json.loads(rows[0]["metadata_json"])["outcome"], "succeeded")

    def test_03_retry_writes_one_row(self):
        eid = self._failed("audit-f1")
        before = len(self._rows("execution.retried"))
        status, _, body = self._json(
            "POST", "/api/executions/%s/retry" % eid, {}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        rows = self._rows("execution.retried")
        self.assertEqual(len(rows), before + 1, rows)
        newest = rows[-1]
        self.assertEqual(newest["actor_id"], self.owner_id)
        self.assertEqual(newest["project_id"], self.project_id)
        self.assertEqual(newest["target_id"], eid)
        self.assertEqual(json.loads(newest["metadata_json"])["attempt_count"], 1)

    def test_04_project_recover_and_reconcile_write_one_row_each(self):
        p = self.project_id
        start_execution(self.svc.db, scope_id=p, execution_type="wf",
                        idempotency_key="audit-stuck", request_data={"a": "b"})
        status, _, body = self._json(
            "POST", "/api/projects/%s/executions/recover" % p,
            {"older_than_seconds": 0}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        recovered = self._rows("execution.recovered")
        self.assertEqual(len(recovered), 1, recovered)
        self.assertEqual(recovered[0]["actor_id"], self.owner_id)
        self.assertEqual(recovered[0]["project_id"], p)
        self.assertEqual(recovered[0]["target_id"], p)
        self.assertEqual(json.loads(recovered[0]["metadata_json"])["count"], body["count"])
        status, _, body = self._json(
            "POST", "/api/projects/%s/executions/reconcile" % p,
            {"older_than_seconds": 0}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        reconciled = self._rows("execution.reconciled")
        self.assertEqual(len(reconciled), 1, reconciled)
        self.assertEqual(reconciled[0]["actor_id"], self.owner_id)
        self.assertEqual(reconciled[0]["target_id"], p)

    def test_05_key_routes_write_one_row_each(self):
        p = self.project_id
        start_execution(self.svc.db, scope_id=p, execution_type="wf",
                        idempotency_key="audit-k1", request_data={"a": "b"})
        start_execution(self.svc.db, scope_id=p, execution_type="wf",
                        idempotency_key="audit-k2", request_data={"a": "b"})
        status, _, body = self._json(
            "POST", "/api/workflow-executions/reconcile",
            {"scope_id": p, "execution_type": "wf", "key": "audit-k1",
             "outcome": "success"}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        rows = self._rows("execution.reconciled")
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["actor_id"], self.owner_id)
        self.assertEqual(rows[0]["project_id"], p)
        self.assertEqual(rows[0]["target_type"], "execution_key")
        self.assertEqual(rows[0]["target_id"], "%s:wf:audit-k1" % p)
        status, _, body = self._json(
            "POST", "/api/workflow-executions/retry",
            {"scope_id": p, "execution_type": "wf", "key": "audit-k2",
             "max_attempts": 3}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        rows = self._rows("execution.retried")
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["target_id"], "%s:wf:audit-k2" % p)
        status, _, body = self._json(
            "POST", "/api/workflow-executions/recover",
            {"timeout_seconds": 0}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        rows = self._rows("execution.recovered")
        self.assertEqual(len(rows), 1, rows)
        meta = json.loads(rows[0]["metadata_json"])
        self.assertEqual(meta["count"], body["count"])
        self.assertIn(p, meta["scope_ids"])

    def test_06_forged_body_actor_is_ignored(self):
        eid = self._create("audit-forge")
        status, _, body = self._json(
            "POST", "/api/executions/%s/run" % eid,
            {"actor_id": self.outsider_id, "reconciled_by": "imposter"},
            token=self.owner_token)
        self.assertEqual(status, 200, body)
        start_execution(self.svc.db, scope_id=self.project_id, execution_type="wf",
                        idempotency_key="audit-forge-k", request_data={"a": "b"})
        status, _, body = self._json(
            "POST", "/api/workflow-executions/reconcile",
            {"scope_id": self.project_id, "execution_type": "wf",
             "key": "audit-forge-k", "outcome": "success",
             "reconciled_by": "imposter", "actor_id": self.outsider_id},
            token=self.owner_token)
        self.assertEqual(status, 200, body)
        rows = self._rows()
        self.assertGreaterEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["actor_id"], self.owner_id, row)
        with self.svc.db.transaction() as conn:
            key_row = conn.execute(
                "SELECT response_json FROM workflow_execution_keys "
                "WHERE scope_id = ? AND key = 'audit-forge-k'",
                (self.project_id,)).fetchone()
        self.assertEqual(json.loads(key_row["response_json"])["reconciled_by"],
                         self.owner_id)

    def test_07_refused_requests_write_no_row(self):
        eid = self._create("audit-deny")
        self._failed("audit-deny-f")
        before = self._rows()
        outside = [
            ("POST", "/api/projects/%s/executions" % self.project_id,
             {"domain": "software_debugging", "request": {},
              "idempotency_key": "audit-deny-x"}),
            ("POST", "/api/executions/%s/run" % eid, {}),
            ("POST", "/api/projects/%s/executions/recover" % self.project_id,
             {"older_than_seconds": 0}),
            ("POST", "/api/projects/%s/executions/reconcile" % self.project_id,
             {"older_than_seconds": 0}),
            ("POST", "/api/workflow-executions/reconcile",
             {"scope_id": self.project_id, "execution_type": "wf",
              "key": "missing", "outcome": "success"}),
        ]
        for method, path, data in outside:
            status, _, body = self._json(method, path, data,
                                         token=self.outsider_token)
            self.assertIn(status, (403, 404), (path, body))
        self.assertEqual(self._rows(), before, "a refused request wrote an audit row")

    def test_08_row_text_has_no_token_and_no_path(self):
        eid = self._create("audit-text")
        self._json("POST", "/api/executions/%s/run" % eid, {}, token=self.owner_token)
        rows = self._rows()
        self.assertTrue(rows)
        for row in rows:
            text = json.dumps({k: row[k] for k in (
                "action", "target_type", "target_id", "summary", "metadata_json")})
            self.assertNotIn(self.owner_token, text)
            self.assertNotIn("password", text.lower())
            self.assertNotIn("C:\\", text)
            self.assertNotIn("/src/", text)
            self.assertNotIn("Traceback", text)


if __name__ == "__main__":
    unittest.main()
