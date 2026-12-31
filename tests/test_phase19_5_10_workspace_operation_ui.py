"""Phase 19.5.10 workspace operation UI tests.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_10_workspace_operation_ui -v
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


class OperationUiTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-10ui-")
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
        status, _, reg = self._json("POST", "/api/auth/register", {
            "username": "opui", "email": "opui@example.com",
            "password": "password123"})
        self.assertEqual(status, 201, reg)
        self.token = reg["token"]
        status, _, project = self._json("POST", "/api/projects", {
            "name": "Operation UI Project", "visibility": "private"},
            token=self.token)
        self.assertEqual(status, 201, project)
        self.project_id = project["id"]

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

    def _get(self, path, token=None):
        req = urllib.request.Request(self.base + path, method="GET")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with self.opener.open(req) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def _get_json(self, path, token=None):
        status, headers, body = self._get(path, token=token)
        return status, headers, json.loads(body.decode("utf-8"))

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

    def _create_execution(self, key, request=None, operation=None, max_attempts=3):
        body = {"domain": "software_debugging",
                "request": {} if request is None else request,
                "idempotency_key": key, "max_attempts": max_attempts}
        if operation is not None:
            body["operation"] = operation
        status, _, data = self._json(
            "POST", "/api/projects/%s/executions" % self.project_id,
            body, token=self.token)
        self.assertEqual(status, 201, data)
        return data["id"]

    def _run(self, execution_id):
        return self._json("POST", "/api/executions/%s/run" % execution_id, {},
                          token=self.token)

    def _source_tree(self):
        root = os.path.join(self.tmp.name, "src")
        os.makedirs(root, exist_ok=True)
        with open(os.path.join(root, "sample.py"), "w", encoding="utf-8") as handle:
            handle.write("def check(value):\n"
                         "    if value is None:\n"
                         "        raise ValueError('missing')\n"
                         "    return value\n")
        out_dir = os.path.join(self.tmp.name, "out")
        os.makedirs(out_dir, exist_ok=True)
        return root, out_dir

    def _review_execution(self, key):
        root, out_dir = self._source_tree()
        execution_id = self._create_execution(
            key, request={"root": root, "out_dir": out_dir},
            operation="workflow.code.review")
        status, _, ran = self._run(execution_id)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "succeeded", ran)
        return execution_id


class OperationColumnTests(OperationUiTestBase):
    def test_01_table_has_operation_column_and_detail_panel_host(self):
        status, _, body = self._get("/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        # Cycle 8 (Round 179): table headers use Title Case ("Operation", "ID", "Status").
        self.assertIn("<th>Operation</th>", html)
        self.assertIn("<th>ID</th>", html)
        self.assertIn("<th>Status</th>", html)
        self.assertIn('id="execution-detail"', html)
        self.assertIn("<h2>Executions</h2>", html)

    def test_02_list_route_returns_operation_for_each_row(self):
        first = self._create_execution("op-list-1")
        second = self._create_execution(
            "op-list-2", request={"root": self.tmp.name, "files": []},
            operation="code.review.static")
        status, _, data = self._get_json(
            "/api/projects/%s/executions?limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["count"], 2)
        by_id = {row["id"]: row for row in data["results"]}
        self.assertEqual(by_id[first]["operation"], "workflow.execution")
        self.assertEqual(by_id[second]["operation"], "code.review.static")


class DetailPanelTests(OperationUiTestBase):
    def test_03_detail_route_and_steps_route_feed_the_panel(self):
        execution_id = self._review_execution("detail-steps")
        status, _, detail = self._get_json(
            "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, detail)
        for key in ("id", "operation", "status", "attempt_count",
                    "max_attempts", "failure_code", "error"):
            self.assertIn(key, detail)
        self.assertEqual(detail["operation"], "workflow.code.review")
        self.assertEqual(detail["max_attempts"], 3)
        status, _, steps = self._get_json(
            "/api/executions/%s/steps" % execution_id, token=self.token)
        self.assertEqual(status, 200, steps)
        self.assertEqual(steps["execution_id"], execution_id)
        self.assertGreaterEqual(steps["count"], 2)
        self.assertEqual([row["step_name"] for row in steps["steps"]],
                         ["review", "report"])
        for row in steps["steps"]:
            for key in ("step_name", "status", "attempt", "started_at",
                        "finished_at", "error"):
                self.assertIn(key, row)
            self.assertEqual(row["status"], "succeeded")
        status, _, js = self._get("/static/app.js")
        self.assertEqual(status, 200)
        source = js.decode("utf-8")
        self.assertIn('"/steps"', source)
        self.assertIn("step_name", source)
        self.assertIn("started_at", source)
        self.assertIn("finished_at", source)
        self.assertIn("no steps", source)
        self.assertIn('id: "execution-detail-steps"', source)

    def test_04_workflow_execution_reports_no_steps_line(self):
        execution_id = self._create_execution("detail-no-steps", request={"seed": 5})
        status, _, ran = self._run(execution_id)
        self.assertEqual(status, 200, ran)
        status, _, steps = self._get_json(
            "/api/executions/%s/steps" % execution_id, token=self.token)
        self.assertEqual(status, 200, steps)
        self.assertEqual(steps["count"], 0)
        self.assertEqual(steps["steps"], [])
        status, _, js = self._get("/static/app.js")
        source = js.decode("utf-8")
        self.assertIn("execution-detail-steps-empty", source)
        self.assertIn('text: "no steps"', source)


class RetryAndEscapeTests(OperationUiTestBase):
    def test_05_retry_stays_on_failed_rows_only(self):
        failed_id = self._create_execution(
            "retry-failed", request={"bogus": 1}, max_attempts=1)
        status, _, ran = self._run(failed_id)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "failed")
        queued_id = self._create_execution("retry-queued")
        status, _, refused = self._json(
            "POST", "/api/executions/%s/retry" % queued_id, {}, token=self.token)
        self.assertEqual(status, 409, refused)
        status, _, js = self._get("/static/app.js")
        source = js.decode("utf-8")
        self.assertIn('row.status === "failed"', source)
        self.assertIn('text: "Retry"', source)
        self.assertIn("retryExecution(row.id);", source)
        self.assertIn("loadExecutions(); refreshExecutionDetail();", source)

    def test_06_error_text_with_html_is_rendered_as_text(self):
        html_key = "<img src=x onerror=alert(1)>"
        execution_id = self._create_execution(
            "escape-error", request={html_key: 1}, max_attempts=1)
        status, _, ran = self._run(execution_id)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "failed")
        status, _, detail = self._get_json(
            "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, detail)
        self.assertIn(html_key, detail["error"])
        self.assertTrue(detail["failure_code"])
        source = self._get("/static/app.js")[2].decode("utf-8")
        self.assertNotIn(".innerHTML", source)
        self.assertNotIn("insertAdjacentHTML", source)
        self.assertNotIn("outerHTML", source)
        self.assertIn('el("span", {id: "execution-detail-error"', source)
        self.assertIn("text: row.error ? oneLine(row.error) : ", source)

    def test_07_no_parent_or_child_link_is_invented(self):
        execution_id = self._review_execution("link-limit")
        status, _, detail = self._get_json(
            "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, detail)
        self.assertIn("parent_execution_id", detail)
        self.assertIsNone(detail["parent_execution_id"])
        self.assertNotIn("child_execution_ids", detail)
        source = self._get("/static/app.js")[2].decode("utf-8")
        # The old gap sentence is gone; the panel shows the parent line and
        # the children table from the real route.
        self.assertNotIn("No parent or child execution link is stored", source)
        self.assertIn('id: "execution-detail-parent"', source)
        self.assertIn('id: "execution-detail-children"', source)
        self.assertIn('"/children"', source)
        self.assertIn("row.parent_execution_id", source)


if __name__ == "__main__":
    unittest.main()
