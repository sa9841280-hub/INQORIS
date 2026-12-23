"""Phase 18 operational readiness tests."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.app_config import AppConfig, ConfigurationError
from chaosmind.collab.backup import backup_sqlite, restore_sqlite, BackupError
from chaosmind.collab.service import PlatformService


class BackupTests(unittest.TestCase):
    def test_backup_and_restore_verified(self):
        tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(tmp.name, "platform.db")
        backup_path = os.path.join(tmp.name, "platform.db.bak")
        svc = PlatformService(db_path=db_path, storage_dir=os.path.join(tmp.name, "uploads"))
        svc.close()
        backup_sqlite(db_path, backup_path)
        restored_path = os.path.join(tmp.name, "restored.db")
        restore_sqlite(backup_path, restored_path)
        # verify integrity
        import sqlite3
        conn = sqlite3.connect(restored_path)
        self.assertEqual("ok", conn.execute("PRAGMA integrity_check").fetchone()[0])
        conn.close()
        # reopen service on restored db works
        svc2 = PlatformService(db_path=restored_path, storage_dir=os.path.join(tmp.name, "uploads2"))
        self.assertTrue(svc2.db.schema_version() >= 1)
        svc2.close()
        tmp.cleanup()

    def test_restore_rejects_corrupt_backup(self):
        tmp = tempfile.TemporaryDirectory()
        corrupt = os.path.join(tmp.name, "corrupt.db")
        with open(corrupt, "wb") as fh:
            fh.write(b"not a database")
        target = os.path.join(tmp.name, "target.db")
        with self.assertRaises(BackupError):
            restore_sqlite(corrupt, target)
        tmp.cleanup()


class ConfigTests(unittest.TestCase):
    def test_production_requires_secret(self):
        os.environ["INQORIS_ENV"] = "production"
        try:
            cfg = AppConfig.from_env()
            with self.assertRaises(ConfigurationError):
                cfg.validate()
        finally:
            os.environ.pop("INQORIS_ENV", None)

    def test_production_with_secret_passes(self):
        os.environ["INQORIS_ENV"] = "production"
        os.environ["INQORIS_SECRET_KEY"] = "x" * 40
        try:
            cfg = AppConfig.from_env()
            warnings = cfg.validate()
            self.assertIsInstance(warnings, list)
        finally:
            os.environ.pop("INQORIS_ENV", None)
            os.environ.pop("INQORIS_SECRET_KEY", None)

    def test_safe_diagnostics_does_not_leak_secret(self):
        os.environ["INQORIS_SECRET_KEY"] = "super-secret-value"
        try:
            cfg = AppConfig.from_env()
            diag = cfg.safe_diagnostics()
            self.assertNotIn("super-secret-value", str(diag))
            self.assertTrue(diag["secret_configured"])
        finally:
            os.environ.pop("INQORIS_SECRET_KEY", None)


if __name__ == "__main__":
    unittest.main()
