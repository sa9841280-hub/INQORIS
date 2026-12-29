"""Tests for the Round 106 paid plan definition."""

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
from chaosmind.cli import cmd_plan


class PaidPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="paidplan6-")
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.db = Database(self.db_path)
        self.svc = PlatformService(db_path=self.db_path,
                                   storage_dir=os.path.join(self.tmp.name, "uploads"))
        self.api = PlatformAPI(self.svc)

    def tearDown(self):
        self.svc.close()
        self.db.close()

    def _args(self, **kwargs):
        defaults = {"db": self.db_path, "plan_command": "show", "json": False,
                    "id": "starter", "name": None, "description": None,
                    "price": None, "currency": None, "period": None,
                    "introductory": None, "max_api_keys": None}
        defaults.update(kwargs)
        return argparse.Namespace(**defaults)

    def test_01_seeded_default_values(self):
        from chaosmind.collab.plans import get_plan
        plan = get_plan(self.db, "starter")
        self.assertEqual(plan["id"], "starter")
        self.assertEqual(plan["name"], "Starter")
        self.assertIn("independent developers", plan["description"])
        self.assertEqual(plan["price_amount"], 19.0)
        self.assertEqual(plan["currency"], "USD")
        self.assertEqual(plan["billing_period"], "month")
        self.assertTrue(plan["introductory"])
        self.assertEqual(plan["limits"].get("max_api_keys"), 10)
        self.assertEqual(plan["limits"].get("api_keys"), 10)

    def test_02_cli_show(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="show"))
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("Starter", out)
        self.assertIn("19.00 USD / month", out)
        self.assertIn("introductory", out)

    def test_03_cli_show_json(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="show", json=True))
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        starter = next(p for p in data["plans"] if p["id"] == "starter")
        self.assertEqual(starter["price_amount"], 19.0)

    def test_04_cli_set_price_and_name(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="set", price=25.0, name="Pro"))
        self.assertEqual(rc, 0)
        from chaosmind.collab.plans import get_plan
        plan = get_plan(self.db, "starter")
        self.assertEqual(plan["price_amount"], 25.0)
        self.assertEqual(plan["name"], "Pro")

    def test_05_cli_set_validation_failures(self):
        # bad price (zero) -> argparse accepts float but update validates
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="set", price=0))
        self.assertEqual(rc, 1)
        self.assertIn("positive", buf.getvalue())

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="set", currency="US"))
        self.assertEqual(rc, 1)
        self.assertIn("three-letter", buf.getvalue())

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="set", period="week"))
        # argparse choices rejects before cmd
        self.assertNotEqual(rc, 0)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="set"))
        self.assertEqual(rc, 1)
        self.assertIn("no changes", buf.getvalue())

    def test_06_endpoint_shape_and_no_key(self):
        status, headers, body = self.api.dispatch("GET", "/api/v1/plans")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("plans", data)
        starter = next(p for p in data["plans"] if p["id"] == "starter")
        plan = starter
        self.assertEqual(plan["price_amount"], 19.0)
        self.assertEqual(plan["currency"], "USD")
        self.assertEqual(plan["billing_period"], "month")
        self.assertTrue(plan["introductory"])
        self.assertIn("limits", plan)
        # no secret data
        text = body.decode("utf-8")
        self.assertNotIn("password", text.lower())

    def test_07_signed_in_page_section(self):
        html_path = os.path.join("src", "chaosmind", "collab", "static", "index.html")
        html = open(html_path, encoding="utf-8").read()
        self.assertIn('id="plan-section"', html)
        self.assertIn('id="plan-name"', html)
        self.assertIn('id="plan-price"', html)
        self.assertIn('id="plan-limits"', html)
        js = open(os.path.join("src", "chaosmind", "collab", "static", "app.js"),
                  encoding="utf-8").read()
        self.assertIn("loadPlan", js)
        self.assertIn("/api/plans", js)

    def test_08_enforced_limit_refuses(self):
        from chaosmind.collab.errors import ValidationError
        from chaosmind.collab.plans import update_plan
        update_plan(self.db, max_api_keys=10)
        reg = self.svc.register("oneuser", "oneuser@example.com", "password123")
        uid = reg["user"]["id"]
        for i in range(10):
            self.svc.create_api_key_for_actor(uid, "k%d" % i)
        with self.assertRaises(ValidationError):
            self.svc.create_api_key_for_actor(uid, "k10")


if __name__ == "__main__":
    unittest.main()
