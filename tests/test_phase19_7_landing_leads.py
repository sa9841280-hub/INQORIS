"""Tests for the Round 107 landing page and lead capture."""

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
from chaosmind.collab.service import PlatformService
from chaosmind.cli import cmd_leads, cmd_plan
from chaosmind.collab.errors import ValidationError


class LandingLeadsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="landing7-")
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.db = Database(self.db_path)
        self.svc = PlatformService(db_path=self.db_path,
                                   storage_dir=os.path.join(self.tmp.name, "uploads"))
        self.api = PlatformAPI(self.svc)

    def tearDown(self):
        self.svc.close()
        self.db.close()

    def _plan_args(self, **kwargs):
        defaults = {"db": self.db_path, "plan_command": "show", "json": False,
                    "id": "starter", "name": None, "description": None,
                    "price": None, "currency": None, "period": None,
                    "introductory": None, "max_api_keys": None}
        defaults.update(kwargs)
        return argparse.Namespace(**defaults)

    def test_01_pricing_page_exists_and_reads_plan(self):
        path = os.path.join("src", "chaosmind", "collab", "static", "pricing.html")
        html = open(path, encoding="utf-8").read()
        js = open(os.path.join("src", "chaosmind", "collab", "static", "pricing.js"),
                  encoding="utf-8").read()
        self.assertIn("/api/plans", js)
        self.assertIn("Not yet proven", html)
        self.assertIn("Consent version v1", html)
        self.assertIn("Docker", html)
        # signed-in page still present
        index = open(os.path.join("src", "chaosmind", "collab", "static", "index.html"),
                     encoding="utf-8").read()
        # Cycle 2 (Round 173) renamed the signed-in shell container from app-panel to app-shell.
        self.assertIn('id="app-shell"', index)
        self.assertIn('id="auth-panel"', index)

    def test_02_pricing_page_served(self):
        path = os.path.join("src", "chaosmind", "collab", "static", "pricing.html")
        self.assertTrue(os.path.exists(path))
        text = open(path, encoding="utf-8").read()
        self.assertIn("INQORIS", text)
        js = open(os.path.join("src", "chaosmind", "collab", "static", "pricing.js"),
                  encoding="utf-8").read()
        self.assertIn("/api/plans", js)

    def test_03_price_from_plan_record(self):
        # change price via CLI, endpoint reflects it
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._plan_args(plan_command="set", price=25.0))
        self.assertEqual(rc, 0)
        status, headers, body = self.api.dispatch("GET", "/api/v1/plans")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        starter = next(p for p in data["plans"] if p["id"] == "starter")
        self.assertEqual(starter["price_amount"], 25.0)
        # restore
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cmd_plan(self._plan_args(plan_command="set", price=19.0))

    def test_04_lead_submit_success(self):
        status, headers, body = self.api.dispatch(
            "POST", "/api/leads",
            headers={"Content-Type": "application/json"},
            body=json.dumps({"email": "lead@example.com"}).encode())
        self.assertIn(status, (200, 201))
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["email"], "lead@example.com")
        self.assertEqual(data["status"], "subscribed")
        self.assertEqual(data["consent_version"], "v1")

    def test_05_invalid_email_refused(self):
        status, headers, body = self.api.dispatch(
            "POST", "/api/leads",
            headers={"Content-Type": "application/json"},
            body=json.dumps({"email": "not-an-email"}).encode())
        self.assertEqual(status, 400)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("error", data)

    def test_06_repeat_email_friendly(self):
        self.svc.submit_lead("repeat@example.com")
        status, headers, body = self.api.dispatch(
            "POST", "/api/leads",
            headers={"Content-Type": "application/json"},
            body=json.dumps({"email": "repeat@example.com"}).encode())
        self.assertIn(status, (200, 201))
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["status"], "already_on_list")

    def test_07_rate_limit_refuses(self):
        for i in range(5):
            self.svc.submit_lead("ratelimit@example.com")
        # service-level attempts already 5; one more submission should 429
        status, headers, body = self.api.dispatch(
            "POST", "/api/leads",
            headers={"Content-Type": "application/json"},
            body=json.dumps({"email": "ratelimit@example.com"}).encode())
        self.assertEqual(status, 429)

    def test_08_leads_command_lists_and_counts(self):
        self.svc.submit_lead("listed@example.com")
        args = argparse.Namespace(db=self.db_path, leads_command="list", json=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_leads(args)
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("count: 1", out)
        self.assertIn("listed@example.com", out)
        # json
        args2 = argparse.Namespace(db=self.db_path, leads_command="list", json=True)
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = cmd_leads(args2)
        self.assertEqual(rc2, 0)
        data = json.loads(buf2.getvalue())
        self.assertEqual(data["count"], 1)

    def test_09_signed_in_routes_unchanged(self):
        # signed-in app shell still present
        index = open(os.path.join("src", "chaosmind", "collab", "static", "index.html"),
                     encoding="utf-8").read()
        self.assertIn('id="auth-panel"', index)
        # Cycle 2 (Round 173) renamed the signed-in shell container from app-panel to app-shell.
        self.assertIn('id="app-shell"', index)
        # plans endpoint still works
        status, headers, body = self.api.dispatch("GET", "/api/plans")
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()
