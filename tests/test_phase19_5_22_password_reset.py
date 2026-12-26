"""Phase 19.5.22 operator-issued single-use password reset tests.

Real SQLite database, real PlatformService and real PlatformAPI dispatch.
No sleeps; time is driven by an injected login clock.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_22_password_reset -v
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.auth import (
    DEFAULT_LOGIN_MAX_FAILURES,
    DEFAULT_PASSWORD_RESET_TTL_SECONDS,
    PASSWORD_RESET_TOKEN_BYTES,
    RESET_TOKEN_ERROR_MESSAGE,
    _lockout_key,
)
from chaosmind.collab.errors import (
    PlatformError,
    UnauthorizedError,
    ValidationError,
)
from chaosmind.collab.security import hash_token
from chaosmind.collab.service import PlatformService


def _post(api: PlatformAPI, path: str, body: dict):
    raw = json.dumps(body).encode("utf-8")
    status, _headers, payload = api.dispatch(
        "POST",
        path,
        headers={"Content-Type": "application/json"},
        body=raw,
    )
    return status, json.loads(payload)


class PasswordResetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-22-reset-", ignore_cleanup_errors=True
        )
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.clock = [1_700_000_000.0]
        self.svc = PlatformService(
            db_path=self.db_path, storage_dir=self.storage_dir
        )
        self.svc._login_clock = lambda: self.clock[0]
        self.addCleanup(self.svc.close)
        self.api = PlatformAPI(self.svc)
        self.alice = self.svc.register(
            "alice", "alice@example.com", "old-password-1"
        )

    def test_01_valid_token_resets_password_and_revokes_sessions(self):
        issued = self.svc.issue_password_reset_token("alice")
        token = issued["token"]
        self.assertGreaterEqual(len(token), PASSWORD_RESET_TOKEN_BYTES)
        # Stored only as a hash, never as the raw token.
        row = self.svc.db.conn.execute(
            "SELECT token_hash, used_at FROM password_reset_tokens"
        ).fetchone()
        self.assertEqual(row["token_hash"], hash_token(token))
        self.assertNotEqual(row["token_hash"], token)
        self.assertIsNone(row["used_at"])

        status, payload = _post(
            self.api,
            "/api/v1/auth/reset-password",
            {"token": token, "new_password": "new-password-2"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["password_reset"])
        self.assertGreaterEqual(payload["sessions_revoked"], 1)

        # Old password fails, new password works.
        with self.assertRaises(UnauthorizedError):
            self.svc.login("alice", "old-password-1")
        res = self.svc.login("alice", "new-password-2")
        self.assertTrue(res.get("token"))

        # Existing session token from registration was revoked.
        with self.assertRaises(UnauthorizedError):
            self.svc.authenticate(self.alice["token"])

    def test_02_used_token_is_refused(self):
        token = self.svc.issue_password_reset_token("alice")["token"]
        self.svc.reset_password(token, "new-password-2")
        with self.assertRaises(ValidationError) as ctx:
            self.svc.reset_password(token, "another-password-3")
        self.assertEqual(ctx.exception.message, RESET_TOKEN_ERROR_MESSAGE)
        # Password stayed at the first reset value.
        self.assertTrue(self.svc.login("alice", "new-password-2").get("token"))

    def test_03_expired_token_is_refused_without_sleep(self):
        token = self.svc.issue_password_reset_token("alice")["token"]
        self.clock[0] += DEFAULT_PASSWORD_RESET_TTL_SECONDS + 1.0
        with self.assertRaises(ValidationError) as ctx:
            self.svc.reset_password(token, "new-password-2")
        self.assertEqual(ctx.exception.message, RESET_TOKEN_ERROR_MESSAGE)
        # Old password still works because reset did not apply.
        self.assertTrue(self.svc.login("alice", "old-password-1").get("token"))

    def test_04_bad_used_and_expired_tokens_give_same_error(self):
        bad_err = None
        try:
            self.svc.reset_password("not-a-real-token", "new-password-2")
        except ValidationError as exc:
            bad_err = exc
        self.assertIsNotNone(bad_err)

        used_token = self.svc.issue_password_reset_token("alice")["token"]
        self.svc.reset_password(used_token, "new-password-2")
        used_err = None
        try:
            self.svc.reset_password(used_token, "another-password-3")
        except ValidationError as exc:
            used_err = exc
        self.assertIsNotNone(used_err)

        expired_token = self.svc.issue_password_reset_token("alice")["token"]
        self.clock[0] += DEFAULT_PASSWORD_RESET_TTL_SECONDS + 1.0
        expired_err = None
        try:
            self.svc.reset_password(expired_token, "another-password-3")
        except ValidationError as exc:
            expired_err = exc
        self.assertIsNotNone(expired_err)

        for err in (used_err, expired_err):
            self.assertEqual(err.message, bad_err.message)
            self.assertEqual(err.code, bad_err.code)
            self.assertEqual(err.status, bad_err.status)

        # HTTP endpoint returns the same body for wrong and used tokens.
        st_wrong, body_wrong = _post(
            self.api,
            "/api/v1/auth/reset-password",
            {"token": "still-not-a-token", "new_password": "another-password-3"},
        )
        st_used, body_used = _post(
            self.api,
            "/api/v1/auth/reset-password",
            {"token": used_token, "new_password": "another-password-3"},
        )
        self.assertEqual(st_wrong, 400)
        self.assertEqual(st_used, 400)
        self.assertEqual(body_wrong, body_used)

    def test_05_reset_clears_login_lockout(self):
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES):
            with self.assertRaises(UnauthorizedError):
                self.svc.login("alice", "wrong-password")
        with self.assertRaises(PlatformError) as ctx:
            self.svc.login("alice", "old-password-1")
        self.assertEqual(ctx.exception.status, 429)
        key = _lockout_key(self.alice["user"]["id"], "alice")
        self.assertIsNotNone(
            self.svc.db.conn.execute(
                "SELECT 1 FROM login_attempts WHERE account_key = ?", (key,)
            ).fetchone()
        )

        token = self.svc.issue_password_reset_token("alice")["token"]
        self.svc.reset_password(token, "new-password-2")
        self.assertIsNone(
            self.svc.db.conn.execute(
                "SELECT 1 FROM login_attempts WHERE account_key = ?", (key,)
            ).fetchone()
        )
        self.assertTrue(self.svc.login("alice", "new-password-2").get("token"))

    def test_06_weak_password_refused_and_token_not_consumed(self):
        token = self.svc.issue_password_reset_token("alice")["token"]
        with self.assertRaises(ValidationError):
            self.svc.reset_password(token, "short")
        row = self.svc.db.conn.execute(
            "SELECT used_at FROM password_reset_tokens"
        ).fetchone()
        self.assertIsNone(row["used_at"])
        # The same token still works with a valid password.
        self.svc.reset_password(token, "new-password-2")
        self.assertTrue(self.svc.login("alice", "new-password-2").get("token"))


if __name__ == "__main__":
    unittest.main()
