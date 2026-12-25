"""Phase 19.5.13: project membership on every execution and workflow route.

Real SQLite, real HTTP server, no mocks.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_13_execution_auth -v
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid

from chaosmind.collab.server import create_server
from chaosmind.collab.workflow_execution import start_execution


class ExecutionAuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-13auth-")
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
        self.owner_token, self.owner_id = self._new_user("auth-owner", "owner@example.com")
        status, _, project = self._json("POST", "/api/projects", {
            "name": "Auth Project", "visibility": "private"}, token=self.owner_token)
        self.assertEqual(status, 201, project)
        self.project_id = project["id"]
        self.outsider_token, self.outsider_id = self._new_user(
            "auth-outsider", "outsider@example.com")
        status, _, other = self._json("POST", "/api/projects", {
            "name": "Other Project", "visibility": "private"},
            token=self.outsider_token)
        self.assertEqual(status, 201, other)
        self.other_project_id = other["id"]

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

    def _create(self, key, request=None):
        status, _, body = self._json(
            "POST", "/api/projects/%s/executions" % self.project_id,
            {"domain": "software_debugging", "request": request or {},
             "idempotency_key": key}, token=self.owner_token)
        self.assertEqual(status, 201, body)
        return body["id"]

    def _queued(self, key="q"):
        return self._create(key)

    def _failed(self, key="f"):
        eid = self._create(key, request={"parts": [{"title": "no id"}]})
        status, _, body = self._json(
            "POST", "/api/executions/%s/run" % eid, {}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        return eid

    def _stuck_key(self, key, scope=None):
        start_execution(self.svc.db, scope_id=scope or self.project_id,
                        execution_type="wf", idempotency_key=key,
                        request_data={"a": "b"})

    def _snapshot(self):
        with self.svc.db.transaction() as conn:
            executions = [tuple(r) for r in conn.execute(
                "SELECT id, status, attempt_count FROM workflow_executions ORDER BY id")]
            keys = [tuple(r) for r in conn.execute(
                "SELECT scope_id, execution_type, key, status, response_json "
                "FROM workflow_execution_keys ORDER BY scope_id, execution_type, key")]
        return executions, keys

    def _add_viewer(self, user_id):
        with self.svc.db.transaction() as conn:
            conn.execute(
                "INSERT INTO project_members (project_id, user_id, role, added_by, joined_at) "
                "VALUES (?, ?, 'viewer', ?, ?)",
                (self.project_id, user_id, self.owner_id, "2026-01-01T00:00:00Z"))

    def _routes(self):
        """Every route that reads or changes an execution or a workflow key."""
        eid = self._queued("auth-q")
        fid = self._failed("auth-f")
        self._stuck_key("auth-k-reconcile")
        self._stuck_key("auth-k-retry")
        self._stuck_key("auth-k-recover")
        p = self.project_id
        return [
            ("create", "POST", "/api/projects/%s/executions" % p,
             {"domain": "software_debugging", "request": {},
              "idempotency_key": "auth-denied-create"}),
            ("list", "GET", "/api/projects/%s/executions" % p, None),
            ("get", "GET", "/api/executions/%s" % eid, None),
            ("steps", "GET", "/api/executions/%s/steps" % eid, None),
            ("run", "POST", "/api/executions/%s/run" % eid, {}),
            ("lifecycle retry", "POST", "/api/executions/%s/retry" % fid, {}),
            ("project recover", "POST", "/api/projects/%s/executions/recover" % p,
             {"older_than_seconds": 0}),
            ("project reconcile", "POST", "/api/projects/%s/executions/reconcile" % p,
             {"older_than_seconds": 0}),
            ("key reconcile", "POST", "/api/workflow-executions/reconcile",
             {"scope_id": p, "execution_type": "wf", "key": "auth-k-reconcile",
              "outcome": "success"}),
            ("key retry", "POST", "/api/workflow-executions/retry",
             {"scope_id": p, "execution_type": "wf", "key": "auth-k-retry",
              "max_attempts": 3}),
            ("key recover", "POST", "/api/workflow-executions/recover",
             {"timeout_seconds": 0}),
        ]

    # ------------------------------------------------------------------ tests
    def test_01_no_session_is_refused_and_changes_nothing(self):
        routes = self._routes()
        before = self._snapshot()
        for name, method, path, data in routes:
            status, _, body = self._json(method, path, data, token=None)
            self.assertIn(status, (401, 403), (name, body))
        self.assertEqual(self._snapshot(), before, "a refused request changed a row")

    def test_02_member_of_another_project_is_refused_and_changes_nothing(self):
        routes = self._routes()
        before = self._snapshot()
        for name, method, path, data in routes:
            status, _, body = self._json(method, path, data, token=self.outsider_token)
            if name == "key recover":
                # This route has no project in the path. It recovers nothing
                # that belongs to a project the caller cannot contribute to.
                self.assertEqual(status, 200, body)
                self.assertEqual(body["count"], 0, body)
                continue
            self.assertEqual(status, 403, (name, body))
        self.assertEqual(self._snapshot(), before, "a refused request changed a row")

    def test_03_owner_gets_the_expected_success_code(self):
        p = self.project_id
        eid = self._queued("own-q")
        fid = self._failed("own-f")
        status, _, body = self._json(
            "GET", "/api/projects/%s/executions" % p, None, token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertGreaterEqual(body["count"], 1)
        status, _, body = self._json(
            "GET", "/api/executions/%s" % eid, None, token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["id"], eid)
        status, _, body = self._json(
            "GET", "/api/executions/%s/steps" % eid, None, token=self.owner_token)
        self.assertEqual(status, 200, body)
        status, _, body = self._json(
            "POST", "/api/executions/%s/run" % eid, {}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["status"], "succeeded")
        status, _, body = self._json(
            "POST", "/api/executions/%s/retry" % fid, {}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        status, _, body = self._json(
            "POST", "/api/projects/%s/executions/recover" % p,
            {"older_than_seconds": 0}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertIn("count", body)
        status, _, body = self._json(
            "POST", "/api/projects/%s/executions/reconcile" % p,
            {"older_than_seconds": 0}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        self._stuck_key("own-k1")
        self._stuck_key("own-k2")
        status, _, body = self._json(
            "POST", "/api/workflow-executions/reconcile",
            {"scope_id": p, "execution_type": "wf", "key": "own-k1",
             "outcome": "success"}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["status"], "reconciled")
        status, _, body = self._json(
            "POST", "/api/workflow-executions/retry",
            {"scope_id": p, "execution_type": "wf", "key": "own-k2",
             "max_attempts": 3}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["attempt"], 1)
        status, _, body = self._json(
            "POST", "/api/workflow-executions/recover",
            {"timeout_seconds": 0}, token=self.owner_token)
        self.assertEqual(status, 200, body)
        self.assertGreaterEqual(body["count"], 1)

    def test_04_recovered_scope_of_another_project_is_not_touched(self):
        other_owner = self.outsider_token
        start_execution(self.svc.db, scope_id=self.other_project_id,
                        execution_type="wf", idempotency_key="other-k",
                        request_data={"a": "b"})
        before = self._snapshot()
        status, _, body = self._json(
            "POST", "/api/workflow-executions/recover",
            {"timeout_seconds": 0}, token=other_owner)
        self.assertEqual(status, 200, body)
        # The outsider recovers their own project's key and none of the owner's.
        after = self._snapshot()
        mine_before = [row for row in before[1] if row[0] != self.other_project_id]
        mine_after = [row for row in after[1] if row[0] != self.other_project_id]
        self.assertEqual(mine_after, mine_before,
                         "recovery updated a key of a project the caller does not own")
        with self.svc.db.transaction() as conn:
            rows = {tuple(r) for r in conn.execute(
                "SELECT scope_id, key, status FROM workflow_execution_keys")}
        self.assertIn((self.other_project_id, "other-k", "abandoned"), rows)

    def test_05_actor_comes_from_the_session_not_the_body(self):
        p = self.project_id
        self._stuck_key("actor-k")
        status, _, body = self._json(
            "POST", "/api/workflow-executions/reconcile",
            {"scope_id": p, "execution_type": "wf", "key": "actor-k",
             "outcome": "success", "reconciled_by": "imposter"},
            token=self.owner_token)
        self.assertEqual(status, 200, body)
        with self.svc.db.transaction() as conn:
            row = conn.execute(
                "SELECT response_json FROM workflow_execution_keys "
                "WHERE scope_id = ? AND key = 'actor-k'", (p,)).fetchone()
        meta = json.loads(row["response_json"])
        self.assertEqual(meta["reconciled_by"], self.owner_id)

    def test_06_viewer_can_read_but_cannot_change(self):
        viewer_token, viewer_id = self._new_user("auth-viewer", "viewer@example.com")
        self._add_viewer(viewer_id)
        eid = self._queued("viewer-q")
        fid = self._failed("viewer-f")
        p = self.project_id
        status, _, body = self._json(
            "GET", "/api/executions/%s" % eid, None, token=viewer_token)
        self.assertEqual(status, 200, body)
        status, _, body = self._json(
            "GET", "/api/projects/%s/executions" % p, None, token=viewer_token)
        self.assertEqual(status, 200, body)
        status, _, body = self._json(
            "GET", "/api/executions/%s/steps" % eid, None, token=viewer_token)
        self.assertEqual(status, 200, body)
        before = self._snapshot()
        writes = [
            ("POST", "/api/projects/%s/executions" % p,
             {"domain": "software_debugging", "request": {},
              "idempotency_key": "viewer-denied"}),
            ("POST", "/api/executions/%s/run" % eid, {}),
            ("POST", "/api/executions/%s/retry" % fid, {}),
            ("POST", "/api/projects/%s/executions/recover" % p,
             {"older_than_seconds": 0}),
        ]
        for method, path, data in writes:
            status, _, body = self._json(method, path, data, token=viewer_token)
            self.assertEqual(status, 403, (path, body))
        self.assertEqual(self._snapshot(), before)

    def test_07_error_bodies_have_no_path_sql_or_traceback(self):
        p = self.project_id
        status, _, body = self._json(
            "POST", "/api/projects/%s/executions" % p,
            {"domain": "software_debugging", "bogus": 1}, token=self.owner_token)
        self.assertEqual(status, 400, body)
        self._assert_clean(body)
        missing = str(uuid.uuid4())
        status, _, body = self._json(
            "GET", "/api/executions/%s" % missing, None, token=self.owner_token)
        self.assertEqual(status, 404, body)
        self._assert_clean(body)
        status, _, body = self._json(
            "POST", "/api/executions/%s/run" % missing, {}, token=self.owner_token)
        self.assertEqual(status, 404, body)
        self._assert_clean(body)

    def _assert_clean(self, body):
        text = json.dumps(body)
        self.assertIsInstance(body.get("error"), dict)
        for bad in ("Traceback", "SELECT ", "sqlite3.", ".py", "C:\\", "/src/",
                    "appdata", "Temp\\\\"):
            self.assertNotIn(bad, text, text)


if __name__ == "__main__":
    unittest.main()
