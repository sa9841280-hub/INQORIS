"""Phase 19.5.28 email verification and offline mail transport tests (Round 40).

Uses real SQLite, real PlatformService and real PlatformAPI dispatch. No network
calls and no sleeps. The injected login clock controls token time.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_28_email_verification -v
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from unittest.mock import patch

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.auth import (
    DEFAULT_EMAIL_VERIFICATION_TTL_SECONDS,
    EMAIL_VERIFICATION_TOKEN_BYTES,
    EMAIL_VERIFICATION_TOKEN_ERROR_MESSAGE,
    _email_verification_settings,
)
from chaosmind.collab.errors import ValidationError
from chaosmind.collab.mail import (
    MailTransportError,
    OutboxTransport,
    SmtpTransport,
    UnavailableTransport,
    build_mail_transport,
)
from chaosmind.collab.security import hash_token
from chaosmind.collab.service import PlatformService

TOKEN_RE = re.compile(r"Verification token: ([A-Za-z0-9_-]+)")


def _call(api: PlatformAPI, method: str, path: str, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _headers, payload = api.dispatch(
        method, path, headers=headers, body=raw,
    )
    return status, json.loads(payload) if payload else None


class FailingTransport:
    name = "failing"

    def send(self, to, subject, body):
        raise RuntimeError("mail server is offline")


class EmailVerificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-28-email-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self._saved_env = {
            key: os.environ.get(key)
            for key in list(os.environ) if key.startswith("CHAOSMIND_MAIL_")
        }
        for key in list(os.environ):
            if key.startswith("CHAOSMIND_MAIL_"):
                os.environ.pop(key, None)
        self.addCleanup(self._restore_mail_env)

        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.outbox_path = os.path.join(self.tmp.name, "mail_outbox.jsonl")
        self.clock = [1_700_000_000.0]
        self.svc = PlatformService(
            db_path=self.db_path, storage_dir=self.storage_dir)
        self.svc._login_clock = lambda: self.clock[0]
        self.addCleanup(self.svc.close)
        self.api = PlatformAPI(self.svc)

    def _restore_mail_env(self):
        for key in list(os.environ):
            if key.startswith("CHAOSMIND_MAIL_"):
                os.environ.pop(key, None)
        for key, value in self._saved_env.items():
            if value is not None:
                os.environ[key] = value

    def _register_api(self, username="alice"):
        email = username + "@example.com"
        status, body = _call(
            self.api, "POST", "/api/v1/auth/register",
            {"username": username, "email": email,
             "password": "password123"},
        )
        self.assertEqual(status, 201, body)
        return body

    def _outbox_lines(self):
        if not os.path.exists(self.outbox_path):
            return []
        with open(self.outbox_path, "r", encoding="utf-8") as stream:
            return [json.loads(line) for line in stream.read().splitlines() if line]

    def _token_from_record(self, record):
        match = TOKEN_RE.search(record["body"])
        self.assertIsNotNone(match, record["body"])
        return match.group(1)

    def _confirm(self, token):
        return _call(
            self.api, "POST", "/api/v1/auth/email/verification/confirm",
            {"token": token},
        )

    def test_01_outbox_writes_one_json_line_and_token_verifies_account(self):
        body = self._register_api("alice")
        verification = body["email_verification"]
        self.assertTrue(verification["verification_sent"])
        self.assertEqual(verification["transport"], "outbox")
        self.assertIsNone(verification["delivery_error"])
        self.assertFalse(body["user"]["email_verified"])

        records = self._outbox_lines()
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertTrue({"to", "subject", "body", "timestamp"}.issubset(record))
        self.assertEqual(set(record), {"to", "subject", "body", "timestamp"})
        self.assertEqual(record["to"], "alice@example.com")
        self.assertTrue(record["subject"])
        self.assertTrue(record["timestamp"])
        token = self._token_from_record(record)
        self.assertGreaterEqual(len(token), EMAIL_VERIFICATION_TOKEN_BYTES)

        # Only the SHA-256 hash is stored, never the raw token.
        row = self.svc.db.conn.execute(
            "SELECT token_hash, used_at FROM email_verification_tokens"
        ).fetchone()
        self.assertEqual(row["token_hash"], hash_token(token))
        self.assertNotEqual(row["token_hash"], token)
        self.assertIsNone(row["used_at"])

        status, payload = self._confirm(token)
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["email_verified"])
        self.assertTrue(payload["user"]["email_verified"])
        stored = self.svc.db.conn.execute(
            "SELECT email_verified FROM users WHERE id = ?",
            (body["user"]["id"],),
        ).fetchone()
        self.assertEqual(stored["email_verified"], 1)

    def test_02_request_endpoint_writes_outbox_line_for_signed_in_user(self):
        body = self._register_api("alice")
        first_token = self._token_from_record(self._outbox_lines()[0])
        status, requested = _call(
            self.api, "POST", "/api/v1/auth/email/verification/request",
            {}, token=body["token"],
        )
        self.assertEqual(status, 200, requested)
        self.assertTrue(requested["verification_sent"])
        self.assertEqual(requested["transport"], "outbox")
        self.assertFalse(requested["already_verified"])
        self.assertFalse(requested["user"]["email_verified"])

        records = self._outbox_lines()
        self.assertEqual(len(records), 2)
        second = records[1]
        self.assertEqual(set(second), {"to", "subject", "body", "timestamp"})
        self.assertEqual(second["to"], "alice@example.com")
        second_token = self._token_from_record(second)
        self.assertNotEqual(second_token, first_token)

        status, payload = self._confirm(second_token)
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["user"]["email_verified"])

        # A verified account does not get another message.
        status, again = _call(
            self.api, "POST", "/api/v1/auth/email/verification/request",
            {}, token=body["token"],
        )
        self.assertEqual(status, 200, again)
        self.assertTrue(again["already_verified"])
        self.assertFalse(again["verification_sent"])
        self.assertEqual(len(self._outbox_lines()), 2)

    def test_03_smtp_transport_is_never_used_when_outbox_selected(self):
        os.environ["CHAOSMIND_MAIL_TRANSPORT"] = "outbox"
        # SMTP settings are present but must be ignored for the outbox choice.
        os.environ["CHAOSMIND_MAIL_SMTP_HOST"] = "smtp.example.test"
        os.environ["CHAOSMIND_MAIL_SMTP_PORT"] = "2525"
        transport = build_mail_transport(self.tmp.name)
        self.assertIsInstance(transport, OutboxTransport)
        self.assertEqual(transport.name, "outbox")

        with patch("chaosmind.collab.mail.SmtpTransport",
                   side_effect=AssertionError("SMTP transport constructed")), \
                patch("chaosmind.collab.mail.smtplib.SMTP",
                      side_effect=AssertionError("SMTP network used")):
            body = self._register_api("alice")
            self.assertTrue(body["email_verification"]["verification_sent"])
            status, requested = _call(
                self.api, "POST", "/api/v1/auth/email/verification/request",
                {}, token=body["token"],
            )
            self.assertEqual(status, 200, requested)
            self.assertTrue(requested["verification_sent"])
        self.assertEqual(len(self._outbox_lines()), 2)

    def test_04_used_token_has_same_refusal_as_unknown_token(self):
        body = self._register_api("alice")
        token = self._token_from_record(self._outbox_lines()[0])
        status, first = self._confirm(token)
        self.assertEqual(status, 200, first)

        status_used, body_used = self._confirm(token)
        status_unknown, body_unknown = self._confirm("not-a-real-token")
        self.assertEqual(status_used, 400)
        self.assertEqual(status_unknown, 400)
        self.assertEqual(body_used, body_unknown)
        self.assertEqual(
            body_used["error"]["message"],
            EMAIL_VERIFICATION_TOKEN_ERROR_MESSAGE,
        )

        with self.assertRaises(ValidationError) as ctx:
            self.svc.verify_email(token)
        self.assertEqual(ctx.exception.message, EMAIL_VERIFICATION_TOKEN_ERROR_MESSAGE)
        self.assertTrue(body["user"]["email_verified"] is False)

    def test_05_expired_token_fails_and_leaves_account_unverified(self):
        body = self._register_api("alice")
        token = self._token_from_record(self._outbox_lines()[0])
        self.clock[0] += DEFAULT_EMAIL_VERIFICATION_TTL_SECONDS + 1.0

        status_expired, expired_body = self._confirm(token)
        status_unknown, unknown_body = self._confirm("not-a-real-token")
        self.assertEqual(status_expired, 400)
        self.assertEqual(status_unknown, 400)
        self.assertEqual(expired_body, unknown_body)
        self.assertEqual(
            expired_body["error"]["message"],
            EMAIL_VERIFICATION_TOKEN_ERROR_MESSAGE,
        )

        status, me = _call(
            self.api, "GET", "/api/v1/auth/me", token=body["token"])
        self.assertEqual(status, 200, me)
        self.assertFalse(me["user"]["email_verified"])
        stored = self.svc.db.conn.execute(
            "SELECT email_verified FROM users WHERE id = ?",
            (body["user"]["id"],),
        ).fetchone()
        self.assertEqual(stored["email_verified"], 0)

    def test_06_mail_failure_does_not_fail_signup_or_request(self):
        with patch("chaosmind.collab.auth.build_mail_transport",
                   return_value=FailingTransport()):
            status, body = _call(
                self.api, "POST", "/api/v1/auth/register",
                {"username": "alice", "email": "alice@example.com",
                 "password": "password123"},
            )
            self.assertEqual(status, 201, body)
            verification = body["email_verification"]
            self.assertFalse(verification["verification_sent"])
            self.assertEqual(verification["transport"], "failing")
            self.assertTrue(verification["delivery_error"])
            self.assertFalse(body["user"]["email_verified"])
            # The new account still works without an email step.
            self.assertTrue(body["token"])
            status, login = _call(
                self.api, "POST", "/api/v1/auth/login",
                {"identifier": "alice", "password": "password123"},
            )
            self.assertEqual(status, 200, login)
            self.assertTrue(login["token"])

            status, requested = _call(
                self.api, "POST", "/api/v1/auth/email/verification/request",
                {}, token=body["token"],
            )
            self.assertEqual(status, 200, requested)
            self.assertFalse(requested["verification_sent"])
            self.assertTrue(requested["delivery_error"])
            self.assertFalse(requested["user"]["email_verified"])

    def test_07_verified_flag_changes_only_after_successful_confirm(self):
        body = self._register_api("alice")
        token = self._token_from_record(self._outbox_lines()[0])
        self.assertFalse(body["user"]["email_verified"])

        def assert_unverified():
            status, me = _call(
                self.api, "GET", "/api/v1/auth/me", token=body["token"])
            self.assertEqual(status, 200, me)
            self.assertFalse(me["user"]["email_verified"])
            status, login = _call(
                self.api, "POST", "/api/v1/auth/login",
                {"identifier": "alice", "password": "password123"},
            )
            self.assertEqual(status, 200, login)
            self.assertFalse(login["user"]["email_verified"])
            status, profile = _call(
                self.api, "GET", "/api/v1/users/alice")
            self.assertEqual(status, 200, profile)
            self.assertFalse(profile["email_verified"])

        assert_unverified()
        status, bad = self._confirm("wrong-token")
        self.assertEqual(status, 400, bad)
        assert_unverified()
        status, requested = _call(
            self.api, "POST", "/api/v1/auth/email/verification/request",
            {}, token=body["token"],
        )
        self.assertEqual(status, 200, requested)
        assert_unverified()

        status, confirmed = self._confirm(token)
        self.assertEqual(status, 200, confirmed)
        self.assertTrue(confirmed["email_verified"])
        self.assertTrue(confirmed["user"]["email_verified"])

        status, me = _call(
            self.api, "GET", "/api/v1/auth/me", token=body["token"])
        self.assertEqual(status, 200, me)
        self.assertTrue(me["user"]["email_verified"])
        status, login = _call(
            self.api, "POST", "/api/v1/auth/login",
            {"identifier": "alice", "password": "password123"},
        )
        self.assertEqual(status, 200, login)
        self.assertTrue(login["user"]["email_verified"])
        status, profile = _call(self.api, "GET", "/api/v1/users/alice")
        self.assertEqual(status, 200, profile)
        self.assertTrue(profile["email_verified"])

    def test_08_smtp_is_not_default_or_used_without_host_and_port(self):
        default_transport = build_mail_transport(self.tmp.name)
        self.assertIsInstance(default_transport, OutboxTransport)
        self.assertEqual(default_transport.name, "outbox")

        os.environ["CHAOSMIND_MAIL_TRANSPORT"] = "smtp"
        os.environ.pop("CHAOSMIND_MAIL_SMTP_HOST", None)
        os.environ.pop("CHAOSMIND_MAIL_SMTP_PORT", None)
        with patch("chaosmind.collab.mail.smtplib.SMTP",
                   side_effect=AssertionError("SMTP network used")):
            transport = build_mail_transport(self.tmp.name)
            self.assertIsInstance(transport, UnavailableTransport)
            self.assertEqual(transport.name, "smtp")
            with self.assertRaises(MailTransportError) as ctx:
                transport.send("alice@example.com", "subject", "body")
            self.assertIn("CHAOSMIND_MAIL_SMTP_HOST", str(ctx.exception))
            status, body = _call(
                self.api, "POST", "/api/v1/auth/register",
                {"username": "bob", "email": "bob@example.com",
                 "password": "password123"},
            )
            self.assertEqual(status, 201, body)
            self.assertFalse(body["email_verification"]["verification_sent"])
            self.assertTrue(body["email_verification"]["delivery_error"])
            self.assertFalse(body["user"]["email_verified"])

        # A directly configured SMTP object is the opt-in type only.
        os.environ["CHAOSMIND_MAIL_SMTP_HOST"] = "smtp.example.test"
        os.environ["CHAOSMIND_MAIL_SMTP_PORT"] = "2525"
        configured = build_mail_transport(self.tmp.name)
        self.assertIsInstance(configured, SmtpTransport)
        self.assertEqual(configured.host, "smtp.example.test")
        self.assertEqual(configured.port, 2525)
        self.assertFalse(configured.starttls)

        ttl, max_records = _email_verification_settings()
        self.assertGreater(ttl, 0)
        self.assertGreater(max_records, 0)


if __name__ == "__main__":
    unittest.main()
