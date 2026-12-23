"""Phase 19.2 durable provider infrastructure tests."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from cryptography.fernet import Fernet

from chaosmind.collab.db import Database
from chaosmind.collab.provider_infra import (
    ConfigVersionStore,
    EncryptedSQLiteSecretStore,
    TenantQuotaManager,
    UnknownOutcomeStore,
    UsageLedger,
)


class Phase192Tests(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.key = Fernet.generate_key()

    def tearDown(self):
        self.db.close()

    def test_secret_rotation_and_revocation(self):
        store = EncryptedSQLiteSecretStore(self.db, master_key=self.key)
        store.put_secret("t1", "groq", "K", "secret1", actor="u")
        v2 = store.put_secret("t1", "groq", "K", "secret2", actor="u")
        self.assertEqual(store.get_secret("t1", "groq", "K"), "secret2")
        self.assertEqual(len(store.list_versions("t1", "groq", "K")), 2)
        store.revoke("t1", "groq", "K", version=v2)
        self.assertIsNone(store.get_secret("t1", "groq", "K"))
        # old version still revoked
        store.revoke("t1", "groq", "K")
        self.assertEqual(store.redact("leaked secret1", "t1", "groq"),
                         "leaked secret1")  # revoked not redacted (no active)

    def test_secret_tenant_isolation(self):
        store = EncryptedSQLiteSecretStore(self.db, master_key=self.key)
        store.put_secret("t1", "groq", "K", "secret-t1")
        store.put_secret("t2", "groq", "K", "secret-t2")
        self.assertEqual(store.get_secret("t1", "groq", "K"), "secret-t1")
        self.assertEqual(store.get_secret("t2", "groq", "K"), "secret-t2")
        self.assertIsNone(store.get_secret("t1", "other", "K"))

    def test_secret_not_plaintext_in_db(self):
        store = EncryptedSQLiteSecretStore(self.db, master_key=self.key)
        store.put_secret("t1", "groq", "K", "plaintext-secret")
        with self.db._lock:
            rows = self.db.conn.execute(
                "SELECT ciphertext FROM provider_secret_versions").fetchall()
        for row in rows:
            self.assertNotIn("plaintext-secret", row["ciphertext"])
            self.assertNotEqual(row["ciphertext"], "plaintext-secret")

    def test_restart_persistence(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            db1 = Database(path)
            store = EncryptedSQLiteSecretStore(db1, master_key=self.key)
            store.put_secret("t1", "groq", "K", "persisted-secret")
            ul = UsageLedger(db1)
            ul.reserve("t1", "groq", "m", "req1", 1, 5, 2, 0.001)
            db1.close()

            db2 = Database(path)
            store2 = EncryptedSQLiteSecretStore(db2, master_key=self.key)
            self.assertEqual(store2.get_secret("t1", "groq", "K"),
                             "persisted-secret")
            ul2 = UsageLedger(db2)
            self.assertIsNotNone(ul2.get("t1", "groq", "req1"))
            db2.close()
        finally:
            for suffix in ("", "-wal", "-shm"):
                try:
                    os.remove(path + suffix)
                except FileNotFoundError:
                    pass

    def test_concurrent_accounting(self):
        ledger = UsageLedger(self.db)
        errors = []

        def worker(i):
            try:
                ledger.reserve("t1", "groq", "m", "req-%d" % i, 1, 1, 1, 0.001)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(errors), 0)
        # all 20 distinct requests stored
        rows = self.db.conn.execute(
            "SELECT COUNT(*) AS c FROM provider_usage_ledger").fetchone()
        self.assertEqual(rows["c"], 20)

    def test_duplicate_reconciliation_idempotent(self):
        ledger = UsageLedger(self.db)
        ledger.reserve("t1", "groq", "m", "req1", 1, 5, 2, 0.001)
        ledger.reconcile("t1", "groq", "req1", 3, 1, 0.0005, True)
        ledger.reconcile("t1", "groq", "req1", 3, 1, 0.0005, True)
        entry = ledger.get("t1", "groq", "req1")
        self.assertEqual(entry["reservation_status"], "reconciled")
        self.assertEqual(entry["prompt_tokens"], 3)

    def test_unknown_outcome_recovery(self):
        uo = UnknownOutcomeStore(self.db)
        uo.persist("req9", "t1", "groq", "m", estimated_exposure_usd=0.01,
                   estimated_tokens=10, evidence={"attempt": 1})
        self.assertEqual(len(uo.list_unresolved("t1")), 1)
        uo.reconcile("req9", reconciliation_state="reconciled",
                     evidence={"resolved": True})
        self.assertEqual(len(uo.list_unresolved("t1")), 0)
        self.assertEqual(uo.get("req9")["reconciliation_state"], "reconciled")

    def test_rate_limit_enforcement(self):
        qm = TenantQuotaManager(self.db)
        self.assertTrue(qm.acquire_rate_limit("t1", "groq", 2))
        self.assertTrue(qm.acquire_rate_limit("t1", "groq", 2))
        self.assertFalse(qm.acquire_rate_limit("t1", "groq", 2))

    def test_concurrency_lease(self):
        qm = TenantQuotaManager(self.db)
        lease = qm.acquire_concurrency("t1", "groq", "k1", 1)
        self.assertIsNotNone(lease)
        self.assertIsNone(qm.acquire_concurrency("t1", "groq", "k2", 1))
        qm.release_concurrency(lease)
        self.assertIsNotNone(qm.acquire_concurrency("t1", "groq", "k3", 1))

    def test_tenant_isolation_ledger(self):
        ledger = UsageLedger(self.db)
        ledger.reserve("t1", "groq", "m", "req1", 1, 5, 2, 0.001)
        ledger.reserve("t2", "groq", "m", "req1", 1, 7, 3, 0.002)
        self.assertIsNotNone(ledger.get("t1", "groq", "req1"))
        self.assertIsNotNone(ledger.get("t2", "groq", "req1"))
        self.assertEqual(ledger.sum_tokens("t1", "groq"), 7)
        self.assertEqual(ledger.sum_tokens("t2", "groq"), 10)

    def test_pricing_version_consistency(self):
        cv = ConfigVersionStore(self.db)
        v1 = cv.save_pricing("openai/gpt-oss-20b", 0.10, 0.30)
        v2 = cv.save_pricing("openai/gpt-oss-20b", 0.20, 0.40)
        self.assertEqual(cv.get_pricing("openai/gpt-oss-20b", v1)["input_usd_per_1m"],
                         0.10)
        self.assertEqual(cv.get_pricing("openai/gpt-oss-20b")["version"], v2)

    def test_config_versioning(self):
        cv = ConfigVersionStore(self.db)
        cv.save_config("groq", {"a": 1})
        v2 = cv.save_config("groq", {"a": 2})
        self.assertEqual(cv.get_latest_config("groq")["version"], v2)
        self.assertEqual(cv.get_latest_config("groq")["payload"]["a"], 2)

    def test_budget_policy_versioning(self):
        cv = ConfigVersionStore(self.db)
        v1 = cv.save_budget_policy("t1", "groq", 1.0, 1000)
        v2 = cv.save_budget_policy("t1", "groq", 2.0, 2000)
        self.assertEqual(cv.get_budget_policy("t1", "groq")["version"], v2)
        self.assertEqual(cv.get_budget_policy("t1", "groq", v1)["max_cost_usd"], 1.0)

    def test_credential_leakage_in_traces(self):
        # ensure traces do not require secrets; redaction helper works
        store = EncryptedSQLiteSecretStore(self.db, master_key=self.key)
        store.put_secret("t1", "groq", "API_KEY", "super-secret")
        redacted = store.redact("error: super-secret leaked", "t1", "groq")
        self.assertNotIn("super-secret", redacted)
        self.assertIn("[REDACTED]", redacted)

    def test_ledger_integrity_unknown_usage(self):
        ledger = UsageLedger(self.db)
        ledger.reserve("t1", "groq", "m", "requ", 1, 5, 2, 0.001,
                       usage_known=False)
        entry = ledger.get("t1", "groq", "requ")
        self.assertEqual(entry["usage_known"], 0)


if __name__ == "__main__":
    unittest.main()
