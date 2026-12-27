"""Phase 19.5.36 secret rotation tests (Round 80)."""
from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.auth import _ensure_mfa_tables
from chaosmind.collab.db import Database
from chaosmind.collab.security import (
    is_sealed_secret,
    rotate_sealed_secrets,
    seal_secret,
    unseal_secret,
)


class SecretRotationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-36-rotate-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self._saved_env = {
            k: os.environ.get(k)
            for k in ("INQORIS_SECRET_MASTER_KEY", "INQORIS_SECRET_KEY_V1")
        }
        self.addCleanup(self._restore_env)
        for k in self._saved_env:
            os.environ.pop(k, None)

    def _restore_env(self):
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _make_db(self, key_value):
        os.environ["INQORIS_SECRET_MASTER_KEY"] = key_value
        db_path = os.path.join(self.tmp.name, "rotate.db")
        db = Database(db_path)
        with db.transaction() as conn:
            _ensure_mfa_tables(conn)
            conn.execute(
                "INSERT INTO user_mfa(user_id, secret, pending_secret, "
                "created_at, updated_at, activated_at) VALUES (?,?,?,?,?,?)",
                ("u1", seal_secret("plaintext-rotate-value", db), None,
                 1.0, 1.0, None),
            )
        return db, db_path

    def test_01_rotate_reseals_and_unseals_to_same_plaintext(self):
        db, _ = self._make_db("rotate-key-a")
        self.addCleanup(db.close)
        before = db.conn.execute(
            "SELECT secret FROM user_mfa WHERE user_id = 'u1'").fetchone()["secret"]
        result = rotate_sealed_secrets(db, dry_run=False)
        self.assertEqual(result, {"read": 1, "resealed": 1, "failed": 0})
        after = db.conn.execute(
            "SELECT secret FROM user_mfa WHERE user_id = 'u1'").fetchone()["secret"]
        self.assertTrue(is_sealed_secret(after))
        self.assertNotEqual(before, after)
        self.assertEqual(unseal_secret(after, db), "plaintext-rotate-value")

    def test_02_foreign_key_value_is_failed_and_unchanged(self):
        db, _ = self._make_db("rotate-key-a")
        self.addCleanup(db.close)
        before = db.conn.execute(
            "SELECT secret FROM user_mfa WHERE user_id = 'u1'").fetchone()["secret"]
        os.environ["INQORIS_SECRET_MASTER_KEY"] = "rotate-key-b"
        result = rotate_sealed_secrets(db, dry_run=False)
        self.assertEqual(result, {"read": 1, "resealed": 0, "failed": 1})
        after = db.conn.execute(
            "SELECT secret FROM user_mfa WHERE user_id = 'u1'").fetchone()["secret"]
        self.assertEqual(before, after)
        os.environ["INQORIS_SECRET_MASTER_KEY"] = "rotate-key-a"
        self.assertEqual(unseal_secret(after, db), "plaintext-rotate-value")

    def test_03_dry_run_writes_nothing(self):
        db, _ = self._make_db("rotate-key-a")
        self.addCleanup(db.close)
        before = db.conn.execute(
            "SELECT secret FROM user_mfa WHERE user_id = 'u1'").fetchone()["secret"]
        result = rotate_sealed_secrets(db, dry_run=True)
        self.assertEqual(result, {"read": 1, "resealed": 1, "failed": 0})
        after = db.conn.execute(
            "SELECT secret FROM user_mfa WHERE user_id = 'u1'").fetchone()["secret"]
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
