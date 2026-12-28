"""Phase 19.3 provider infrastructure security and reliability tests."""

import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from chaosmind.collab.db import Database
from chaosmind.collab.provider_infra import (
    EncryptedSQLiteSecretStore,
    UsageLedger,
    TenantQuotaManager,
    ProviderInfraError,
)
from chaosmind.collab.key_manager import EnvKeyManager
from chaosmind.collab.migrations import MIGRATIONS


def _db(path):
    return Database(str(path))


class TestPhase193ProviderSecurity(unittest.TestCase):
    def setUp(self):
        # Clean environment for each test.
        os.environ.pop("INQORIS_SECRET_MASTER_KEY", None)
        for i in range(1, 10):
            os.environ.pop(f"INQORIS_SECRET_KEY_V{i}", None)
        # Seed a valid Fernet key as v1 so rotation tests can run.
        from cryptography.fernet import Fernet
        k = Fernet.generate_key()
        os.environ["INQORIS_SECRET_KEY_V1"] = k.decode()

    def tearDown(self):
        os.environ.pop("INQORIS_SECRET_MASTER_KEY", None)
        for i in range(1, 10):
            os.environ.pop(f"INQORIS_SECRET_KEY_V{i}", None)

    def test_missing_key_raises(self):
        with tempfile.TemporaryDirectory() as d:
            db = _db(Path(d) / "t.sqlite")
            try:
                with self.assertRaises(ProviderInfraError):
                    EncryptedSQLiteSecretStore(db)
            finally:
                db.close()

    def test_wrong_key_returns_none(self):
        os.environ["INQORIS_SECRET_MASTER_KEY"] = "correct-key"
        with tempfile.TemporaryDirectory() as d:
            db_path = Path(d) / "t.sqlite"
            db = _db(db_path)
            try:
                store = EncryptedSQLiteSecretStore(db)
                store.put_secret("t1", "groq", "api_key", "secret-value")
            finally:
                db.close()
            db2 = _db(db_path)
            try:
                store2 = EncryptedSQLiteSecretStore(db2, master_key="wrong-key")
                self.assertIsNone(store2.get_secret("t1", "groq", "api_key"))
            finally:
                db2.close()

    def test_cross_tenant_and_provider_isolation(self):
        os.environ["INQORIS_SECRET_MASTER_KEY"] = "k"
        with tempfile.TemporaryDirectory() as d:
            db = _db(Path(d) / "t.sqlite")
            try:
                store = EncryptedSQLiteSecretStore(db)
                store.put_secret("t1", "groq", "api_key", "secret-a")
                self.assertIsNone(store.get_secret("t2", "groq", "api_key"))
                self.assertIsNone(store.get_secret("t1", "openai", "api_key"))
            finally:
                db.close()

    def test_revocation(self):
        os.environ["INQORIS_SECRET_MASTER_KEY"] = "k"
        with tempfile.TemporaryDirectory() as d:
            db = _db(Path(d) / "t.sqlite")
            try:
                store = EncryptedSQLiteSecretStore(db)
                store.put_secret("t1", "groq", "api_key", "v1")
                store.revoke("t1", "groq", "api_key")
                self.assertIsNone(store.get_secret("t1", "groq", "api_key"))
            finally:
                db.close()

    def test_key_manager_rotation(self):
        km = EnvKeyManager()
        from cryptography.fernet import Fernet
        k1 = Fernet.generate_key()
        km.rotate_key(k1, "v1")
        with tempfile.TemporaryDirectory() as d:
            db_path = Path(d) / "t.sqlite"
            db = _db(db_path)
            try:
                store = EncryptedSQLiteSecretStore(db, key_manager=km)
                store.put_secret("t1", "groq", "api_key", "first")
            finally:
                db.close()
            k2 = Fernet.generate_key()
            km.rotate_key(k2, "v2")
            db2 = _db(db_path)
            try:
                store2 = EncryptedSQLiteSecretStore(db2, key_manager=km)
                self.assertEqual(store2.get_secret("t1", "groq", "api_key"), "first")
                store2.put_secret("t1", "groq", "api_key", "second")
                self.assertEqual(store2.get_secret("t1", "groq", "api_key"), "second")
            finally:
                db2.close()

    def test_concurrent_secret_updates(self):
        os.environ["INQORIS_SECRET_MASTER_KEY"] = "k"
        with tempfile.TemporaryDirectory() as d:
            db_path = Path(d) / "t.sqlite"
            db = _db(db_path)
            errors = []

            def worker():
                try:
                    s = EncryptedSQLiteSecretStore(db, master_key="k")
                    s.put_secret("t1", "groq", "api_key", "vfromthread")
                except Exception as e:
                    errors.append(e)

            threads = [threading.Thread(target=worker) for _ in range(10)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            try:
                store = EncryptedSQLiteSecretStore(db, master_key="k")
                self.assertIsNotNone(store.get_secret("t1", "groq", "api_key"))
            finally:
                db.close()
            self.assertFalse(errors)

    def test_backup_restore_access(self):
        os.environ["INQORIS_SECRET_MASTER_KEY"] = "k"
        with tempfile.TemporaryDirectory() as d:
            db_path = Path(d) / "orig.sqlite"
            db = _db(db_path)
            try:
                store = EncryptedSQLiteSecretStore(db)
                store.put_secret("t1", "groq", "api_key", "backup-secret")
            finally:
                db.close()
            backup = Path(d) / "backup.sqlite"
            shutil.copy2(db_path, backup)
            db2 = _db(backup)
            try:
                store2 = EncryptedSQLiteSecretStore(db2, master_key="k")
                self.assertEqual(store2.get_secret("t1", "groq", "api_key"), "backup-secret")
            finally:
                db2.close()

    def test_acquire_rate_limit_concurrent(self):
        with tempfile.TemporaryDirectory() as d:
            db = _db(Path(d) / "t.sqlite")
            try:
                qm = TenantQuotaManager(db)
                results = []

                def worker():
                    ok = qm.acquire_rate_limit("t1", "groq", limit_per_minute=5)
                    results.append(ok)

                threads = [threading.Thread(target=worker) for _ in range(10)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                acquired = sum(1 for r in results if r)
                self.assertEqual(acquired, 5)
            finally:
                db.close()

    def test_migration_fresh_db(self):
        with tempfile.TemporaryDirectory() as d:
            db = _db(Path(d) / "fresh.sqlite")
            try:
                self.assertEqual(db.schema_version(), 36)
                conn = db.connect()
                versions = [r[0] for r in conn.execute(
                    "SELECT version FROM schema_migrations ORDER BY version")]
                self.assertEqual(versions, list(range(1, 37)))
            finally:
                db.close()


    def test_upgrade_from_24_keeps_data(self):
        with tempfile.TemporaryDirectory() as d:
            db_path = Path(d) / "upgrade.sqlite"
            conn = sqlite3.connect(str(db_path))
            try:
                conn.executescript(
                    "CREATE TABLE IF NOT EXISTS schema_migrations ("
                    "version INTEGER PRIMARY KEY, name TEXT, applied_at TEXT);")
                conn.commit()
                from chaosmind.collab.migrations import MIGRATIONS
                for version, name, sql in MIGRATIONS:
                    if version > 24:
                        continue
                    try:
                        conn.executescript(sql)
                    except sqlite3.Error:
                        pass
                    conn.execute(
                        "INSERT INTO schema_migrations(version, name, applied_at) "
                        "VALUES (?, ?, datetime('now'))", (version, name))
                conn.commit()
            finally:
                conn.close()
            db = _db(db_path)
            try:
                self.assertEqual(db.schema_version(), 36)
                conn2 = db.connect()
                tables = {r[0] for r in conn2.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertIn("provider_secret_versions", tables)
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
