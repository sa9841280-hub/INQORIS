"""Phase 19.5.30 sealed-at-rest tests for MFA and trusted signer secrets (Round 54)."""
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest

from chaosmind.collab.auth import _ensure_mfa_tables, _totp_code_for_counter, TOTP_PERIOD_SECONDS
from chaosmind.collab.db import Database
from chaosmind.collab.extension_schema import ensure_extension_schema
from chaosmind.collab.extension_signatures import sign_manifest, verify_manifest_signature
from chaosmind.collab.security import (
    _stdlib_etm_decrypt,
    _stdlib_etm_encrypt,
    is_sealed_secret,
    unseal_secret,
)
from chaosmind.collab.service import PlatformService


def _totp_now(secret: str, ts: float) -> str:
    return _totp_code_for_counter(secret, int(ts // TOTP_PERIOD_SECONDS))


def _raw_sqlite_bytes(db_path: str) -> bytes:
    data = b""
    for candidate in (db_path, db_path + "-wal", db_path + "-shm"):
        if os.path.exists(candidate):
            with open(candidate, "rb") as fh:
                data += fh.read()
    return data


class SealedSecretsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-30-sealed-", ignore_cleanup_errors=True)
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

    def test_01_fresh_db_seals_mfa_and_hmac_signer_and_survives_restart(self):
        os.environ["INQORIS_SECRET_MASTER_KEY"] = "test-master-key-round-54-value"
        db_path = os.path.join(self.tmp.name, "platform.db")
        storage_dir = os.path.join(self.tmp.name, "uploads")
        svc = PlatformService(db_path=db_path, storage_dir=storage_dir)
        alice = svc.register("alice", "alice@example.com", "strong-pw-123")
        user_id = alice["user"]["id"]

        enroll = svc.mfa_enroll_start(user_id)
        totp_secret = enroll["secret"]
        now = svc._login_now()
        confirm = svc.mfa_enroll_confirm(user_id, _totp_now(totp_secret, now))
        self.assertTrue(confirm["mfa_enabled"])

        signer_secret = "super-unique-hmac-signer-secret-r54-9f2a"
        pub_key_hex = "a" * 64
        svc.add_trusted_signer(user_id, "hmac-k1", secret=signer_secret,
                               label="HMAC signer", key_type="hmac")
        svc.add_trusted_signer(user_id, "ed-k1", public_key=pub_key_hex,
                               label="Ed25519 pubkey", key_type="ed25519")

        mfa_row = svc.db.conn.execute(
            "SELECT secret FROM user_mfa WHERE user_id = ?", (user_id,)
        ).fetchone()
        self.assertTrue(is_sealed_secret(mfa_row["secret"]))
        self.assertTrue(mfa_row["secret"].startswith("enc:v1:default:"))
        self.assertNotEqual(mfa_row["secret"], totp_secret)

        signer_row = svc.db.conn.execute(
            "SELECT secret FROM extension_trusted_signers WHERE key_id = 'hmac-k1'"
        ).fetchone()
        self.assertTrue(is_sealed_secret(signer_row["secret"]))
        self.assertTrue(signer_row["secret"].startswith("enc:v1:default:"))
        self.assertNotEqual(signer_row["secret"], signer_secret)

        # Public keys are not secrets and remain unencrypted.
        ed_row = svc.db.conn.execute(
            "SELECT secret FROM extension_trusted_signers WHERE key_id = 'ed-k1'"
        ).fetchone()
        self.assertEqual(ed_row["secret"], pub_key_hex)

        svc.db.conn.execute("PRAGMA wal_checkpoint(FULL)")
        svc.close()

        # Raw SQLite file bytes contain neither plaintext secret.
        raw_bytes = _raw_sqlite_bytes(db_path)
        self.assertNotIn(totp_secret.encode("utf-8"), raw_bytes)
        self.assertNotIn(signer_secret.encode("utf-8"), raw_bytes)

        # Restart: TOTP login and HMAC manifest verification still work.
        svc2 = PlatformService(db_path=db_path, storage_dir=storage_dir)
        self.addCleanup(svc2.close)
        challenge_resp = svc2.login("alice", "strong-pw-123")
        self.assertTrue(challenge_resp["mfa_required"])
        verified = svc2.verify_mfa_challenge(
            challenge_resp["challenge"],
            _totp_now(totp_secret, svc2._login_now()),
        )
        self.assertTrue(verified["mfa_verified"])
        self.assertEqual(verified["mfa_method"], "totp")

        manifest = sign_manifest({"name": "demo", "version": "1.0.0"},
                                 secret=signer_secret, key_id="hmac-k1")
        ok, state, reason = verify_manifest_signature(
            manifest, svc2._trusted_keys_map())
        self.assertTrue(ok, reason)
        self.assertEqual(state, "signed-trusted", reason)

    def test_02_migration_upgrades_legacy_plaintext_rows_without_schema_bump(self):
        os.environ["INQORIS_SECRET_MASTER_KEY"] = "migration-master-key-r54"
        db_path = os.path.join(self.tmp.name, "legacy.db")
        db = Database(db_path)
        with db.transaction() as conn:
            conn.execute(
                "INSERT INTO users(id, username, email, display_name, bio, "
                "password_hash, password_salt, password_iterations, is_active, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("u1", "legacy", "legacy@example.com", "Legacy", "", "h", "s",
                 1, 1, "2020-01-01", "2020-01-01"),
            )
            _ensure_mfa_tables(conn)
            legacy_totp = "JBSWY3DPEHPK3PXPLEGACYR54"
            legacy_pending = "MFRGGZDFMZTWQ2LKPENDINGR54"
            conn.execute(
                "INSERT INTO user_mfa(user_id, secret, pending_secret, "
                "created_at, updated_at, activated_at) VALUES (?,?,?,?,?,?)",
                ("u1", legacy_totp, legacy_pending, 1.0, 1.0, 1.0),
            )
        ensure_extension_schema(db)
        legacy_signer = "legacy-plaintext-hmac-signer-r54"
        legacy_pub = "b" * 64
        with db.transaction() as conn:
            conn.execute(
                "INSERT INTO extension_trusted_signers(key_id, secret, label, "
                "created_at, revoked_at, key_type) VALUES (?,?,?,?,NULL,?)",
                ("legacy-h1", legacy_signer, "old", "2020-01-01", "hmac"),
            )
            conn.execute(
                "INSERT INTO extension_trusted_signers(key_id, secret, label, "
                "created_at, revoked_at, key_type) VALUES (?,?,?,?,NULL,?)",
                ("legacy-e1", legacy_pub, "pub", "2020-01-01", "ed25519"),
            )
        db.close()

        # Reopen triggers Database.migrate() -> seal_existing_plaintext_secrets.
        upgraded = Database(db_path)
        self.addCleanup(upgraded.close)
        self.assertEqual(upgraded.schema_version(), 32)
        upgraded.conn.execute("VACUUM")
        upgraded.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

        mfa = upgraded.conn.execute(
            "SELECT secret, pending_secret FROM user_mfa WHERE user_id = 'u1'"
        ).fetchone()
        self.assertTrue(is_sealed_secret(mfa["secret"]))
        self.assertTrue(is_sealed_secret(mfa["pending_secret"]))
        self.assertEqual(unseal_secret(mfa["secret"], upgraded), legacy_totp)
        self.assertEqual(unseal_secret(mfa["pending_secret"], upgraded), legacy_pending)

        hs = upgraded.conn.execute(
            "SELECT secret FROM extension_trusted_signers WHERE key_id = 'legacy-h1'"
        ).fetchone()
        self.assertTrue(is_sealed_secret(hs["secret"]))
        self.assertEqual(unseal_secret(hs["secret"], upgraded), legacy_signer)

        es = upgraded.conn.execute(
            "SELECT secret FROM extension_trusted_signers WHERE key_id = 'legacy-e1'"
        ).fetchone()
        self.assertEqual(es["secret"], legacy_pub)

        raw_bytes = _raw_sqlite_bytes(db_path)
        self.assertNotIn(legacy_totp.encode("utf-8"), raw_bytes)
        self.assertNotIn(legacy_pending.encode("utf-8"), raw_bytes)
        self.assertNotIn(legacy_signer.encode("utf-8"), raw_bytes)

    def test_03_local_key_file_fallback_seals_without_env_key(self):
        # No INQORIS_SECRET_MASTER_KEY set: still seals with .secret_master.key.
        db_path = os.path.join(self.tmp.name, "local_fallback.db")
        storage_dir = os.path.join(self.tmp.name, "local_uploads")
        svc = PlatformService(db_path=db_path, storage_dir=storage_dir)
        bob = svc.register("bob", "bob@example.com", "strong-pw-123")
        uid = bob["user"]["id"]
        enroll = svc.mfa_enroll_start(uid)
        totp_secret = enroll["secret"]
        svc.mfa_enroll_confirm(uid, _totp_now(totp_secret, svc._login_now()))
        signer_secret = "local-fallback-hmac-secret-r54"
        svc.add_trusted_signer(uid, "lk1", secret=signer_secret, key_type="hmac")
        svc.db.conn.execute("PRAGMA wal_checkpoint(FULL)")
        svc.close()

        raw_bytes = _raw_sqlite_bytes(db_path)
        self.assertNotIn(totp_secret.encode("utf-8"), raw_bytes)
        self.assertNotIn(signer_secret.encode("utf-8"), raw_bytes)
        self.assertTrue(os.path.exists(
            os.path.join(self.tmp.name, ".secret_master.key")))

        svc2 = PlatformService(db_path=db_path, storage_dir=storage_dir)
        self.addCleanup(svc2.close)
        ch = svc2.login("bob", "strong-pw-123")
        res = svc2.verify_mfa_challenge(
            ch["challenge"], _totp_now(totp_secret, svc2._login_now()))
        self.assertTrue(res["mfa_verified"])
        self.assertEqual(svc2._trusted_keys_map()["lk1"], signer_secret)

    def test_04_stdlib_etm_fallback_roundtrip_and_tamper_rejection(self):
        key = b"unit-test-stdlib-key-material"
        token = _stdlib_etm_encrypt(key, "secret-value-round-54")
        self.assertNotIn("secret-value-round-54", token)
        self.assertEqual(_stdlib_etm_decrypt(key, token), "secret-value-round-54")
        tampered = ("A" if token[0] != "A" else "B") + token[1:]
        with self.assertRaises(ValueError):
            _stdlib_etm_decrypt(key, tampered)


if __name__ == "__main__":
    unittest.main()
