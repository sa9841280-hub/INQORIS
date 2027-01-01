"""Tests for Round 108 plan limits enforcement."""

from __future__ import annotations

import argparse
import io
import json
import os
import tempfile
import time
import unittest
import contextlib
from unittest.mock import patch

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.db import Database
from chaosmind.collab.errors import ValidationError
from chaosmind.collab.plans import get_plan, update_plan
from chaosmind.collab.service import PlatformService
from chaosmind.cli import cmd_plan


class PlanLimitsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="planlimits8-")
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
                    "introductory": None, "max_api_keys": None,
                    "max_seats": None, "max_operations_per_month": None}
        defaults.update(kwargs)
        return argparse.Namespace(**defaults)

    def test_01_defaults_present(self):
        plan = get_plan(self.db, "starter")
        self.assertEqual(plan["limits"].get("max_seats"), 5)
        self.assertEqual(plan["limits"].get("seats"), 5)
        self.assertEqual(plan["limits"].get("max_operations_per_month"), 100)
        self.assertEqual(plan["limits"].get("operations_per_month"), 100)

    def test_02_cli_show_includes_limits(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="show"))
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("max_seats", out)
        self.assertIn("max_operations_per_month", out)

    def test_03_cli_set_limits(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="set", max_seats=7,
                                     max_operations_per_month=42))
        self.assertEqual(rc, 0)
        plan = get_plan(self.db, "starter")
        self.assertEqual(plan["limits"].get("max_seats"), 7)
        self.assertEqual(plan["limits"].get("max_operations_per_month"), 42)

    def test_04_cli_set_validation(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="set", max_seats=0))
        self.assertEqual(rc, 1)
        self.assertIn("positive", buf.getvalue())

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="set",
                                     max_operations_per_month=0))
        self.assertEqual(rc, 1)
        self.assertIn("positive", buf.getvalue())

    def test_05_seat_enforcement(self):
        update_plan(self.db, max_seats=2)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        org = self.svc.create_organization(owner_id, "Org")
        # second seat
        u2 = self.svc.register("user2", "user2@example.com", "password123")
        inv2 = self.svc.invite_org_member(owner_id, org["slug"],
                                          "user2@example.com", "viewer")
        self.svc.accept_invitation(u2["user"]["id"], inv2["token"])
        # third seat blocked
        u3 = self.svc.register("user3", "user3@example.com", "password123")
        inv3 = self.svc.invite_org_member(owner_id, org["slug"],
                                          "user3@example.com", "viewer")
        with self.assertRaises(ValidationError) as ctx:
            self.svc.accept_invitation(u3["user"]["id"], inv3["token"])
        self.assertIn("seat limit", str(ctx.exception))
        self.assertIn("max-seats", str(ctx.exception))

    def test_06_operation_enforcement(self):
        update_plan(self.db, max_operations_per_month=2)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self.svc.create_project(owner_id, "Proj", "proj",
                                          visibility="public")
        def mk(i):
            return self.svc.create_execution_via_api if False else None
        # use lifecycle directly
        from chaosmind.collab.execution_lifecycle import create_execution
        for i in range(2):
            create_execution(self.svc.db, project_reference=project["id"],
                             actor_id=owner_id, domain="engineering",
                             request={"data": "run"}, idempotency_key="k%d" % i)
        with self.assertRaises(ValidationError) as ctx:
            create_execution(self.svc.db, project_reference=project["id"],
                             actor_id=owner_id, domain="engineering",
                             request={"data": "run"}, idempotency_key="k2")
        self.assertIn("operation limit", str(ctx.exception))
        self.assertIn("current usage 2", str(ctx.exception))

    def test_07_operation_month_reset(self):
        import calendar
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self.svc.create_project(owner_id, "Proj", "proj2",
                                          visibility="public")
        from chaosmind.collab.execution_lifecycle import create_execution

        def _utc_gmtime(iso_str):
            ts = calendar.timegm(time.strptime(iso_str, "%Y-%m-%dT%H:%M:%SZ"))
            return time.gmtime(ts)

        def _run_at(iso_str, key):
            fake_struct = _utc_gmtime(iso_str)
            with patch("chaosmind.collab.execution_lifecycle.time.gmtime",
                       return_value=fake_struct):
                return create_execution(
                    self.svc.db, project_reference=project["id"],
                    actor_id=owner_id, domain="engineering",
                    request={"data": "run"}, idempotency_key=key,
                )

        # Month 1 (2027-06): first operation allowed, same-month second blocked.
        jun_row = _run_at("2027-06-15T12:00:00Z", "k0")
        self.assertIn("id", jun_row)
        self.assertEqual(jun_row["created_at"], "2027-06-15T12:00:00Z")
        with self.assertRaises(ValidationError) as ctx_same:
            _run_at("2027-06-28T23:59:59Z", "k0_same_month")
        self.assertIn("operation limit", str(ctx_same.exception))
        self.assertIn("current usage 1", str(ctx_same.exception))

        # Following month (2027-07): quota resets and new operation is allowed.
        row = _run_at("2027-07-01T00:00:00Z", "k1")
        self.assertIn("id", row)
        self.assertEqual(row["created_at"], "2027-07-01T00:00:00Z")

        # December -> January year boundary (2027-12 -> 2028-01).
        dec_row = _run_at("2027-12-31T23:59:59Z", "k_dec")
        self.assertEqual(dec_row["created_at"], "2027-12-31T23:59:59Z")
        with self.assertRaises(ValidationError) as ctx_dec:
            _run_at("2027-12-31T23:59:59Z", "k_dec_same_month")
        self.assertIn("operation limit", str(ctx_dec.exception))
        jan_row = _run_at("2028-01-01T00:00:00Z", "k_jan")
        self.assertEqual(jan_row["created_at"], "2028-01-01T00:00:00Z")

        # Leap-year February -> March boundary (2028-02-29 -> 2028-03-01).
        leap_row = _run_at("2028-02-29T12:00:00Z", "k_leap")
        self.assertEqual(leap_row["created_at"], "2028-02-29T12:00:00Z")
        with self.assertRaises(ValidationError) as ctx_leap:
            _run_at("2028-02-29T23:59:59Z", "k_leap_same_month")
        self.assertIn("operation limit", str(ctx_leap.exception))
        mar_row = _run_at("2028-03-01T00:00:00Z", "k_mar")
        self.assertEqual(mar_row["created_at"], "2028-03-01T00:00:00Z")

        # Existing usage history from earlier months remains intact after resets.
        with self.svc.db.connect() as conn:
            history = conn.execute(
                "SELECT id, created_at FROM workflow_executions "
                "WHERE project_id = ? ORDER BY created_at ASC",
                (project["id"],),
            ).fetchall()
        self.assertEqual(len(history), 6)
        self.assertEqual(
            [r[1] for r in history],
            [
                "2027-06-15T12:00:00Z",
                "2027-07-01T00:00:00Z",
                "2027-12-31T23:59:59Z",
                "2028-01-01T00:00:00Z",
                "2028-02-29T12:00:00Z",
                "2028-03-01T00:00:00Z",
            ],
        )

    def test_08_usage_endpoint(self):
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        token = owner["token"]
        org = self.svc.create_organization(owner_id, "Org")
        project = self.svc.create_project(owner_id, "Proj", "proj3",
                                          visibility="public", org_id=org["id"])
        from chaosmind.collab.execution_lifecycle import create_execution
        create_execution(self.svc.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k0")
        status, headers, body = self.api.dispatch(
            "GET", "/api/usage",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["seats_used"], 1)
        self.assertEqual(data["seats_limit"], 5)
        self.assertEqual(data["operations_used"], 1)
        self.assertEqual(data["operations_limit"], 50)
        starter_plan = get_plan(self.db, "starter")
        self.assertEqual(starter_plan["limits"].get("max_operations_per_month"), 100)
        free_plan = get_plan(self.db, "free")
        self.assertEqual(free_plan["limits"].get("max_operations_per_month"), 50)
        self.assertIn("organizations", data)
        self.assertEqual(data["organizations"][0]["seats_used"], 1)
        self.assertEqual(data["organizations"][0]["operations_used"], 1)

    def test_09_price_and_limits_after_set(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(self._args(plan_command="set", price=19.0,
                                     max_seats=5, max_operations_per_month=100))
        self.assertEqual(rc, 0)
        plan = get_plan(self.db, "starter")
        self.assertEqual(plan["price_amount"], 19.0)
        self.assertEqual(plan["limits"].get("max_seats"), 5)
        self.assertEqual(plan["limits"].get("max_operations_per_month"), 100)
