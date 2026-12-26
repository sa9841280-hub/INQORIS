"""Phase 19.5.21 per-account failed-login lockout tests.

Real SQLite database and real PlatformAPI dispatch. No sleeps, no mocks of
password hashing.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_21_login_lockout -v
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.auth import (
    AUTH_LOGGER,
    DEFAULT_LOGIN_LOCKOUT_SECONDS,
    DEFAULT_LOGIN_MAX_FAILURES,
    _lockout_key,
)
from chaosmind.collab.errors import PlatformError, UnauthorizedError
from chaosmind.collab.service import PlatformService


def _post_login(api: PlatformAPI, identifier: str, password: str):
    body = json.dumps({"identifier": identifier, "password": password}).encode("utf-8")
    status, _headers, payload = api.dispatch(
        "POST",
        "/api/v1/auth/login",
        headers={"Content-Type": "application/json"},
        body=body,
    )
    return status, json.loads(payload)


class _CaptureHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


class LoginLockoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-21-lock-", ignore_cleanup_errors=True
        )
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.clock = [1_700_000_000.0]
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        self.svc._login_clock = lambda: self.clock[0]
        self.addCleanup(self.svc.close)
        self.api = PlatformAPI(self.svc)
        self.alice = self.svc.register("alice", "alice@example.com", "correct-pw-1")
        self.bob = self.svc.register("bob", "bob@example.com", "correct-pw-2")

    def _restore_env(self, key: str, old):
        if old is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = old

    def test_01_correct_login_succeeds_first_attempt(self):
        status, data = _post_login(self.api, "alice", "correct-pw-1")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("token"))

    def test_02_lock_after_max_failures_persists_across_restart(self):
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES):
            st, body = _post_login(self.api, "alice", "wrong-password")
            self.assertEqual(st, 401)
            self.assertEqual(body["error"]["code"], "unauthorized")

        # Even the correct password is refused with 429 while locked.
        st, body = _post_login(self.api, "alice", "correct-pw-1")
        self.assertEqual(st, 429)
        self.assertEqual(body["error"]["code"], "rate_limited")
        msg = body["error"]["message"].lower()
        self.assertNotIn("alice", msg)
        self.assertNotIn("exist", msg)

        # Survives reopening a fresh service on the same SQLite database.
        reopened = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        reopened._login_clock = lambda: self.clock[0]
        try:
            with self.assertRaises(PlatformError) as ctx:
                reopened.login("alice", "correct-pw-1")
            self.assertEqual(ctx.exception.status, 429)
            self.assertEqual(ctx.exception.code, "rate_limited")
        finally:
            reopened.close()

    def test_03_success_before_limit_clears_counter(self):
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES - 1):
            with self.assertRaises(UnauthorizedError):
                self.svc.login("alice", "wrong-password")
        # Valid login resets failure count.
        res = self.svc.login("alice", "correct-pw-1")
        self.assertTrue(res.get("token"))
        # Another (max - 1) failures still do not lock the account.
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES - 1):
            with self.assertRaises(UnauthorizedError):
                self.svc.login("alice", "wrong-password")
        res2 = self.svc.login("alice", "correct-pw-1")
        self.assertTrue(res2.get("token"))

    def test_04_lock_expires_after_lockout_period_without_sleep(self):
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES):
            with self.assertRaises(UnauthorizedError):
                self.svc.login("alice", "wrong-password")
        with self.assertRaises(PlatformError) as ctx:
            self.svc.login("alice", "correct-pw-1")
        self.assertEqual(ctx.exception.status, 429)

        # Advance fake clock past lockout window.
        self.clock[0] += DEFAULT_LOGIN_LOCKOUT_SECONDS + 1.0
        res = self.svc.login("alice", "correct-pw-1")
        self.assertTrue(res.get("token"))

    def test_05_two_accounts_are_isolated(self):
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES):
            st, _body = _post_login(self.api, "alice", "wrong-password")
            self.assertEqual(st, 401)
        st_alice, _ = _post_login(self.api, "alice", "correct-pw-1")
        self.assertEqual(st_alice, 429)
        st_bob, body_bob = _post_login(self.api, "bob", "correct-pw-2")
        self.assertEqual(st_bob, 200)
        self.assertTrue(body_bob.get("token"))

    def test_06_unknown_account_matches_locked_response(self):
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES):
            st, body = _post_login(self.api, "no_such_user", "wrong-password")
            self.assertEqual(st, 401)
            self.assertEqual(body["error"]["code"], "unauthorized")
        st_unknown, body_unknown = _post_login(self.api, "no_such_user", "wrong-password")
        self.assertEqual(st_unknown, 429)
        self.assertEqual(body_unknown["error"]["code"], "rate_limited")

        for _ in range(DEFAULT_LOGIN_MAX_FAILURES):
            _post_login(self.api, "alice", "wrong-password")
        st_real, body_real = _post_login(self.api, "alice", "wrong-password")
        self.assertEqual(st_real, 429)
        self.assertEqual(body_real["error"]["code"], body_unknown["error"]["code"])
        self.assertEqual(body_real["error"]["message"], body_unknown["error"]["message"])

    def test_07_lock_table_prunes_and_caps_max_records(self):
        old_cap = os.environ.get("CHAOSMIND_LOGIN_MAX_LOCK_RECORDS")
        os.environ["CHAOSMIND_LOGIN_MAX_LOCK_RECORDS"] = "3"
        self.addCleanup(self._restore_env, "CHAOSMIND_LOGIN_MAX_LOCK_RECORDS", old_cap)
        for i in range(10):
            self.clock[0] += 1.0
            with self.assertRaises(UnauthorizedError):
                self.svc.login("ghost_%d" % i, "wrong-password")
        count = self.svc.db.conn.execute(
            "SELECT COUNT(*) FROM login_attempts"
        ).fetchone()[0]
        self.assertLessEqual(count, 3)

    def test_08_clock_skew_resets_lock_and_logs_warning(self):
        handler = _CaptureHandler()
        old_level = AUTH_LOGGER.level
        AUTH_LOGGER.setLevel(logging.WARNING)
        AUTH_LOGGER.addHandler(handler)
        self.addCleanup(AUTH_LOGGER.removeHandler, handler)
        self.addCleanup(AUTH_LOGGER.setLevel, old_level)

        key = _lockout_key(self.alice["user"]["id"], "alice")
        with self.svc.db.transaction() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS login_attempts ("
                "account_key TEXT PRIMARY KEY, failed_count INTEGER NOT NULL DEFAULT 0, "
                "locked_until REAL, updated_at REAL NOT NULL)"
            )
            conn.execute(
                "INSERT OR REPLACE INTO login_attempts VALUES (?, ?, ?, ?)",
                (key, 5, self.clock[0] + 86_400.0, self.clock[0]),
            )
        res = self.svc.login("alice", "correct-pw-1")
        self.assertTrue(res.get("token"))
        self.assertTrue(any("clock skew" in m.lower() for m in handler.messages))

    def test_09_clear_login_lockout_operator_helper(self):
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES):
            with self.assertRaises(UnauthorizedError):
                self.svc.login("alice", "wrong-password")
        with self.assertRaises(PlatformError) as ctx:
            self.svc.login("alice", "correct-pw-1")
        self.assertEqual(ctx.exception.status, 429)
        removed = self.svc.clear_login_lockout("alice")
        self.assertGreaterEqual(removed, 1)
        res = self.svc.login("alice", "correct-pw-1")
        self.assertTrue(res.get("token"))


if __name__ == "__main__":
    unittest.main()
