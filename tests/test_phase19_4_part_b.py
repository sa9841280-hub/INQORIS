import json, os, tempfile, time, unittest
from chaosmind.collab.db import Database
from chaosmind.collab.security import hash_token
from chaosmind.collab.service import PlatformService
from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.workflow_execution import (
    start_execution,
    recover_executions,
    reconcile_execution,
    retry_execution,
    get_retry_count,
    get_retry_records,
    ReconciliationError,
    RetryLimitExceeded,
)


def _db(path):
    return Database(os.path.join(path, "t.sqlite"))


class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.db = _db(tempfile.mkdtemp())

    def tearDown(self):
        self.db.close()

    def test_recovery_twice_gives_same_state(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k1", request_data={"a": "r"})
        self.assertEqual(recover_executions(self.db, timeout_seconds=0, now=time.time() + 1), 1)
        self.assertEqual(recover_executions(self.db, timeout_seconds=0, now=time.time() + 1), 0)

    def test_abandoned_execution_is_visible(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k2", request_data={"a": "r"})
        recover_executions(self.db, timeout_seconds=0, now=time.time() + 1)
        with self.db.transaction() as c:
            r = c.execute(
                "SELECT status, response_json FROM workflow_execution_keys WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k2"),
            ).fetchone()
            self.assertEqual(r["status"], "abandoned")
            m = json.loads(r["response_json"])
            self.assertIn("reason", m)
            self.assertIn("recovered_at", m)


class TestReconciliation(unittest.TestCase):
    def setUp(self):
        self.db = _db(tempfile.mkdtemp())

    def tearDown(self):
        self.db.close()

    def test_reconcile_execution(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k3", request_data={"a": "r"})
        with self.db.immediate_transaction() as c:
            c.execute(
                "UPDATE workflow_execution_keys SET status='needs_reconcile' WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k3"),
            )
        self.assertEqual(
            reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k3", outcome="success", reconciled_by="op1"),
            "reconciled",
        )

    def test_reconcile_refuses_to_overwrite_final(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k4", request_data={"a": "r"})
        with self.db.immediate_transaction() as c:
            c.execute(
                "UPDATE workflow_execution_keys SET status='completed' WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k4"),
            )
        with self.assertRaises(ReconciliationError):
            reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k4", outcome="success", reconciled_by="op1")

    def test_reconcile_idempotent_same_outcome(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k5", request_data={"a": "r"})
        reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k5", outcome="success", reconciled_by="op1")
        self.assertEqual(
            reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k5", outcome="success", reconciled_by="op2"),
            "already_reconciled",
        )

    def test_reconcile_refuses_different_outcome_after_reconciled(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k6", request_data={"a": "r"})
        reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k6", outcome="success", reconciled_by="op1")
        with self.assertRaises(ReconciliationError):
            reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k6", outcome="failure", reconciled_by="op2")


class TestRetryLimits(unittest.TestCase):
    def setUp(self):
        self.db = _db(tempfile.mkdtemp())

    def tearDown(self):
        self.db.close()

    def test_retry_stops_at_limit(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k7", request_data={"a": "r"})
        for i in range(1, 4):
            self.assertEqual(retry_execution(self.db, scope_id="p1", execution_type="wf", key="k7", max_attempts=3), i)
        with self.assertRaises(RetryLimitExceeded):
            retry_execution(self.db, scope_id="p1", execution_type="wf", key="k7", max_attempts=3)

    def test_retry_record_exists_per_attempt(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k8", request_data={"a": "r"})
        retry_execution(self.db, scope_id="p1", execution_type="wf", key="k8", max_attempts=3)
        retry_execution(self.db, scope_id="p1", execution_type="wf", key="k8", max_attempts=3)
        recs = get_retry_records(self.db, scope_id="p1", execution_type="wf", key="k8")
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0]["attempt"], 1)
        self.assertEqual(recs[1]["attempt"], 2)

    def test_retry_count(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k9", request_data={"a": "r"})
        self.assertEqual(get_retry_count(self.db, scope_id="p1", execution_type="wf", key="k9"), 0)
        retry_execution(self.db, scope_id="p1", execution_type="wf", key="k9", max_attempts=3)
        self.assertEqual(get_retry_count(self.db, scope_id="p1", execution_type="wf", key="k9"), 1)



class APITests(unittest.TestCase):
    """Wire the new Phase 19.4 recovery/reconciliation/retry API endpoints."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-4api")
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=os.path.join(self.tmp.name, "uploads"))
        self.db = self.svc.db
        self.api = PlatformAPI(self.svc)
        reg = self.svc.register("admin", "admin@example.com", "password123")
        self.token = reg["token"]

    def tearDown(self):
        self.api = None
        self.svc.close()
        self.tmp.cleanup()

    def _call(self, method, path, data=None):
        headers = {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"}
        body = json.dumps(data).encode() if data is not None else b""
        status, _, payload = self.api.dispatch(method, path, headers=headers, body=body)
        return status, payload

    def test_reconcile_returns_new_state(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k3", request_data={"a": "r"})
        with self.db.immediate_transaction() as c:
            c.execute(
                "UPDATE workflow_execution_keys SET status='needs_reconcile' WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k3"),
            )
        status, payload = self._call(
            "POST", "/api/workflow-executions/reconcile",
            {"scope_id": "p1", "execution_type": "wf", "key": "k3", "outcome": "success", "reconciled_by": "admin"},
        )
        self.assertEqual(status, 200)
        body = json.loads(payload)
        self.assertEqual(body["status"], "reconciled")

    def test_recovery_returns_count(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k1", request_data={"a": "r"})
        with self.db.immediate_transaction() as c:
            c.execute(
                "UPDATE workflow_execution_keys SET status='in_progress' WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k1"),
            )
        status, payload = self._call(
            "POST", "/api/workflow-executions/recover",
            {"timeout_seconds": 300, "now": time.time() + 1},
        )
        self.assertEqual(status, 200)
        body = json.loads(payload)
        self.assertIn("count", body)
        status2, _ = self._call(
            "POST", "/api/workflow-executions/recover",
            {"timeout_seconds": 300, "now": time.time() + 1},
        )
        self.assertEqual(status2, 200)

    def test_retry_limit_refused_through_api(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k7", request_data={"a": "r"})
        for i in range(1, 4):
            status, payload = self._call(
                "POST", "/api/workflow-executions/retry",
                {"scope_id": "p1", "execution_type": "wf", "key": "k7", "max_attempts": 3},
            )
            self.assertEqual(status, 200)
            body = json.loads(payload)
            self.assertEqual(body["attempt"], i)
        status, payload = self._call(
            "POST", "/api/workflow-executions/retry",
            {"scope_id": "p1", "execution_type": "wf", "key": "k7", "max_attempts": 3},
        )
        self.assertEqual(status, 400)
        body = json.loads(payload)
        self.assertIn("retry_limit_exceeded", body["error"]["code"] or "")

    def test_retry_error_has_failure_code(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k7", request_data={"a": "r"})
        # First retry succeeds (attempt 1)
        status, _ = self._call(
            "POST", "/api/workflow-executions/retry",
            {"scope_id": "p1", "execution_type": "wf", "key": "k7", "max_attempts": 1},
        )
        self.assertEqual(status, 200)
        # Second retry exceeds limit -> 400 with failure_code
        status, payload = self._call(
            "POST", "/api/workflow-executions/retry",
            {"scope_id": "p1", "execution_type": "wf", "key": "k7", "max_attempts": 1},
        )
        self.assertEqual(status, 400)
        body = json.loads(payload)
        self.assertIn("failure_code", body["error"])
        self.assertIsNotNone(body["error"]["failure_code"])

    def test_recovery_changes_db_state(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k2", request_data={"a": "r"})
        with self.db.immediate_transaction() as c:
            c.execute(
                "UPDATE workflow_execution_keys SET status='in_progress' WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k2"),
            )
        with self.db.transaction() as c:
            r = c.execute(
                "SELECT status FROM workflow_execution_keys WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k2"),
            ).fetchone()
            self.assertEqual(r[0], "in_progress")
        status, _ = self._call("POST", "/api/workflow-executions/recover", {"timeout_seconds": 0})
        self.assertEqual(status, 200)
        with self.db.transaction() as c:
            r = c.execute(
                "SELECT status FROM workflow_execution_keys WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k2"),
            ).fetchone()
            self.assertEqual(r[0], "abandoned")

    def test_reconcile_changes_db_state(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k3", request_data={"a": "r"})
        with self.db.immediate_transaction() as c:
            c.execute(
                "UPDATE workflow_execution_keys SET status='needs_reconcile' WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k3"),
            )
        with self.db.transaction() as c:
            r = c.execute(
                "SELECT status FROM workflow_execution_keys WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k3"),
            ).fetchone()
            self.assertEqual(r[0], "needs_reconcile")
        status, _ = self._call(
            "POST", "/api/workflow-executions/reconcile",
            {"scope_id": "p1", "execution_type": "wf", "key": "k3", "outcome": "success", "reconciled_by": "admin"},
        )
        self.assertEqual(status, 200)
        with self.db.transaction() as c:
            r = c.execute(
                "SELECT status FROM workflow_execution_keys WHERE scope_id=? AND execution_type=? AND key=?",
                ("p1", "wf", "k3"),
            ).fetchone()
            self.assertEqual(r[0], "reconciled")

    def test_retry_changes_db_count(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k7", request_data={"a": "r"})
        for i in range(1, 4):
            status, _ = self._call(
                "POST", "/api/workflow-executions/retry",
                {"scope_id": "p1", "execution_type": "wf", "key": "k7", "max_attempts": 3},
            )
            self.assertEqual(status, 200)
        self.assertEqual(get_retry_count(self.db, scope_id="p1", execution_type="wf", key="k7"), 3)

    def test_no_token_returns_error(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k7", request_data={"a": "r"})
        for path, data in [
            ("/api/workflow-executions/reconcile", {"scope_id": "p1", "execution_type": "wf", "key": "k7", "outcome": "success"}),
            ("/api/workflow-executions/recover", {"timeout_seconds": 300}),
            ("/api/workflow-executions/retry", {"scope_id": "p1", "execution_type": "wf", "key": "k7", "max_attempts": 1}),
        ]:
            headers = {"Content-Type": "application/json"}
            body = json.dumps(data).encode()
            status, _, _ = self.api.dispatch("POST", path, headers=headers, body=body)
            self.assertIn(status, (401, 403), msg="path %s returned %s" % (path, status))


if __name__ == "__main__":
    unittest.main()
