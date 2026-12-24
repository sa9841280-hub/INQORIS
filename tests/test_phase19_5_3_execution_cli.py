"""Phase 19.5.3 execution CLI tests.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_3_execution_cli -v
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
import uuid

from chaosmind.cli import main
from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.execution_lifecycle import (
    record_unknown,
    run_execution,
)
from chaosmind.collab.service import PlatformService


class ExecutionCliTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-3c-")
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "CLI Project", visibility="private")
        self.project_id = self.project["id"]

    def tearDown(self):
        try:
            self.svc.close()
        except Exception:
            pass
        self.tmp.cleanup()

    def _run_cli(self, argv):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def _create(self, key, request=None):
        payload = {
            "domain": "software_debugging",
            "request": {} if request is None else request,
            "idempotency_key": key,
            "max_attempts": 3,
        }
        status, _, body = self.api.dispatch(
            "POST",
            "/api/projects/{}/executions".format(self.project_id),
            headers={"Authorization": "Bearer " + self.token,
                     "Content-Type": "application/json"},
            body=json.dumps(payload).encode("utf-8"))
        self.assertEqual(status, 201, body)
        return json.loads(body.decode("utf-8"))["id"]

    def _row(self, eid):
        with self.svc.db.transaction() as conn:
            found = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?", (eid,)).fetchone()
            return dict(found) if found is not None else None

    def _count_problem_workflows(self, workflow_id=None):
        with self.svc.db.transaction() as conn:
            if workflow_id is None:
                return conn.execute(
                    "SELECT COUNT(*) AS n FROM problem_workflows").fetchone()["n"]
            return conn.execute(
                "SELECT COUNT(*) AS n FROM problem_workflows WHERE id = ?",
                (workflow_id,)).fetchone()["n"]


class ExecutionCliTests(ExecutionCliTestBase):
    def test_01_list_empty_project_exits_zero_and_says_no_executions(self):
        code, out, err = self._run_cli([
            "executions", "list", "--project", self.project_id,
            "--db", self.db_path])
        self.assertEqual(code, 0)
        self.assertIn("no executions", out.lower())
        self.assertNotIn("Traceback", out + err)
        # unknown project is exit 1 with one clear error sentence
        code, out, err = self._run_cli([
            "executions", "list", "--project", "no-such-project",
            "--db", self.db_path])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("not found", err.lower())
        self.assertEqual(len([l for l in err.splitlines() if l.strip()]), 1)

    def test_02_list_shows_three_queued_rows_with_expected_columns(self):
        ids = [self._create("cliq-%d" % i) for i in range(3)]
        code, out, err = self._run_cli([
            "executions", "list", "--project", self.project_id,
            "--db", self.db_path])
        self.assertEqual(code, 0, err)
        lines = [line for line in out.splitlines() if line.strip()]
        self.assertEqual(len(lines), 3, out)
        seen = {}
        for line in lines:
            parts = line.split()
            self.assertEqual(len(parts), 5, line)
            short, status, attempt, created_at, failure = parts
            self.assertEqual(len(short), 8)
            self.assertEqual(status, "queued")
            self.assertEqual(attempt, "0/3")
            self.assertIn("T", created_at)
            self.assertEqual(failure, "-")
            seen[short] = line
        for eid in ids:
            self.assertIn(eid[:8], seen)
        self.assertNotIn(self.token, out)
        self.assertNotIn("Traceback", out + err)

    def test_03_list_status_succeeded_hides_queued_rows(self):
        done_id = self._create("clid")
        queued_ids = [self._create("cliq-%d" % i) for i in range(2)]
        status, _, body = self.api.dispatch(
            "POST", "/api/executions/{}/run".format(done_id),
            headers={"Authorization": "Bearer " + self.token},
            body=b"")
        self.assertEqual(status, 200, body)
        code, out, err = self._run_cli([
            "executions", "list", "--project", self.project_id,
            "--status", "succeeded", "--db", self.db_path])
        self.assertEqual(code, 0, err)
        self.assertIn(done_id[:8], out)
        self.assertIn("succeeded", out)
        for eid in queued_ids:
            self.assertNotIn(eid[:8], out)
        self.assertEqual(len([l for l in out.splitlines() if l.strip()]), 1)

    def test_04_list_bad_status_exits_2_and_prints_one_error_sentence(self):
        self._create("clibad")
        code, out, err = self._run_cli([
            "executions", "list", "--project", self.project_id,
            "--status", "bogus", "--db", self.db_path])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        lines = [line for line in err.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1, err)
        self.assertTrue(lines[0].startswith("Error:"))
        self.assertIn("bogus", lines[0])
        self.assertNotIn("Traceback", err)

    def test_05_show_missing_id_exits_1_and_bad_id_exits_2(self):
        missing = str(uuid.uuid4())
        code, out, err = self._run_cli([
            "executions", "show", missing, "--db", self.db_path])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("not found", err.lower())
        self.assertEqual(len([l for l in err.splitlines() if l.strip()]), 1)
        self.assertNotIn("Traceback", err)
        code, out, err = self._run_cli([
            "executions", "show", "not-a-uuid", "--db", self.db_path])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertEqual(len([l for l in err.splitlines() if l.strip()]), 1)
        self.assertNotIn("Traceback", err)

    def test_06_show_real_row_prints_status_attempt_and_request(self):
        eid = self._create("clishow", request={"seed": 1})
        code, out, err = self._run_cli([
            "executions", "show", eid, "--db", self.db_path])
        self.assertEqual(code, 0, err)
        self.assertIn("status: queued", out)
        self.assertIn("attempt: 0/3", out)
        self.assertIn("Request:", out)
        self.assertIn('"seed": 1', out)
        self.assertIn("Result:", out)
        self.assertIn("Error:", out)
        self.assertNotIn(self.token, out)
        self.assertNotIn("Traceback", out + err)

    def test_07_run_once_two_queued_rows_succeed_with_workflow_and_stats(self):
        ids = [self._create("clirun-%d" % i) for i in range(2)]
        code, out, err = self._run_cli([
            "executions", "run-once", "--project", self.project_id,
            "--threads", "2", "--db", self.db_path])
        self.assertEqual(code, 0, err)
        stats = json.loads(out.strip())
        self.assertEqual(stats["claimed"], 2)
        self.assertEqual(stats["succeeded"], 2)
        for eid in ids:
            row = self._row(eid)
            self.assertEqual(row["status"], "succeeded")
            self.assertIsNotNone(row["workflow_id"])
            self.assertEqual(self._count_problem_workflows(row["workflow_id"]), 1)
        self.assertEqual(self._count_problem_workflows(), 2)
        self.assertNotIn("Traceback", out + err)

    def test_08_retry_failed_under_limit_exits_0_and_unknown_exits_3(self):
        failed_id = self._create("clifail")
        # Make the row failed with a valid request so the existing retry path
        # requeues it and then runs the real runner to a succeeded row.
        def boom(ctx):
            raise ValueError("boom")
        run_execution(self.svc.db, failed_id, runner=boom)
        failed_row = self._row(failed_id)
        self.assertEqual(failed_row["status"], "failed")
        self.assertEqual(failed_row["attempt_count"], 0)
        code, out, err = self._run_cli([
            "executions", "retry", failed_id, "--db", self.db_path])
        self.assertEqual(code, 0, err)
        row = self._row(failed_id)
        self.assertEqual(row["attempt_count"], 1)
        self.assertEqual(row["status"], "succeeded")
        self.assertIsNotNone(row["workflow_id"])
        self.assertEqual(self._count_problem_workflows(row["workflow_id"]), 1)
        self.assertNotIn("Traceback", out + err)
        unknown_id = self._create("cliunknown")
        record_unknown(self.svc.db, unknown_id, reason="test")
        code, out, err = self._run_cli([
            "executions", "retry", unknown_id, "--db", self.db_path])
        self.assertEqual(code, 3)
        self.assertEqual(out, "")
        lines = [line for line in err.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1, err)
        self.assertIn("unknown", lines[0].lower())
        self.assertNotIn("Traceback", err)
        self.assertEqual(self._row(unknown_id)["status"], "unknown")

    def test_09_run_once_bad_threads_or_number_exits_2(self):
        cases = [
            ["executions", "run-once", "--project", self.project_id,
             "--threads", "0", "--db", self.db_path],
            ["executions", "run-once", "--project", self.project_id,
             "--threads", "abc", "--db", self.db_path],
            ["executions", "run-once", "--project", self.project_id,
             "--limit", "0", "--db", self.db_path],
            ["executions", "list", "--project", self.project_id,
             "--limit", "nope", "--db", self.db_path],
        ]
        for argv in cases:
            code, out, err = self._run_cli(argv)
            self.assertEqual(code, 2, (argv, err))
            self.assertEqual(out, "")
            lines = [line for line in err.splitlines() if line.strip()]
            self.assertEqual(len(lines), 1, (argv, err))
            self.assertTrue(lines[0].startswith("Error:"), err)
            self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
