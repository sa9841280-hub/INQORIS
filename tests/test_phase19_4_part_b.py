import json, os, tempfile, time, unittest
from chaosmind.collab.db import Database
from chaosmind.collab.workflow_execution import start_execution, recover_executions, reconcile_execution, retry_execution, get_retry_count, get_retry_records, ReconciliationError, RetryLimitExceeded
def _db():
    return Database(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
class TestRecovery(unittest.TestCase):
    def setUp(self): self.db = _db()
    def tearDown(self): self.db.close()
    def test_recovery_twice_gives_same_state(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k1", request_data={"a": "r"})
        self.assertEqual(recover_executions(self.db, timeout_seconds=0, now=time.time()+1), 1)
        self.assertEqual(recover_executions(self.db, timeout_seconds=0, now=time.time()+1), 0)
    def test_abandoned_execution_is_visible(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k2", request_data={"a": "r"})
        recover_executions(self.db, timeout_seconds=0, now=time.time()+1)
        with self.db.transaction() as c:
            r = c.execute("SELECT status, response_json FROM workflow_execution_keys WHERE scope_id=? AND execution_type=? AND key=?", ("p1", "wf", "k2")).fetchone()
            self.assertEqual(r["status"], "abandoned")
            m = json.loads(r["response_json"])
            self.assertIn("reason", m)
            self.assertIn("recovered_at", m)
class TestReconciliation(unittest.TestCase):
    def setUp(self): self.db = _db()
    def tearDown(self): self.db.close()
    def test_reconcile_execution(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k3", request_data={"a": "r"})
        with self.db.immediate_transaction() as c:
            c.execute("UPDATE workflow_execution_keys SET status='needs_reconcile' WHERE scope_id=? AND execution_type=? AND key=?", ("p1", "wf", "k3"))
        self.assertEqual(reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k3", outcome="success", reconciled_by="op1"), "reconciled")
    def test_reconcile_refuses_to_overwrite_final(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k4", request_data={"a": "r"})
        with self.db.immediate_transaction() as c:
            c.execute("UPDATE workflow_execution_keys SET status='completed' WHERE scope_id=? AND execution_type=? AND key=?", ("p1", "wf", "k4"))
        with self.assertRaises(ReconciliationError):
            reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k4", outcome="success", reconciled_by="op1")
    def test_reconcile_idempotent_same_outcome(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k5", request_data={"a": "r"})
        reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k5", outcome="success", reconciled_by="op1")
        self.assertEqual(reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k5", outcome="success", reconciled_by="op2"), "already_reconciled")
    def test_reconcile_refuses_different_outcome_after_reconciled(self):
        start_execution(self.db, scope_id="p1", execution_type="wf", idempotency_key="k6", request_data={"a": "r"})
        reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k6", outcome="success", reconciled_by="op1")
        with self.assertRaises(ReconciliationError):
            reconcile_execution(self.db, scope_id="p1", execution_type="wf", key="k6", outcome="failure", reconciled_by="op2")
class TestRetryLimits(unittest.TestCase):
    def setUp(self): self.db = _db()
    def tearDown(self): self.db.close()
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
if __name__ == "__main__":
    unittest.main()
