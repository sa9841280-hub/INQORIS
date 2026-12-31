"""Phase 19.5.4 workspace executions UI tests.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_4_workspace_executions_ui -v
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


class ExecutionsUiTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-4ui-")
        self.addCleanup(self.tmp.cleanup)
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
            "username": "uiadmin", "email": "uiadmin@example.com",
            "password": "password123"})
        self.assertEqual(status, 201, reg)
        self.token = reg["token"]
        status, _, project = self._json("POST", "/api/projects", {
            "name": "UI Project", "visibility": "private"}, token=self.token)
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

    def _create_execution(self, key, request=None, max_attempts=3):
        status, _, body = self._json(
            "POST", "/api/projects/%s/executions" % self.project_id,
            {"domain": "software_debugging",
             "request": {} if request is None else request,
             "idempotency_key": key, "max_attempts": max_attempts},
            token=self.token)
        self.assertEqual(status, 201, body)
        return body["id"]


class ExecutionsUiTests(ExecutionsUiTestBase):
    def test_01_page_serves_executions_section_and_status_select(self):
        status, headers, body = self._get("/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn('data-view="executions"', html)
        self.assertIn('<section id="view-executions" class="view hidden">', html)
        self.assertIn("<h2>Executions</h2>", html)
        self.assertIn('id="executions-project"', html)
        self.assertIn('id="executions-status"', html)
        self.assertIn('id="executions-refresh-btn"', html)
        # Cycle 8 (Round 179): visible status option labels and table headers use Title Case
        # while keeping lowercase API option values intact.
        for value, label in (
            ("queued", "Queued"), ("running", "Running"), ("succeeded", "Succeeded"),
            ("failed", "Failed"), ("unknown", "Unknown"), ("cancelled", "Cancelled"),
        ):
            self.assertIn('<option value="%s">%s</option>' % (value, label), html)
        self.assertIn('<option value="">All</option>', html)
        for column in ("ID", "Status", "Attempt", "Created", "Failure code", "Action"):
            self.assertIn("<th>%s</th>" % column, html)
        self.assertIn('id="executions-table"', html)
        self.assertIn('id="executions-body"', html)

    def test_02_app_js_wires_refresh_and_failed_only_retry(self):
        status, _, body = self._get("/static/app.js")
        self.assertEqual(status, 200)
        js = body.decode("utf-8")
        self.assertIn('executions-refresh-btn', js)
        self.assertIn('/api/projects/', js)
        self.assertIn('/executions?', js)
        self.assertIn('params.set("limit", "50")', js)
        self.assertIn('/api/executions/', js)
        self.assertIn('/retry', js)
        self.assertIn('row.status === "failed"', js)
        self.assertIn('text: "Retry"', js)
        self.assertIn("No executions found for this project.", js)
        self.assertIn('api("/api/projects/"', js)

    def test_03_static_files_have_no_syntax_error_marker(self):
        pages = {}
        for path in ("/", "/static/app.js", "/static/styles.css"):
            status, _, body = self._get(path)
            self.assertEqual(status, 200, path)
            pages[path] = body.decode("utf-8")
        markers = ("<<<<<<<", "=======", ">>>>>>>", "SyntaxError",
                   "Unexpected token", "\ufffd")
        for path, text in pages.items():
            for marker in markers:
                self.assertNotIn(marker, text, (path, marker))
        html = pages["/"]
        js = pages["/static/app.js"]
        css = pages["/static/styles.css"]
        self.assertIn("</html>", html)
        self.assertIn("(function () {", js)
        self.assertTrue(js.rstrip().endswith("})();"))
        self.assertEqual(css.count("{"), css.count("}"))

    def test_04_executions_route_returns_rows_table_expects(self):
        first = self._create_execution("ui-list-1")
        second = self._create_execution("ui-list-2")
        status, _, data = self._get_json(
            "/api/projects/%s/executions?limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["count"], 2)
        results = data["results"]
        self.assertEqual(len(results), 2)
        for row in results:
            for key in ("id", "status", "attempt_count", "created_at"):
                self.assertIn(key, row)
            self.assertEqual(row["status"], "queued")
            self.assertEqual(row["attempt_count"], 0)
            self.assertTrue(row["created_at"])
        self.assertEqual({row["id"] for row in results}, {first, second})
        status, _, queued = self._get_json(
            "/api/projects/%s/executions?status=queued&limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, queued)
        self.assertEqual(queued["count"], 2)
        status, _, succeeded = self._get_json(
            "/api/projects/%s/executions?status=succeeded&limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, succeeded)
        self.assertEqual(succeeded["count"], 0)

    def test_05_failed_row_retry_route_returns_json_for_page_action(self):
        eid = self._create_execution("ui-retry", request={"bogus": 1}, max_attempts=1)
        status, _, ran = self._json(
            "POST", "/api/executions/%s/run" % eid, {}, token=self.token)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "failed")
        status, _, failed_list = self._get_json(
            "/api/projects/%s/executions?status=failed&limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, failed_list)
        self.assertEqual(failed_list["count"], 1)
        self.assertEqual(failed_list["results"][0]["status"], "failed")
        status, _, retried = self._json(
            "POST", "/api/executions/%s/retry" % eid, {}, token=self.token)
        self.assertEqual(status, 200, retried)
        self.assertEqual(retried["id"], eid)
        self.assertEqual(retried["attempt_count"], 1)
        self.assertIn("status", retried)
        status, _, refused = self._json(
            "POST", "/api/executions/%s/retry" % eid, {}, token=self.token)
        self.assertEqual(status, 409, refused)
        self.assertIn("Retry limit exceeded", refused["error"]["message"])


if __name__ == "__main__":
    unittest.main()
