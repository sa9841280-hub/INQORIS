"""Phase 19.5.5 execution API status codes and list fields tests.

Uses the real SQLite database and the real HTTP server layer. No mocks.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_5_execution_api_codes -v
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from chaosmind.collab.server import create_server


class ExecutionApiCodesTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-5-")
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
            "username": "apicodes", "email": "apicodes@example.com",
            "password": "password123"})
        self.assertEqual(status, 201, reg)
        self.token = reg["token"]
        status, _, project = self._json("POST", "/api/projects", {
            "name": "API Codes Project", "visibility": "private"}, token=self.token)
        self.assertEqual(status, 201, project)
        self.project_id = project["id"]
        self.project_slug = project["slug"]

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
                return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), json.loads(exc.read().decode("utf-8"))

    def _create(self, project_reference, key, request=None, max_attempts=3):
        return self._json(
            "POST", "/api/projects/%s/executions" % project_reference,
            {"domain": "software_debugging",
             "request": {} if request is None else request,
             "idempotency_key": key, "max_attempts": max_attempts},
            token=self.token)


class ExecutionApiCodesTests(ExecutionApiCodesTestBase):
    def test_01_create_with_project_id_201_and_replay_200(self):
        body = {"domain": "software_debugging", "request": {},
                "idempotency_key": "id-1", "max_attempts": 3}
        path = "/api/projects/%s/executions" % self.project_id
        status, _, created = self._json("POST", path, body, token=self.token)
        self.assertEqual(status, 201, created)
        self.assertEqual(created["status"], "queued")
        status, _, replay = self._json("POST", path, body, token=self.token)
        self.assertEqual(status, 200, replay)
        self.assertEqual(replay["id"], created["id"])

    def test_02_create_with_slug_stores_real_project_id(self):
        status, _, created = self._create(self.project_slug, "slug-1")
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        self.assertEqual(created["status"], "queued")
        status, _, listed = self._json(
            "GET", "/api/projects/%s/executions?limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, listed)
        ids = [row["id"] for row in listed["results"]]
        self.assertIn(execution_id, ids)
        with self.svc.db.transaction() as conn:
            row = conn.execute(
                "SELECT project_id FROM workflow_executions WHERE id = ?",
                (execution_id,)).fetchone()
        self.assertEqual(row["project_id"], self.project_id)
        status, _, got = self._json(
            "GET", "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, got)
        self.assertEqual(got["project_id"], self.project_id)
        status, _, by_slug = self._json(
            "GET", "/api/projects/%s/executions?limit=50" % self.project_slug,
            token=self.token)
        self.assertEqual(status, 200, by_slug)
        self.assertIn(execution_id, [row["id"] for row in by_slug["results"]])

    def test_03_create_unknown_reference_returns_404_not_500(self):
        for reference in ("no-such-project", "0" * 32):
            status, _, body = self._create(reference, "unknown-%s" % reference[:8])
            self.assertEqual(status, 404, (reference, status, body))
            self.assertIn("error", body)
            self.assertIsInstance(body["error"].get("message"), str)
            self.assertNotIn("\n", body["error"]["message"])
            self.assertNotIn("FOREIGN KEY", body["error"]["message"].upper())

    def test_04_create_malformed_reference_returns_400(self):
        for reference in ("bad_project", "Bad Project!", "a" * 61):
            encoded = urllib.parse.quote(reference, safe="")
            status, _, body = self._create(encoded, "bad-%s" % len(reference))
            self.assertEqual(status, 400, (reference, status, body))
            self.assertIn("error", body)
            self.assertIsInstance(body["error"].get("message"), str)
            self.assertNotIn("\n", body["error"]["message"])

    def test_05_list_failed_row_has_failure_code_max_attempts_and_error(self):
        status, _, created = self._create(
            self.project_id, "fail-1",
            request={"parts": [{"title": "no id"}]}, max_attempts=4)
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        status, _, ran = self._json(
            "POST", "/api/executions/%s/run" % execution_id, {},
            token=self.token)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "failed")
        status, _, listed = self._json(
            "GET", "/api/projects/%s/executions?limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, listed)
        self.assertEqual(listed["count"], 1)
        item = listed["results"][0]
        for key in ("id", "status", "attempt_count", "created_at",
                    "failure_code", "max_attempts", "error"):
            self.assertIn(key, item)
        self.assertEqual(item["id"], execution_id)
        self.assertEqual(item["status"], "failed")
        self.assertEqual(item["attempt_count"], 0)
        self.assertTrue(item["created_at"])
        self.assertTrue(item["failure_code"])
        self.assertEqual(item["failure_code"], "UNKNOWN_ERROR")
        self.assertEqual(item["max_attempts"], 4)
        self.assertIsInstance(item["error"], str)
        self.assertTrue(item["error"])
        self.assertNotIn("\n", item["error"])
        self.assertIn("id", item["error"].lower())

    def test_06_get_returns_same_fields_as_list_item(self):
        status, _, created = self._create(
            self.project_id, "fail-2",
            request={"parts": [{"title": "no id"}]}, max_attempts=2)
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        status, _, ran = self._json(
            "POST", "/api/executions/%s/run" % execution_id, {},
            token=self.token)
        self.assertEqual(status, 200, ran)
        status, _, listed = self._json(
            "GET", "/api/projects/%s/executions?limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, listed)
        item = listed["results"][0]
        status, _, got = self._json(
            "GET", "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, got)
        for key in ("id", "status", "attempt_count", "created_at",
                    "failure_code", "max_attempts", "error"):
            self.assertEqual(got[key], item[key], key)
        self.assertEqual(got["project_id"], self.project_id)
        self.assertEqual(got["domain"], "software_debugging")
        self.assertEqual(got["max_attempts"], 2)
        self.assertIsInstance(got["error"], str)
        self.assertNotIn("\n", got["error"])

    def test_07_queued_row_has_null_error(self):
        status, _, created = self._create(self.project_id, "queued-1")
        self.assertEqual(status, 201, created)
        status, _, listed = self._json(
            "GET", "/api/projects/%s/executions?limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, listed)
        item = listed["results"][0]
        self.assertEqual(item["status"], "queued")
        self.assertIsNone(item["failure_code"])
        self.assertIsNone(item["error"])
        self.assertEqual(item["max_attempts"], 3)


if __name__ == "__main__":
    unittest.main()
