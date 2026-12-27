"""Phase 19.5.26 TOTP two-factor authentication tests (Round 38).

Uses real SQLite, real PlatformService and real PlatformAPI dispatch. No
sleeps; the injected login clock controls TOTP and challenge time.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_26_mfa_totp -v
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.auth import (
    DEFAULT_LOGIN_MAX_FAILURES,
    DEFAULT_MFA_CHALLENGE_MAX_ATTEMPTS,
    MFA_CHALLENGE_ERROR_MESSAGE,
    MFA_INVALID_CODE_MESSAGE,
    MFA_RECOVERY_CODE_COUNT,
    totp_code,
    verify_totp,
)
from chaosmind.collab.errors import UnauthorizedError
from chaosmind.collab.security import is_sealed_secret, unseal_secret
from chaosmind.collab.service import PlatformService


RFC_SECRET = base64.b32encode(b"12345678901234567890").decode("ascii")


def _call(api: PlatformAPI, method: str, path: str, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _headers, payload = api.dispatch(
        method, path, headers=headers, body=raw)
    return status, json.loads(payload)


def _post(api: PlatformAPI, path: str, body=None, token=None):
    return _call(api, "POST", path, body or {}, token)


class MfaTotpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-26-mfa-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.clock = [1_700_000_000.0]
        self.svc = PlatformService(
            db_path=self.db_path, storage_dir=self.storage_dir)
        self.svc._login_clock = lambda: self.clock[0]
        self.addCleanup(self.svc.close)
        self.api = PlatformAPI(self.svc)
        self.alice = self.svc.register(
            "alice", "alice@example.com", "correct-pw-1")
        self.token = self.alice["token"]
        self.user_id = self.alice["user"]["id"]

    def _enroll(self):
        status, start = _post(
            self.api, "/api/v1/auth/mfa/enroll", {}, token=self.token)
        self.assertEqual(status, 200, start)
        secret = start["secret"]
        status, confirmed = _post(
            self.api, "/api/v1/auth/mfa/enroll/confirm",
            {"code": totp_code(secret, self.clock[0])}, token=self.token)
        self.assertEqual(status, 200, confirmed)
        return secret, confirmed["recovery_codes"]

    def _mfa_challenge(self):
        status, data = _post(
            self.api, "/api/v1/auth/login",
            {"identifier": "alice", "password": "correct-pw-1"})
        self.assertEqual(status, 200, data)
        self.assertTrue(data.get("mfa_required"))
        return data["challenge"], data

    def test_01_rfc6238_totp_vectors_and_drift_window(self):
        # RFC 6238 Appendix B test vectors (SHA-1 secret is ASCII
        # "12345678901234567890"; the RFC prints 8-digit codes). These
        # assertions use the same time steps with the 6-digit output, which
        # is the last 6 digits of each published 8-digit value:
        # T=59 -> 94287082 -> 287082; T=1111111109 -> 07081804 -> 081804;
        # T=1111111111 -> 14050471 -> 050471; T=1234567890 -> 89005924 ->
        # 005924; T=2000000000 -> 69279037 -> 279037; T=20000000000 ->
        # 65353130 -> 353130.
        vectors = [
            (59, "287082"),
            (1111111109, "081804"),
            (1111111111, "050471"),
            (1234567890, "005924"),
            (2000000000, "279037"),
            (20000000000, "353130"),
        ]
        for timestamp, expected in vectors:
            self.assertEqual(totp_code(RFC_SECRET, timestamp), expected)
            self.assertTrue(verify_totp(RFC_SECRET, expected, timestamp))

        # Accept one 30-second step either side; reject two steps away.
        base = 30 * 1000
        code = totp_code(RFC_SECRET, base)
        self.assertTrue(verify_totp(RFC_SECRET, code, base))
        self.assertTrue(verify_totp(RFC_SECRET, code, base - 30))
        self.assertTrue(verify_totp(RFC_SECRET, code, base + 30))
        self.assertFalse(verify_totp(RFC_SECRET, code, base - 60))
        self.assertFalse(verify_totp(RFC_SECRET, code, base + 60))
        self.assertFalse(verify_totp(RFC_SECRET, "12", base))
        # With no drift allowed, only the exact step is accepted.
        self.assertTrue(verify_totp(RFC_SECRET, code, base, drift_steps=0))
        self.assertFalse(verify_totp(RFC_SECRET, code, base + 30, drift_steps=0))

    def test_02_enroll_confirm_rejects_wrong_code_and_not_active(self):
        status, start = _post(
            self.api, "/api/v1/auth/mfa/enroll", {}, token=self.token)
        self.assertEqual(status, 200, start)
        self.assertTrue(start["otpauth_uri"].startswith("otpauth://totp/"))
        self.assertIn("secret=" + start["secret"], start["otpauth_uri"])
        self.assertIn("issuer=" + start.get("issuer", "INQORIS"),
                      start["otpauth_uri"])

        row = self.svc.db.conn.execute(
            "SELECT secret, pending_secret, activated_at FROM user_mfa "
            "WHERE user_id = ?", (self.user_id,)).fetchone()
        self.assertIsNone(row["secret"])
        self.assertTrue(is_sealed_secret(row["pending_secret"]))
        self.assertNotEqual(row["pending_secret"], start["secret"])
        self.assertEqual(unseal_secret(row["pending_secret"], self.svc.db),
                         start["secret"])
        self.assertIsNone(row["activated_at"])

        status, err = _post(
            self.api, "/api/v1/auth/mfa/enroll/confirm",
            {"code": "000000"}, token=self.token)
        self.assertEqual(status, 401)
        self.assertEqual(err["error"]["message"], MFA_INVALID_CODE_MESSAGE)
        row = self.svc.db.conn.execute(
            "SELECT secret, pending_secret, activated_at FROM user_mfa "
            "WHERE user_id = ?", (self.user_id,)).fetchone()
        self.assertIsNone(row["secret"])
        self.assertTrue(is_sealed_secret(row["pending_secret"]))
        self.assertNotEqual(row["pending_secret"], start["secret"])
        self.assertEqual(unseal_secret(row["pending_secret"], self.svc.db),
                         start["secret"])
        self.assertIsNone(row["activated_at"])
        count = self.svc.db.conn.execute(
            "SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id = ?",
            (self.user_id,)).fetchone()[0]
        self.assertEqual(count, 0)

        # MFA is not active: password login still returns a session token.
        status, login = _post(
            self.api, "/api/v1/auth/login",
            {"identifier": "alice", "password": "correct-pw-1"})
        self.assertEqual(status, 200, login)
        self.assertNotIn("mfa_required", login)
        self.assertTrue(login.get("token"))

    def test_03_enroll_confirm_activates_and_recovery_codes_work_once(self):
        secret, codes = self._enroll()
        self.assertEqual(len(codes), MFA_RECOVERY_CODE_COUNT)
        self.assertEqual(len(set(codes)), MFA_RECOVERY_CODE_COUNT)

        row = self.svc.db.conn.execute(
            "SELECT secret, pending_secret, activated_at FROM user_mfa "
            "WHERE user_id = ?", (self.user_id,)).fetchone()
        self.assertTrue(is_sealed_secret(row["secret"]))
        self.assertNotEqual(row["secret"], secret)
        self.assertEqual(unseal_secret(row["secret"], self.svc.db), secret)
        self.assertIsNone(row["pending_secret"])
        self.assertIsNotNone(row["activated_at"])
        # Recovery codes are stored only as SHA-256 hashes, never raw.
        stored = self.svc.db.conn.execute(
            "SELECT code_hash, used_at FROM mfa_recovery_codes "
            "WHERE user_id = ?", (self.user_id,)).fetchall()
        self.assertEqual(len(stored), MFA_RECOVERY_CODE_COUNT)
        stored_hashes = {r["code_hash"] for r in stored}
        for code in codes:
            normalized = code.upper().replace("-", "")
            expected_hash = hashlib.sha256(
                normalized.encode("utf-8")).hexdigest()
            self.assertIn(expected_hash, stored_hashes)
            self.assertNotIn(code, stored_hashes)
            self.assertNotIn(normalized, stored_hashes)

        # Each of the 10 recovery codes signs in exactly once.
        for index, code in enumerate(codes):
            challenge, response = self._mfa_challenge()
            self.assertNotIn("token", response)
            self.assertNotIn("session_id", response)
            status, result = _post(
                self.api, "/api/v1/auth/mfa/verify",
                {"challenge": challenge, "code": code})
            self.assertEqual(status, 200, (index, result))
            self.assertTrue(result.get("token"))
            self.assertTrue(result.get("mfa_verified"))
            self.assertEqual(result.get("mfa_method"), "recovery")
            used = self.svc.db.conn.execute(
                "SELECT used_at FROM mfa_recovery_codes "
                "WHERE user_id = ? AND code_hash = ?",
                (self.user_id, hashlib.sha256(
                    code.upper().replace("-", "").encode("utf-8")).hexdigest()),
            ).fetchone()
            self.assertIsNotNone(used["used_at"])

    def test_04_second_use_of_same_recovery_code_fails(self):
        _secret, codes = self._enroll()
        challenge, _ = self._mfa_challenge()
        status, result = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": challenge, "code": codes[0]})
        self.assertEqual(status, 200, result)

        challenge2, _ = self._mfa_challenge()
        status, err = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": challenge2, "code": codes[0]})
        self.assertEqual(status, 401)
        self.assertIn(
            err["error"]["message"],
            (MFA_INVALID_CODE_MESSAGE, MFA_CHALLENGE_ERROR_MESSAGE))
        # The failed reuse did not consume the challenge: another code works.
        status, result2 = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": challenge2, "code": codes[1]})
        self.assertEqual(status, 200, result2)
        self.assertTrue(result2.get("token"))

    def test_05_mfa_login_challenge_wrong_codes_and_invalidation(self):
        secret, _codes = self._enroll()
        sessions_before = self.svc.db.conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE user_id = ?",
            (self.user_id,)).fetchone()[0]

        challenge, response = self._mfa_challenge()
        self.assertTrue(response["mfa_required"])
        self.assertEqual(
            response.get("max_attempts"),
            DEFAULT_MFA_CHALLENGE_MAX_ATTEMPTS)
        self.assertNotIn("token", response)
        self.assertNotIn("session_id", response)
        self.assertNotIn("user", response)
        sessions_after = self.svc.db.conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE user_id = ?",
            (self.user_id,)).fetchone()[0]
        self.assertEqual(sessions_before, sessions_after)

        # A wrong code returns an error but keeps the challenge alive.
        status, err = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": challenge, "code": "000000"})
        self.assertEqual(status, 401)
        self.assertEqual(err["error"]["message"], MFA_INVALID_CODE_MESSAGE)
        row = self.svc.db.conn.execute(
            "SELECT failed_attempts, used_at FROM mfa_challenges "
            "WHERE token_hash IS NOT NULL AND user_id = ? "
            "ORDER BY created_at DESC LIMIT 1", (self.user_id,)).fetchone()
        self.assertEqual(row["failed_attempts"], 1)
        self.assertIsNone(row["used_at"])

        # Same challenge still succeeds with the right TOTP code.
        status, ok = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": challenge, "code": totp_code(secret, self.clock[0])})
        self.assertEqual(status, 200, ok)
        self.assertEqual(ok.get("mfa_method"), "totp")
        self.assertTrue(ok.get("token"))
        self.assertEqual(
            self.svc.db.conn.execute(
                "SELECT COUNT(*) FROM sessions WHERE user_id = ?",
                (self.user_id,)).fetchone()[0],
            sessions_after + 1)
        # Challenge is single-use.
        status, reuse = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": challenge, "code": totp_code(secret, self.clock[0])})
        self.assertEqual(status, 401)
        self.assertEqual(
            reuse["error"]["message"], MFA_CHALLENGE_ERROR_MESSAGE)

        # Too many wrong codes invalidate a fresh challenge.
        challenge2, _ = self._mfa_challenge()
        for _ in range(DEFAULT_MFA_CHALLENGE_MAX_ATTEMPTS):
            status, _err = _post(
                self.api, "/api/v1/auth/mfa/verify",
                {"challenge": challenge2, "code": "000000"})
            self.assertEqual(status, 401)
        status, err = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": challenge2, "code": totp_code(secret, self.clock[0])})
        self.assertEqual(status, 401)
        self.assertEqual(
            err["error"]["message"], MFA_CHALLENGE_ERROR_MESSAGE)

    def test_06_disable_mfa_needs_both_password_and_code(self):
        secret, _codes = self._enroll()
        status, err = _post(
            self.api, "/api/v1/auth/mfa/disable",
            {"password": "wrong-password",
             "code": totp_code(secret, self.clock[0])}, token=self.token)
        self.assertEqual(status, 401)
        self.assertEqual(err["error"]["message"],
                         "current password is incorrect")
        status, err = _post(
            self.api, "/api/v1/auth/mfa/disable",
            {"password": "correct-pw-1", "code": "000000"},
            token=self.token)
        self.assertEqual(status, 401)
        self.assertEqual(err["error"]["message"], MFA_INVALID_CODE_MESSAGE)
        # Still active after both failures.
        status, login = _post(
            self.api, "/api/v1/auth/login",
            {"identifier": "alice", "password": "correct-pw-1"})
        self.assertEqual(status, 200)
        self.assertTrue(login.get("mfa_required"))

        status, result = _post(
            self.api, "/api/v1/auth/mfa/disable",
            {"password": "correct-pw-1",
             "code": totp_code(secret, self.clock[0])}, token=self.token)
        self.assertEqual(status, 200, result)
        self.assertTrue(result["mfa_disabled"])
        self.assertFalse(result["mfa_enabled"])
        self.assertIsNone(self.svc.db.conn.execute(
            "SELECT 1 FROM user_mfa WHERE user_id = ?",
            (self.user_id,)).fetchone())
        self.assertIsNone(self.svc.db.conn.execute(
            "SELECT 1 FROM mfa_recovery_codes WHERE user_id = ?",
            (self.user_id,)).fetchone())
        status, login = _post(
            self.api, "/api/v1/auth/login",
            {"identifier": "alice", "password": "correct-pw-1"})
        self.assertEqual(status, 200)
        self.assertNotIn("mfa_required", login)
        self.assertTrue(login.get("token"))

    def test_07_password_reset_keeps_mfa_and_clears_in_flight_challenge(self):
        secret, codes = self._enroll()
        challenge, _response = self._mfa_challenge()
        token = self.svc.issue_password_reset_token("alice")["token"]
        status, reset = _post(
            self.api, "/api/v1/auth/reset-password",
            {"token": token, "new_password": "new-password-2"})
        self.assertEqual(status, 200, reset)
        self.assertTrue(reset["password_reset"])

        # Old MFA secret and recovery codes stay unchanged; active MFA remains.
        row = self.svc.db.conn.execute(
            "SELECT secret, pending_secret FROM user_mfa WHERE user_id = ?",
            (self.user_id,)).fetchone()
        self.assertTrue(is_sealed_secret(row["secret"]))
        self.assertNotEqual(row["secret"], secret)
        self.assertEqual(unseal_secret(row["secret"], self.svc.db), secret)
        self.assertIsNone(row["pending_secret"])
        code_count = self.svc.db.conn.execute(
            "SELECT COUNT(*) FROM mfa_recovery_codes "
            "WHERE user_id = ? AND used_at IS NULL", (self.user_id,)).fetchone()[0]
        self.assertEqual(code_count, len(codes))
        # In-flight challenge is cleared.
        self.assertIsNone(self.svc.db.conn.execute(
            "SELECT 1 FROM mfa_challenges WHERE user_id = ?",
            (self.user_id,)).fetchone())
        status, err = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": challenge, "code": codes[0]})
        self.assertEqual(status, 401)
        self.assertEqual(
            err["error"]["message"], MFA_CHALLENGE_ERROR_MESSAGE)

        # Old password fails with the same honest message; new password works.
        status, err = _post(
            self.api, "/api/v1/auth/login",
            {"identifier": "alice", "password": "correct-pw-1"})
        self.assertEqual(status, 401)
        self.assertEqual(err["error"]["message"], "invalid credentials")
        status, login = _post(
            self.api, "/api/v1/auth/login",
            {"identifier": "alice", "password": "new-password-2"})
        self.assertEqual(status, 200, login)
        self.assertTrue(login.get("mfa_required"))
        status, verified = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": login["challenge"],
             "code": totp_code(secret, self.clock[0])})
        self.assertEqual(status, 200, verified)
        self.assertTrue(verified.get("token"))

    def test_08_lockout_still_applies_and_mfa_errors_do_not_leak_account(self):
        _secret, _codes = self._enroll()
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES):
            status, err = _post(
                self.api, "/api/v1/auth/login",
                {"identifier": "alice", "password": "wrong-password"})
            self.assertEqual(status, 401)
            self.assertEqual(err["error"]["message"], "invalid credentials")
        # Correct password is blocked by lockout before any MFA challenge.
        status, err = _post(
            self.api, "/api/v1/auth/login",
            {"identifier": "alice", "password": "correct-pw-1"})
        self.assertEqual(status, 429)
        self.assertNotIn("alice", err["error"]["message"].lower())

        # Unknown challenge and wrong code never mention the account.
        status, unknown = _post(
            self.api, "/api/v1/auth/mfa/verify",
            {"challenge": "not-a-real-challenge", "code": "000000"})
        self.assertEqual(status, 401)
        self.assertEqual(
            unknown["error"]["message"], MFA_CHALLENGE_ERROR_MESSAGE)
        self.assertNotIn("alice", json.dumps(unknown).lower())
        self.assertNotIn("user", json.dumps(unknown).lower())

        # No account enumeration for a nonexistent identifier either.
        for _ in range(DEFAULT_LOGIN_MAX_FAILURES):
            status, err = _post(
                self.api, "/api/v1/auth/login",
                {"identifier": "no_such_user", "password": "wrong-password"})
            self.assertEqual(status, 401)
            self.assertEqual(err["error"]["message"], "invalid credentials")

        # After the lockout window, password returns a fresh MFA challenge.
        from chaosmind.collab.auth import DEFAULT_LOGIN_LOCKOUT_SECONDS
        self.clock[0] += DEFAULT_LOGIN_LOCKOUT_SECONDS + 1.0
        status, login = _post(
            self.api, "/api/v1/auth/login",
            {"identifier": "alice", "password": "correct-pw-1"})
        self.assertEqual(status, 200, login)
        self.assertTrue(login.get("mfa_required"))


if __name__ == "__main__":
    unittest.main()
