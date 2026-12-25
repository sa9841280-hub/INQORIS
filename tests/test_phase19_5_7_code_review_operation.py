"""Phase 19.5.7 static code review operation tests.

Uses real files on disk in a temporary directory set as
CHAOSMIND_ANALYSIS_ROOTS and the real HTTP server layer. No mocks.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_7_code_review_operation -v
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

from chaosmind.collab.operations import Operation, get, names
from chaosmind.collab.operations_code_review import CodeReviewStaticOperation
from chaosmind.collab.server import create_server


class CodeReviewStaticTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-7-")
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
        self.op = get("code.review.static")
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

    def _write(self, relative, text):
        path = os.path.join(self.base_root, *relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def _write_bytes(self, relative, data):
        path = os.path.join(self.base_root, *relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def _start_server(self):
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

        def _stop():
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

        self.addCleanup(_stop)
        self.base_url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        status, _, reg = self._json("POST", "/api/auth/register", {
            "username": "codereview", "email": "codereview@example.com",
            "password": "password123"})
        self.assertEqual(status, 201, reg)
        self.token = reg["token"]
        status, _, project = self._json("POST", "/api/projects", {
            "name": "Code Review Project", "visibility": "private"},
            token=self.token)
        self.assertEqual(status, 201, project)
        self.project_id = project["id"]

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

    def _create_execution(self, key, request):
        return self._json(
            "POST", "/api/projects/%s/executions" % self.project_id,
            {"domain": "software_debugging", "request": request,
             "idempotency_key": key, "max_attempts": 3,
             "operation": "code.review.static"},
            token=self.token)


class CodeReviewValidationTests(CodeReviewStaticTestBase):
    def test_01_registry_has_code_review_static_operation(self):
        self.assertIn("code.review.static", names())
        self.assertIsInstance(self.op, Operation)
        self.assertIsInstance(self.op, CodeReviewStaticOperation)
        self.assertEqual(self.op.name, "code.review.static")

    def test_02_validate_rejects_non_object_request(self):
        for request in (None, [], "x", 5, True):
            self.assertEqual(self.op.validate(request),
                             ["request must be an object"])

    def test_03_validate_rejects_unknown_key_naming_it(self):
        errors = self.op.validate({"root": self.base_root, "bogus": 1})
        self.assertEqual(errors, ["unknown request key: bogus"])
        errors = self.op.validate(
            {"root": self.base_root, "bogus": 1, "extra": 2})
        self.assertIn("unknown request key: bogus", errors)
        self.assertIn("unknown request key: extra", errors)

    def test_04_validate_rejects_missing_or_empty_root(self):
        for request in ({}, {"files": []}, {"root": ""}, {"root": "   "},
                        {"root": None}):
            errors = self.op.validate(request)
            self.assertIn("root is required", errors, request)

    def test_05_validate_rejects_relative_root(self):
        errors = self.op.validate({"root": "pkg"})
        self.assertTrue(errors)
        self.assertTrue(any("absolute path" in err for err in errors), errors)

    def test_06_validate_rejects_root_not_existing_directory(self):
        missing = os.path.join(self.base_root, "does_not_exist")
        errors = self.op.validate({"root": missing})
        self.assertTrue(any("existing directory" in err for err in errors), errors)
        file_path = os.path.join(self.base_root, "pkg", "app.py")
        errors = self.op.validate({"root": file_path})
        self.assertTrue(any("existing directory" in err for err in errors), errors)

    def test_07_validate_rejects_root_outside_allowed_base(self):
        errors = self.op.validate({"root": self.outside_root})
        self.assertTrue(any("outside the allowed" in err for err in errors), errors)
        escaping = os.path.join(self.base_root, "..", "outside_root")
        errors = self.op.validate({"root": escaping})
        self.assertTrue(any("outside the allowed" in err for err in errors), errors)

    def test_08_validate_rejects_files_not_list(self):
        for files in ("pkg/app.py", {"a": 1}, None, 5):
            errors = self.op.validate({"root": self.base_root, "files": files})
            self.assertIn("files must be a list", errors, files)

    def test_09_validate_rejects_absolute_file_path(self):
        absolute = os.path.join(self.base_root, "pkg", "app.py")
        errors = self.op.validate({"root": self.base_root, "files": [absolute]})
        self.assertTrue(any("relative path" in err for err in errors), errors)

    def test_10_validate_rejects_parent_segment(self):
        for item in ("pkg/../app.py", "../outside.py", "pkg\\..\\app.py"):
            errors = self.op.validate(
                {"root": self.base_root, "files": [item]})
            self.assertTrue(any("'..'" in err for err in errors), (item, errors))

    def test_11_validate_rejects_more_than_200_files(self):
        files = ["pkg/mod_%03d.py" % index for index in range(201)]
        errors = self.op.validate({"root": self.base_root, "files": files})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("at most 200", errors[0])
        allowed = ["pkg/mod_%03d.py" % index for index in range(200)]
        self.assertEqual(self.op.validate(
            {"root": self.base_root, "files": allowed}), [])

    def test_12_validate_rejects_file_not_py(self):
        errors = self.op.validate(
            {"root": self.base_root, "files": ["pkg/app.py", "pkg/data.txt"]})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(".py", errors[0])
        self.assertIn("pkg/data.txt", errors[0])

    def test_13_validate_rejects_bad_max_findings(self):
        for value in (0, 501, -1, "10", 1.5, True, False, None):
            errors = self.op.validate(
                {"root": self.base_root, "max_findings": value})
            self.assertEqual(len(errors), 1, (value, errors))
            self.assertIn("max_findings", errors[0])
        for value in (1, 200, 500):
            self.assertEqual(self.op.validate(
                {"root": self.base_root, "max_findings": value}), [])

    def test_14_validate_accepts_root_only_and_optional_fields(self):
        self.assertEqual(self.op.validate({"root": self.base_root}), [])
        self.assertEqual(self.op.validate({
            "root": self.base_root,
            "files": ["pkg/app.py", "pkg/math_utils.py"],
            "max_findings": 10}), [])


class CodeReviewRunTests(CodeReviewStaticTestBase):
    def test_15_real_analysis_reports_defect_and_sha256_provenance(self):
        result = self.op.run({}, {"root": self.base_root})
        self.assertEqual(set(result.keys()), {
            "summary", "findings", "provenance", "limits", "generated_at"})
        self.assertEqual(result["summary"]["files_analyzed"], 3)
        self.assertEqual(result["summary"]["analysis"], "analyze_program")
        self.assertGreaterEqual(result["summary"]["findings"], 1)
        self.assertGreaterEqual(result["summary"]["by_severity"]["high"], 1)
        self.assertEqual(result["summary"]["findings"], len(result["findings"]))
        self.assertTrue(result["generated_at"].endswith("Z"))
        defect = [
            item for item in result["findings"]
            if item["kind"] == "cross_file_call_binding"
            and item["file"] == "pkg/app.py"
        ]
        self.assertEqual(len(defect), 1, result["findings"])
        finding = defect[0]
        self.assertEqual(finding["severity"], "high")
        self.assertEqual(finding["line"], 5)
        self.assertIn("missing required argument 'right'", finding["message"])
        self.assertTrue(finding["id"])
        self.assertEqual(result["limits"], {
            "max_files": 200,
            "max_findings": 200,
            "files_truncated": False,
            "findings_truncated": False,
            "skipped": [],
        })
        self.assertEqual(result["provenance"]["root"],
                         os.path.realpath(self.base_root))
        files = result["provenance"]["files"]
        self.assertEqual([item["path"] for item in files], [
            "pkg/__init__.py", "pkg/app.py", "pkg/math_utils.py"])
        for item in files:
            host = os.path.join(self.base_root, *item["path"].split("/"))
            with open(host, "rb") as handle:
                raw = handle.read()
            self.assertEqual(item["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(item["bytes"], len(raw))

    def test_16_findings_capped_and_marked_truncated(self):
        self._write(
            "pkg/multi.py",
            "def pair(a, b):\n"
            "    return a + b\n"
            "\n"
            "\n"
            "def first():\n"
            "    return pair(1)\n"
            "\n"
            "\n"
            "def second():\n"
            "    return pair(2)\n")
        result = self.op.run({}, {
            "root": self.base_root, "files": ["pkg/multi.py"],
            "max_findings": 1})
        self.assertEqual(result["summary"]["files_analyzed"], 1)
        self.assertEqual(result["summary"]["findings"], 2)
        self.assertEqual(result["summary"]["by_severity"]["high"], 2)
        self.assertEqual(len(result["findings"]), 1)
        self.assertTrue(result["limits"]["findings_truncated"])
        self.assertEqual(result["limits"]["max_findings"], 1)
        self.assertFalse(result["limits"]["files_truncated"])

    def test_17_default_files_sorted_capped_at_200_and_marked_truncated(self):
        many_root = os.path.join(self.base_root, "many")
        os.makedirs(many_root)
        for index in range(201):
            path = os.path.join(many_root, "mod_%03d.py" % index)
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("VALUE = %d\n" % index)
        result = self.op.run({}, {"root": many_root})
        self.assertEqual(result["summary"]["files_analyzed"], 200)
        self.assertEqual(len(result["provenance"]["files"]), 200)
        self.assertTrue(result["limits"]["files_truncated"])
        self.assertEqual(
            [item["path"] for item in result["provenance"]["files"]],
            ["mod_%03d.py" % index for index in range(200)])

    def test_18_undecodable_file_skipped_not_fatal(self):
        self._write_bytes("pkg/broken.py", b"\xff\xfe\xfd\xfc")
        result = self.op.run({}, {"root": self.base_root})
        self.assertEqual(result["summary"]["files_analyzed"], 3)
        self.assertGreaterEqual(result["summary"]["findings"], 1)
        skipped = result["limits"]["skipped"]
        self.assertEqual(len(skipped), 1, skipped)
        self.assertEqual(skipped[0]["path"], "pkg/broken.py")
        self.assertIn("UTF-8", skipped[0]["reason"])
        self.assertNotIn(
            "pkg/broken.py",
            [item["path"] for item in result["provenance"]["files"]])
        self.assertTrue(any(
            item["kind"] == "cross_file_call_binding"
            for item in result["findings"]))

    def test_19_run_missing_root_raises_clear_exception(self):
        missing = os.path.join(self.base_root, "missing_root")
        with self.assertRaises(ValueError) as ctx:
            self.op.run({}, {"root": missing})
        message = str(ctx.exception)
        self.assertIn("root", message.lower())
        self.assertIn("existing directory", message)


class CodeReviewHttpTests(CodeReviewStaticTestBase):
    def test_20_http_end_to_end_code_review_succeeds_with_result_json(self):
        self._start_server()
        status, _, created = self._create_execution("code-review-e2e", {
            "root": self.base_root, "max_findings": 50})
        self.assertEqual(status, 201, created)
        self.assertEqual(created["operation"], "code.review.static")
        execution_id = created["id"]
        status, _, ran = self._json(
            "POST", "/api/executions/%s/run" % execution_id, {},
            token=self.token)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "succeeded")
        with self.svc.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?",
                (execution_id,)).fetchone()
            problem_count = conn.execute(
                "SELECT COUNT(*) AS n FROM problem_workflows").fetchone()["n"]
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(row["operation"], "code.review.static")
        self.assertEqual(problem_count, 0)
        result = json.loads(row["result_json"])
        self.assertEqual(result["summary"]["files_analyzed"], 3)
        self.assertGreaterEqual(result["summary"]["findings"], 1)
        self.assertEqual(result["summary"]["analysis"], "analyze_program")
        self.assertTrue(result["findings"])
        self.assertIn("high", result["summary"]["by_severity"])
        self.assertIn("root", result["provenance"])
        self.assertEqual(result["provenance"]["root"],
                         os.path.realpath(self.base_root))
        self.assertEqual(result["limits"]["max_findings"], 50)
        self.assertIn("skipped", result["limits"])
        self.assertTrue(result["generated_at"].endswith("Z"))

    def test_21_http_run_missing_root_ends_failed_with_readable_error(self):
        self._start_server()
        missing = os.path.join(self.base_root, "missing_root")
        status, _, created = self._create_execution(
            "code-review-missing", {"root": missing})
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        status, _, ran = self._json(
            "POST", "/api/executions/%s/run" % execution_id, {},
            token=self.token)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "failed")
        with self.svc.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?",
                (execution_id,)).fetchone()
        self.assertEqual(row["status"], "failed")
        self.assertIsNotNone(row["failure_code"])
        error = json.loads(row["error_json"])
        self.assertIn("root", error["message"].lower())
        self.assertIn("existing directory", error["message"])
        status, _, got = self._json(
            "GET", "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, got)
        self.assertEqual(got["operation"], "code.review.static")
        self.assertIsInstance(got["error"], str)
        self.assertIn("root", got["error"].lower())


if __name__ == "__main__":
    unittest.main()
