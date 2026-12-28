import json, os, tempfile, time, unittest, threading

from chaosmind.collab.db import Database
from chaosmind.collab.errors import ForbiddenError, NotFoundError, ConflictError, PlatformError
from chaosmind.collab.execution_lifecycle import (
    create_execution, claim_execution, record_success, record_failure,
    record_unknown, run_execution, retry_run, recover_stale_executions,
    get_execution, list_executions
)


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


class TestExecutionLifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p19-5-")
        self.db_path = os.path.join(self.tmp, "platform.db")
        self.db = Database(self.db_path)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_create_idempotent_same_key_request(self):
        _setup_project(self.db)
        request = {"domain": "test", "data": "run1"}
        row1 = create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request=request, idempotency_key="key1")
        self.assertEqual(row1["status"], "queued")
        row2 = create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request=request, idempotency_key="key1")
        self.assertEqual(row1["id"], row2["id"])
        self.assertEqual(row2["status"], "queued")

    def test_create_different_request_same_key_raises_conflict(self):
        _setup_project(self.db)
        request1 = {"domain": "test", "data": "run1"}
        request2 = {"domain": "test", "data": "run2"}
        create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request=request1, idempotency_key="key2")
        with self.assertRaises(ConflictError):
            create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request=request2, idempotency_key="key2")

    def test_create_refuses_non_member(self):
        with self.db.transaction() as conn:
            conn.execute("INSERT INTO users (id, username, email, display_name, bio, password_hash, password_salt, password_iterations, is_active, created_at, updated_at) VALUES ('user1', 'admin', 'admin@example.com', 'Admin', '', 'hash', 'salt', 1, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
            conn.execute("INSERT INTO users (id, username, email, display_name, bio, password_hash, password_salt, password_iterations, is_active, created_at, updated_at) VALUES ('user2', 'nonmember', 'nonmember@example.com', 'Non Member', '', 'hash', 'salt', 1, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
            conn.execute("INSERT INTO projects (id, name, slug, owner_id, status, visibility, created_at, updated_at) VALUES ('p1', 'Test Project', 'test-project', 'user1', 'active', 'public', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
        with self.assertRaises(ForbiddenError):
            create_execution(self.db, project_reference="p1", actor_id="user2", domain="test", request={}, idempotency_key="key3")

    def test_claim_execution_concurrent(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request={}, idempotency_key="key4")
        exec_id = row["id"]
        results = []
        t1 = threading.Thread(target=lambda: results.append(claim_execution(self.db, execution_id=exec_id)))
        t2 = threading.Thread(target=lambda: results.append(claim_execution(self.db, execution_id=exec_id)))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        wins = sum(1 for r in results if r is True)
        self.assertEqual(wins, 1, "Expected exactly 1 winner, got %d: %s" % (wins, results))

    def test_run_execution_success(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request={"domain": "test", "data": "run"}, idempotency_key="key5")
        def runner(ctx):
            return {"workflow_id": "wf-123", "result": "ok"}
        result = run_execution(self.db, row["id"], runner=runner)
        self.assertEqual(result["status"], "succeeded")
        self.assertIsNotNone(result["result_json"])
        self.assertEqual(result["attempt_count"], 0)
        self.assertEqual(result["workflow_id"], "wf-123")

    def test_runner_exception_gives_failed(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request={}, idempotency_key="key6")
        def runner_raise(ctx):
            raise ValueError("test error")
        result = run_execution(self.db, row["id"], runner=runner_raise)
        self.assertEqual(result["status"], "failed")
        self.assertIsNotNone(result["failure_code"])
        self.assertNotIn("traceback", json.loads(result["error_json"]))

    def test_unknown_outcome_no_retry(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request={}, idempotency_key="key7")
        record_unknown(self.db, execution_id=row["id"], reason="timeout")
        self.assertEqual(get_execution(self.db, row["id"])["status"], "unknown")
        with self.assertRaises(PlatformError):
            retry_run(self.db, execution_id=row["id"], actor_id="user1")

    def test_retry_run_under_limit(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="engineering", request={}, idempotency_key="key8")
        record_failure(self.db, execution_id=row["id"], exc=ValueError("test error"))
        result = retry_run(self.db, execution_id=row["id"], actor_id="user1")
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["attempt_count"], 1)
        # Now test limit exceeded
        row2 = create_execution(self.db, project_reference="p1", actor_id="user1", domain="engineering", request={}, idempotency_key="key9")
        record_failure(self.db, execution_id=row2["id"], exc=ValueError("test error"))
        result2 = retry_run(self.db, execution_id=row2["id"], actor_id="user1")
        self.assertEqual(result2["attempt_count"], 1)
        # Reset to failed for another retry (record_failure no longer overwrites a
        # finished row after Round 118 idempotency).
        with self.db.immediate_transaction() as conn:
            conn.execute("UPDATE workflow_executions SET status='failed' WHERE id=?", (row2["id"],))
        result3 = retry_run(self.db, execution_id=row2["id"], actor_id="user1")
        self.assertEqual(result3["attempt_count"], 2)
        # Reset to failed for another retry (record_failure no longer overwrites a
        # finished row after Round 118 idempotency).
        with self.db.immediate_transaction() as conn:
            conn.execute("UPDATE workflow_executions SET status='failed' WHERE id=?", (row2["id"],))
        result4 = retry_run(self.db, execution_id=row2["id"], actor_id="user1")
        self.assertEqual(result4["attempt_count"], 3)
        # Reset to failed - should now be at limit
        with self.db.immediate_transaction() as conn:
            conn.execute("UPDATE workflow_executions SET status='failed' WHERE id=?", (row2["id"],))
        with self.assertRaises(PlatformError):
            retry_run(self.db, execution_id=row2["id"], actor_id="user1")

    def test_many_concurrent_retries(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request={}, idempotency_key="key10", max_attempts=3)
        record_failure(self.db, execution_id=row["id"], exc=ValueError("test error"))
        admitted = []
        refused = []
        def do_retry():
            try:
                retry_run(self.db, execution_id=row["id"], actor_id="user1")
                admitted.append(1)
            except PlatformError:
                refused.append(1)
        threads = []
        for _ in range(8):
            t = threading.Thread(target=do_retry)
            threads.append(t)
            t.start()
        for t in threads:
            t.join()
        final = self.db.connect().execute("SELECT attempt_count, status FROM workflow_executions WHERE id = ?", (row["id"],)).fetchone()
        admitted_count = len(admitted)
        refused_count = len(refused)
        self.assertEqual(admitted_count + refused_count, 8)
        self.assertTrue(final["attempt_count"] <= 3, "attempt_count %d exceeds max_attempts 3" % final["attempt_count"])
        self.assertTrue(admitted_count <= 3, "admitted %d exceeds max_attempts 3" % admitted_count)
        # attempt_count, admitted count, and retry record count all agree
        self.assertEqual(final["attempt_count"], admitted_count,
                        "attempt_count %d != admitted %d" % (final["attempt_count"], admitted_count))

    def test_recover_stale(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request={}, idempotency_key="key11")
        old_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(1000000.0 - 400))
        with self.db.transaction() as conn:
            conn.execute("UPDATE workflow_executions SET status = 'running', heartbeat_at = ? WHERE id = ?", (old_iso, row["id"]))
        changed = recover_stale_executions(self.db, timeout_seconds=300.0, now=1000000.0)
        self.assertIn(row["id"], changed)
        self.assertEqual(get_execution(self.db, row["id"])["status"], "unknown")

    def test_persistence_across_connections(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="test", request={}, idempotency_key="key12")
        record_failure(self.db, execution_id=row["id"], exc=ValueError("test error"))
        row2 = get_execution(self.db, row["id"])
        self.assertEqual(row2["status"], "failed")
        self.assertEqual(row2["attempt_count"], 0)
        self.assertEqual(row2["failure_code"], "UNKNOWN_ERROR")

    def test_retry_refused_leaves_row_unchanged(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="engineering", request={}, idempotency_key="key11", max_attempts=2)
        record_failure(self.db, execution_id=row["id"], exc=ValueError("test error"))
        # Set attempt_count to max
        with self.db.immediate_transaction() as conn:
            conn.execute("UPDATE workflow_executions SET attempt_count = 2 WHERE id = ?", (row["id"],))
            conn.commit()
        # Attempt retry - should raise
        with self.assertRaises(PlatformError):
            retry_run(self.db, execution_id=row["id"], actor_id="user1")
        # Fresh read: status still failed, attempt_count unchanged
        fresh = get_execution(self.db, execution_id=row["id"])
        self.assertEqual(fresh["status"], "failed")
        self.assertEqual(fresh["attempt_count"], 2)

    def test_second_retry_after_reset_is_refused(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="engineering", request={}, idempotency_key="key12", max_attempts=3)
        record_failure(self.db, execution_id=row["id"], exc=ValueError("test error"))
        # First retry: admitted, runs, succeeds
        result = retry_run(self.db, execution_id=row["id"], actor_id="user1")
        self.assertEqual(result["attempt_count"], 1)
        # Second retry while row is succeeded (not failed): refused
        with self.assertRaises(PlatformError):
            retry_run(self.db, execution_id=row["id"], actor_id="user1")
        # attempt_count unchanged by the refused retry
        fresh = get_execution(self.db, execution_id=row["id"])
        self.assertEqual(fresh["attempt_count"], 1)

    def test_retry_from_unknown_and_succeeded_refused(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="engineering", request={}, idempotency_key="key13", max_attempts=3)
        # Unknown status
        record_unknown(self.db, execution_id=row["id"], reason="test timeout")
        with self.assertRaises(PlatformError):
            retry_run(self.db, execution_id=row["id"], actor_id="user1")
        # Succeeded status
        record_success(self.db, execution_id=row["id"], result={})
        with self.assertRaises(PlatformError):
            retry_run(self.db, execution_id=row["id"], actor_id="user1")

    def test_successful_retry_increments_by_exactly_one(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1", domain="engineering", request={}, idempotency_key="key14", max_attempts=3)
        record_failure(self.db, execution_id=row["id"], exc=ValueError("test error"))
        result = retry_run(self.db, execution_id=row["id"], actor_id="user1")
        self.assertEqual(result["attempt_count"], 1)
        self.assertIn(result["status"], ("succeeded", "running"))
        self.assertIsNotNone(result["heartbeat_at"])


if __name__ == "__main__":
    unittest.main()
