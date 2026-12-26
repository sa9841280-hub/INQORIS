"""Phase 19.5.24 execution report visibility and UI run form tests.

Proves that a ``code.review.report`` execution started with a static review
result exposes its rendered report text through ``GET /api/executions/{id}``
so the web UI can show the report, and that the UI form/script carries the
request JSON field, error message and report container needed for the browser
path.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_24_execution_report_ui -v
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from chaosmind.collab.server import create_server


class ReportVisibilityUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-24ui-")
        self.addCleanup(self.tmp.cleanup)
        self.previous_roots = os.environ.get("CHAOSMIND_ANALYSIS_ROOTS")
        os.environ["CHAOSMIND_ANALYSIS_ROOTS"] = self.tmp.name
        self.addCleanup(self._restore_roots)
        self.src_dir = os.path.join(self.tmp.name, "sample_pkg")
        os.makedirs(self.src_dir)
        with open(os.path.join(self.src_dir, "__init__.py"), "w",
                  encoding="utf-8") as handle:
            handle.write("")
        with open(os.path.join(self.src_dir, "lib.py"), "w",
                  encoding="utf-8") as handle:
            handle.write("def add(left, right):\n    return left + right\n")
        with open(os.path.join(self.src_dir, "app.py"), "w",
                  encoding="utf-8") as handle:
            handle.write("from lib import add\n\n"
                         "def main():\n    return add(1)\n")
        self.out_dir = os.path.join(self.tmp.name, "reports")
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        status, reg = self._json("POST", "/api/auth/register", {
            "username": "reportui", "email": "reportui@example.com",
            "password": "password123"})
        self.assertEqual(status, 201, reg)
        self.token = reg["token"]
        status, project = self._json("POST", "/api/projects", {
            "name": "Report UI Project", "visibility": "private"},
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

    def _json(self, method, path, body=None, token=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with self.opener.open(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def _get(self, path):
        req = urllib.request.Request(self.base + path, method="GET")
        if path.startswith("/static/") or path == "/":
            with self.opener.open(req) as resp:
                return resp.status, resp.read().decode("utf-8")
        req.add_header("Authorization", "Bearer " + self.token)
        with self.opener.open(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _start_and_run(self, operation, request):
        status, created = self._json(
            "POST", "/api/projects/%s/executions" % self.project_id, {
                "domain": "software_debugging",
                "request": request,
                "operation": operation,
                "idempotency_key": operation + "-" + str(len(request)),
            }, token=self.token)
        self.assertEqual(status, 201, created)
        eid = created["id"]
        status, ran = self._json(
            "POST", "/api/executions/%s/run" % eid, {}, token=self.token)
        self.assertEqual(status, 200, ran)
        return eid, ran

    def test_01_code_review_report_exposes_rendered_report_with_finding(self):
        review_eid, review_run = self._start_and_run(
            "code.review.static",
            {"root": self.src_dir,
             "files": ["__init__.py", "lib.py", "app.py"]})
        self.assertEqual(review_run["status"], "succeeded", review_run)
        status, review_detail = self._get(
            "/api/executions/%s" % review_eid)
        self.assertEqual(status, 200)
        review_result = review_detail["output"]
        self.assertEqual(review_result["summary"]["findings"], 1)
        self.assertEqual(review_result["findings"][0]["file"], "app.py")
        self.assertEqual(review_result["findings"][0]["line"], 4)

        report_eid, report_run = self._start_and_run(
            "code.review.report",
            {"review": review_result, "out_dir": self.out_dir,
             "title": "Browser Code Review"})
        self.assertEqual(report_run["status"], "succeeded", report_run)
        status, report_detail = self._get(
            "/api/executions/%s" % report_eid)
        self.assertEqual(status, 200, report_detail)
        self.assertEqual(report_detail["operation"], "code.review.report")
        self.assertEqual(report_detail["output"]["findings"], 1)
        report_text = report_detail["report_text"]
        self.assertIsInstance(report_text, str)
        self.assertIn("# Browser Code Review", report_text)
        self.assertIn("- File: app.py:4", report_text)
        self.assertIn("- Message:", report_text)
        expected_sha = hashlib.sha256(
            report_text.encode("utf-8")).hexdigest()
        self.assertEqual(report_detail["output"]["sha256"], expected_sha)

    def test_02_failed_execution_has_no_report_text(self):
        eid, ran = self._start_and_run("code.review.report", {})
        self.assertEqual(ran["status"], "failed", ran)
        status, detail = self._get("/api/executions/%s" % eid)
        self.assertEqual(status, 200, detail)
        self.assertIsNone(detail.get("report_text"))
        self.assertIsNone(detail.get("output"))

    def test_03_ui_exposes_request_field_autorun_and_report_container(self):
        status, html = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn('id="execution-create-request"', html)
        status, source = self._get("/static/app.js")
        self.assertEqual(status, 200)
        self.assertIn('$("execution-create-request")', source)
        self.assertIn("Request must be a valid JSON object.", source)
        self.assertIn('id: "execution-detail-report"', source)
        self.assertIn("row.report_text", source)
        self.assertIn(
            '"/api/executions/" + encodeURIComponent(created.id) + "/run"',
            source)
        self.assertNotIn(".innerHTML", source)
        self.assertNotIn("insertAdjacentHTML", source)


if __name__ == "__main__":
    unittest.main()
