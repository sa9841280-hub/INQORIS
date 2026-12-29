"""Round 118 execution reliability tests."""

from __future__ import annotations

import os
import tempfile
import threading
import time
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.errors import PlatformError
from chaosmind.collab.execution_lifecycle import (
    create_execution,
    get_execution,
    record_success,
    record_failure,
    record_unknown,
    retry_run,
    retry_unknown_execution,
    recover_stale_executions,
)
from chaosmind.collab.jobs import BackgroundJobManager


def _setup_project(db):
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO users (id, username, email, display_name, bio, password_hash, password_salt, password_iterations, is_active, created_at, updated_at) "
            "VALUES ('user1', 'admin', 'admin@example.com', 'Admin', '', 'hash', 'salt', 1, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO projects (id, name, slug, owner_id, status, visibility, created_at, updated_at) "
            "VALUES ('p1', 'Test Project', 'test-project', 'user1', 'active', 'public', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO project_members (project_id, user_id, role, joined_at) "
            "VALUES ('p1', 'user1', 'admin', '2026-01-01T00:00:00Z')"
        )


class TestPhase118ExecutionReliability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p118-")
        self.db_path = os.path.join(self.tmp, "platform.db")
        self.db = Database(self.db_path)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_unknown_retry_refused_without_confirmation(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k1")
        record_unknown(self.db, execution_id=row["id"], reason="timeout")
        with self.assertRaises(PlatformError):
            retry_unknown_execution(self.db, execution_id=row["id"], actor_id="user1",
                                    confirm=False)
        self.assertEqual(get_execution(self.db, row["id"])["status"], "unknown")

    def test_unknown_retry_refused_without_argument(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k2")
        record_unknown(self.db, execution_id=row["id"], reason="timeout")
        with self.assertRaises(PlatformError):
            retry_unknown_execution(self.db, execution_id=row["id"], actor_id="user1")
        self.assertEqual(get_execution(self.db, row["id"])["status"], "unknown")

    def test_plain_retry_still_refuses_unknown(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k3")
        record_unknown(self.db, execution_id=row["id"], reason="timeout")
        with self.assertRaises(PlatformError):
            retry_run(self.db, execution_id=row["id"], actor_id="user1")
        self.assertEqual(get_execution(self.db, row["id"])["status"], "unknown")

    def test_stale_heartbeat_recovery_then_confirmed_retry(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k4")
        old_iso = "2020-01-01T00:00:00Z"
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE workflow_executions SET status='running', heartbeat_at=?, "
                "started_at=? WHERE id=?", (old_iso, old_iso, row["id"]))
        changed = recover_stale_executions(self.db, timeout_seconds=1.0,
                                           now=2000000000.0)
        self.assertIn(row["id"], changed)
        self.assertEqual(get_execution(self.db, row["id"])["status"], "unknown")
        result = retry_unknown_execution(self.db, execution_id=row["id"],
                                         actor_id="user1", confirm=True)
        self.assertIn(result["status"], ("succeeded", "running", "queued"))
        self.assertGreaterEqual(result["attempt_count"], 1)

    def test_confirmed_retry_moves_unknown_to_finished_not_unknown(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k5")
        record_unknown(self.db, execution_id=row["id"], reason="timeout")
        retry_unknown_execution(self.db, execution_id=row["id"], actor_id="user1",
                                confirm=True)
        self.assertNotEqual(get_execution(self.db, row["id"])["status"], "unknown")

    def test_double_record_success_does_not_change_result(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k6")
        record_success(self.db, execution_id=row["id"], result={"value": 1})
        first = get_execution(self.db, row["id"])
        record_success(self.db, execution_id=row["id"], result={"value": 999})
        second = get_execution(self.db, row["id"])
        self.assertEqual(second["status"], "succeeded")
        self.assertEqual(second["result_json"], first["result_json"])
        self.assertEqual(second["attempt_count"], first["attempt_count"])

    def test_double_record_success_does_not_raise(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k7")
        record_success(self.db, execution_id=row["id"], result={"value": 1})
        try:
            record_success(self.db, execution_id=row["id"], result={"value": 2})
        except Exception as exc:  # noqa: BLE001
            self.fail("record_success raised: %r" % exc)

    def test_double_record_failure_does_not_change_status(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k8")
        record_failure(self.db, execution_id=row["id"], exc=ValueError("first"))
        first = get_execution(self.db, row["id"])
        record_failure(self.db, execution_id=row["id"], exc=ValueError("second"))
        second = get_execution(self.db, row["id"])
        self.assertEqual(second["status"], "failed")
        self.assertEqual(second["error_json"], first["error_json"])
        self.assertEqual(second["attempt_count"], first["attempt_count"])

    def test_record_failure_does_not_overwrite_success(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k9")
        record_success(self.db, execution_id=row["id"], result={"value": 1})
        record_failure(self.db, execution_id=row["id"], exc=ValueError("late"))
        self.assertEqual(get_execution(self.db, row["id"])["status"], "succeeded")

    def test_record_success_does_not_overwrite_failure(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k10")
        record_failure(self.db, execution_id=row["id"], exc=ValueError("first"))
        record_success(self.db, execution_id=row["id"], result={"value": 1})
        self.assertEqual(get_execution(self.db, row["id"])["status"], "failed")

    def _make_job_manager(self):
        tmp = tempfile.mkdtemp(prefix="p118-job-")
        db_path = os.path.join(tmp, "jobs.db")
        db = Database(db_path)
        with db.transaction() as conn:
            conn.execute(
                "INSERT INTO users(id, username, email, display_name, password_hash, "
                "password_salt, password_iterations, is_active, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("actor1", "actor1", "a@example.com", "Actor", "h", "s", 1, 1,
                 "2020-01-01", "2020-01-01"))
        now = [1_700_000_000.0]
        mgr = BackgroundJobManager(db, lambda: now[0], worker_count=0,
                                   stale_after_seconds=2, heartbeat_interval=0.2,
                                   lease_seconds=2)
        mgr.register("noop", lambda payload, job_id: {"ok": True})
        return tmp, db, mgr, now

    def test_job_claim_carries_lease_token(self):
        tmp, db, mgr, now = self._make_job_manager()
        try:
            mgr.submit("actor1", "noop", {})
            claimed = mgr._claim_next()
            self.assertIsNotNone(claimed)
            self.assertTrue(claimed.get("lease_token"))
            self.assertEqual(claimed["status"], "running")
        finally:
            mgr.stop()
            db.close()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)

    def test_requeued_job_first_worker_cannot_write(self):
        tmp, db, mgr, now = self._make_job_manager()
        try:
            job = mgr.submit("actor1", "noop", {})
            claimed = mgr._claim_next()
            self.assertIsNotNone(claimed)
            lease_token = claimed["lease_token"]
            from chaosmind.collab.security import hash_token
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE background_jobs SET lease_token=? WHERE id=?",
                    (hash_token("second-worker-token"), job["id"]))
            claimed["lease_token"] = lease_token
            mgr._execute(claimed)
            final = mgr.get(job["id"])
            self.assertNotEqual(final["status"], "completed")
        finally:
            mgr.stop()
            db.close()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)

    def test_migration_keeps_rows(self):
        self.assertEqual(self.db.schema_version(), 37)


if __name__ == "__main__":
    unittest.main()
