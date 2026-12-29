"""Tests for Round 109 test-mode payments."""

from __future__ import annotations

import argparse
import io
import json
import os
import tempfile
import unittest
import contextlib

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.db import Database
from chaosmind.collab.errors import ConflictError, ValidationError
from chaosmind.collab.service import PlatformService
from chaosmind.cli import cmd_subscription


class PaymentTestModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="paytest9-")
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.db = Database(self.db_path)
        self.svc = PlatformService(db_path=self.db_path,
                                   storage_dir=os.path.join(self.tmp.name, "uploads"))
        self.api = PlatformAPI(self.svc)
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.token = self.owner["token"]
        self.org = self.svc.create_organization(self.owner_id, "Org")
        self.org_slug = self.org["slug"]

    def tearDown(self):
        self.svc.close()
        self.db.close()

    def _args(self, **kwargs):
        defaults = {"db": self.db_path, "subscription_command": "list",
                    "json": False, "org": self.org_slug, "test_mode": False}
        defaults.update(kwargs)
        return argparse.Namespace(**defaults)

    def test_01_activation_refused_without_flag(self):
        with self.assertRaises(ValidationError):
            self.svc.activate_subscription(self.owner_id, self.org_slug,
                                           test_mode=False)

    def test_02_activation_succeeds(self):
        sub = self.svc.activate_subscription(self.owner_id, self.org_slug,
                                             test_mode=True, plan_id="starter")
        self.assertEqual(sub["status"], "test_mode_active")
        self.assertTrue(sub["test_mode"])
        self.assertEqual(sub["plan_id"], "starter")
        self.assertEqual(sub["price_amount"], 19.0)
        self.assertEqual(sub["currency"], "USD")

    def test_03_usage_reports_subscription(self):
        self.svc.activate_subscription(self.owner_id, self.org_slug,
                                       test_mode=True)
        status, headers, body = self.api.dispatch(
            "GET", "/api/usage",
            headers={"Authorization": "Bearer " + self.token})
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["subscription_status"], "test_mode_active")
        self.assertTrue(data["test_mode"])
        org = data["organizations"][0]
        self.assertEqual(org["subscription_status"], "test_mode_active")
        self.assertTrue(org["test_mode"])

    def test_04_second_activation_refused(self):
        self.svc.activate_subscription(self.owner_id, self.org_slug,
                                       test_mode=True)
        with self.assertRaises(ConflictError):
            self.svc.activate_subscription(self.owner_id, self.org_slug,
                                           test_mode=True)

    def test_05_cancel_moves_state(self):
        self.svc.activate_subscription(self.owner_id, self.org_slug,
                                       test_mode=True)
        sub = self.svc.cancel_subscription(self.owner_id, self.org_slug)
        self.assertEqual(sub["status"], "cancelled")
        shown = self.svc.get_subscription(self.owner_id, self.org_slug)
        self.assertEqual(shown["status"], "cancelled")
        status, headers, body = self.api.dispatch(
            "GET", "/api/usage",
            headers={"Authorization": "Bearer " + self.token})
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["subscription_status"], "cancelled")

    def test_06_cli_activate_requires_flag(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_subscription(self._args(subscription_command="activate",
                                            test_mode=False))
        self.assertEqual(rc, 1)
        self.assertIn("test-mode is required", buf.getvalue())

    def test_07_cli_activate_and_cancel(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_subscription(self._args(subscription_command="activate",
                                            test_mode=True))
        self.assertEqual(rc, 0)
        self.assertIn("TEST MODE", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_subscription(self._args(subscription_command="cancel"))
        self.assertEqual(rc, 0)
        self.assertIn("cancelled", buf.getvalue().lower())

    def test_08_no_card_data_in_code_path(self):
        import inspect
        src = inspect.getsource(self.svc.activate_subscription) + inspect.getsource(
            self.svc.cancel_subscription)
        lowered = src.lower()
        for forbidden in ("card", "cvv", "pan", "stripe", "paypal"):
            self.assertNotIn(forbidden, lowered)

    def test_09_no_network_imports_in_payment_code(self):
        path = os.path.join("src", "chaosmind", "collab", "orgs.py")
        text = open(path, encoding="utf-8").read()
        for forbidden in ("urllib", "requests", "http.client", "httpx", "socket"):
            self.assertNotIn(forbidden, text)

    def test_10_signed_in_page_mentions_test_mode(self):
        html = open(os.path.join("src", "chaosmind", "collab", "static",
                                 "index.html"), encoding="utf-8").read()
        js = open(os.path.join("src", "chaosmind", "collab", "static",
                               "app.js"), encoding="utf-8").read()
        self.assertIn("subscription-state", html)
        self.assertIn("TEST MODE", js)
