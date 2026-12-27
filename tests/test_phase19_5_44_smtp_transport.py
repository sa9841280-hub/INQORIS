"""Phase 19.5.44 real SMTP transport tests (Round 90)."""
from __future__ import annotations

import email
import json
import os
import re
import tempfile
import unittest

from chaosmind.collab.service import PlatformService

from tests.smtp_harness import SmtpHarness


class SmtpTransportTests(unittest.TestCase):
    def _base_env(self, harness, *, starttls=False, transport="smtp"):
        return {
            "CHAOSMIND_MAIL_TRANSPORT": transport,
            "CHAOSMIND_MAIL_SMTP_HOST": "127.0.0.1",
            "CHAOSMIND_MAIL_SMTP_PORT": str(harness.port_number),
            "CHAOSMIND_MAIL_SMTP_FROM": "sender@example.com",
            "CHAOSMIND_MAIL_SMTP_STARTTLS": "1" if starttls else "0",
        }

    def _set_env(self, values):
        self._saved = {}
        for key, value in values.items():
            self._saved[key] = os.environ.get(key)
            os.environ[key] = value
        # Remove keys set to None
        for key in list(self._saved):
            if self._saved[key] is None:
                pass

    def _restore_env(self):
        for key, old in self._saved.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        self._saved = {}

    def test_01_verification_email_delivered_over_smtp(self):
        with SmtpHarness() as harness:
            env = self._base_env(harness)
            self._set_env(env)
            try:
                with tempfile.TemporaryDirectory(prefix="smtp1-", ignore_cleanup_errors=True) as tmp:
                    svc = PlatformService(db_path=os.path.join(tmp, "platform.db"),
                                         storage_dir=os.path.join(tmp, "uploads"))
                    try:
                        auth = svc
                        result = auth.register("alice", "alice@example.com",
                                              "password123", "Alice")
                        ev = result["email_verification"]
                        self.assertTrue(ev["verification_sent"])
                        self.assertEqual(ev["transport"], "smtp")
                        # recorded message
                        msg_bytes = harness.data_bytes
                        self.assertGreater(len(msg_bytes), 0)
                        text = msg_bytes.decode("utf-8", "replace")
                        self.assertEqual(harness.envelope_from, "sender@example.com")
                        self.assertEqual(harness.envelope_to, ["alice@example.com"])
                        parsed = email.message_from_bytes(msg_bytes)
                        self.assertEqual(parsed["From"], "sender@example.com")
                        self.assertEqual(parsed["To"], "alice@example.com")
                        self.assertEqual(parsed["Subject"],
                                         "Verify your INQORIS email address")
                        self.assertIn("Date", parsed)
                        self.assertIn("Message-ID", parsed)
                        body = parsed.get_payload(decode=True).decode("utf-8", "replace")
                        token_match = re.search(r"Verification token: (\S+)", body)
                        self.assertIsNotNone(token_match)
                        token = token_match.group(1)
                        # working link/token: confirm it
                        confirm = auth.verify_email(token)
                        self.assertTrue(confirm.get("email_verified"))
                        # no secret in message
                        self.assertNotIn("password123", text)
                    finally:
                        svc.close()
            finally:
                self._restore_env()

    def test_02_rfc5322_headers_and_no_secret(self):
        with SmtpHarness() as harness:
            env = self._base_env(harness)
            self._set_env(env)
            try:
                with tempfile.TemporaryDirectory(prefix="smtp2-", ignore_cleanup_errors=True) as tmp:
                    svc = PlatformService(db_path=os.path.join(tmp, "platform.db"),
                                         storage_dir=os.path.join(tmp, "uploads"))
                    try:
                        auth = svc
                        auth.register("bob", "bob@example.com", "hunter2secret",
                                      "Bob")
                        parsed = email.message_from_bytes(harness.data_bytes)
                        for hdr in ("From", "To", "Subject", "Date", "Message-ID"):
                            self.assertIn(hdr, parsed, msg=hdr)
                        text = harness.data_bytes.decode("utf-8", "replace")
                        self.assertNotIn("hunter2secret", text)
                    finally:
                        svc.close()
            finally:
                self._restore_env()

    def test_03_starttls_requested_when_on_not_when_off(self):
        # TLS on: STARTTLS command is sent
        with SmtpHarness() as harness:
            env = self._base_env(harness, starttls=True)
            self._set_env(env)
            try:
                with tempfile.TemporaryDirectory(prefix="smtp3a-", ignore_cleanup_errors=True) as tmp:
                    svc = PlatformService(db_path=os.path.join(tmp, "platform.db"),
                                         storage_dir=os.path.join(tmp, "uploads"))
                    try:
                        auth = svc
                        result = auth.register("carol", "carol@example.com",
                                              "password123", "Carol")
                        self.assertFalse(result["email_verification"]["verification_sent"])
                        joined = " ".join(harness.commands).upper()
                        self.assertIn("STARTTLS", joined)
                    finally:
                        svc.close()
            finally:
                self._restore_env()

        # TLS off: STARTTLS not sent
        with SmtpHarness() as harness:
            env = self._base_env(harness, starttls=False)
            self._set_env(env)
            try:
                with tempfile.TemporaryDirectory(prefix="smtp3b-", ignore_cleanup_errors=True) as tmp:
                    svc = PlatformService(db_path=os.path.join(tmp, "platform.db"),
                                         storage_dir=os.path.join(tmp, "uploads"))
                    try:
                        auth = svc
                        result = auth.register("dave", "dave@example.com",
                                              "password123", "Dave")
                        self.assertTrue(result["email_verification"]["verification_sent"])
                        joined = " ".join(harness.commands).upper()
                        self.assertNotIn("STARTTLS", joined)
                    finally:
                        svc.close()
            finally:
                self._restore_env()

    def test_04_refused_mail_from_fails_visibly(self):
        with SmtpHarness(refuse_mail_from=True) as harness:
            env = self._base_env(harness)
            self._set_env(env)
            try:
                with tempfile.TemporaryDirectory(prefix="smtp4-", ignore_cleanup_errors=True) as tmp:
                    svc = PlatformService(db_path=os.path.join(tmp, "platform.db"),
                                         storage_dir=os.path.join(tmp, "uploads"))
                    try:
                        auth = svc
                        result = auth.register("eve", "eve@example.com",
                                              "password123", "Eve")
                        ev = result["email_verification"]
                        self.assertFalse(ev["verification_sent"])
                        self.assertIsNotNone(ev["delivery_error"])
                        self.assertIn("smtp", ev["delivery_error"].lower())
                        self.assertEqual(harness.data_bytes, b"")
                    finally:
                        svc.close()
            finally:
                self._restore_env()

    def test_05_outbox_unchanged_when_harness_not_configured(self):
        saved = dict(os.environ)
        for key in ("CHAOSMIND_MAIL_TRANSPORT", "CHAOSMIND_MAIL_SMTP_HOST",
                    "CHAOSMIND_MAIL_SMTP_PORT"):
            os.environ.pop(key, None)
        try:
            with tempfile.TemporaryDirectory(prefix="smtp5-", ignore_cleanup_errors=True) as tmp:
                svc = PlatformService(db_path=os.path.join(tmp, "platform.db"),
                                     storage_dir=os.path.join(tmp, "uploads"))
                try:
                    auth = svc
                    result = auth.register("frank", "frank@example.com",
                                          "password123", "Frank")
                    ev = result["email_verification"]
                    self.assertTrue(ev["verification_sent"])
                    self.assertEqual(ev["transport"], "outbox")
                    outbox = os.path.join(svc.data_dir, "mail_outbox.jsonl")
                    self.assertTrue(os.path.exists(outbox))
                    with open(outbox, encoding="utf-8") as fh:
                        lines = fh.readlines()
                    self.assertEqual(len(lines), 1)
                    record = json.loads(lines[0])
                    self.assertEqual(record["to"], "frank@example.com")
                finally:
                    svc.close()
        finally:
            os.environ.clear()
            os.environ.update(saved)


if __name__ == "__main__":
    unittest.main()
