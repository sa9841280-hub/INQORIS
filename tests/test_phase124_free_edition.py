"""Round 124 free edition tests."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.db import Database
from chaosmind.collab.errors import ConflictError, ValidationError
from chaosmind.collab.plans import get_plan
from chaosmind.collab.service import PlatformService


class TestPhase124FreeEdition(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p124-")
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.db = Database(self.db_path)
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        self.addCleanup(self.svc.close)
        self.addCleanup(self.db.close)
        self.api = PlatformAPI(self.svc)

    def test_free_plan_is_default_for_new_database(self):
        plan = get_plan(self.db)
        self.assertEqual(plan["id"], "free")
        self.assertEqual(plan["name"], "Free")

    def test_free_plan_has_no_price_or_payment_fields(self):
        plan = get_plan(self.db)
        self.assertEqual(plan["price_amount"], 0)
        self.assertNotIn("payment_provider", plan)
        self.assertNotIn("card", plan)
        self.assertNotIn("expires_at", plan)

    def test_limits_are_enforced_like_before(self):
        reg = self.svc.register("owner", "owner@example.com", "password123")
        uid = reg["user"]["id"]
        for i in range(5):
            self.svc.create_api_key_for_actor(uid, "key-%d" % i)
        with self.assertRaises(ValidationError):
            self.svc.create_api_key_for_actor(uid, "key-5")

    def test_plans_api_reports_free_edition(self):
        status, headers, body = self.api.dispatch("GET", "/api/v1/plans")
        self.assertEqual(status, 200)
        import json
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["plans"][0]["id"], "free")
        self.assertEqual(data["plans"][0]["price_amount"], 0)

    def test_onboarding_appears_once_for_fresh_install(self):
        self.assertTrue(self.svc.get_setup_state()["setup_required"])
        reg = self.svc.register("owner", "owner@example.com", "password123")
        self.assertFalse(self.svc.get_setup_state()["setup_required"])

    def test_onboarding_cannot_be_replayed_to_overwrite_owner(self):
        self.svc.register("owner", "owner@example.com", "password123")
        with self.assertRaises(ConflictError):
            self.svc.register("owner", "owner@example.com", "password123")
        self.assertEqual(self.svc.get_setup_state()["owner_count"], 1)

    def test_privacy_page_states_no_telemetry(self):
        from pathlib import Path
        text = (Path(__file__).resolve().parents[1] / "docs" / "PRIVACY.md").read_text(encoding="utf-8")
        self.assertIn("no telemetry", text.lower())

    def test_cli_default_plan_is_free(self):
        import argparse
        import contextlib
        import io
        import json

        from chaosmind.cli import cmd_plan

        args = argparse.Namespace(db=self.db_path, plan_command="show", json=True)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_plan(args)
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["plans"][0]["id"], "free")

    def test_tester_guide_exists_and_names_unsigned_warning(self):
        from pathlib import Path
        path = Path(__file__).resolve().parents[1] / "docs" / "TESTER_GUIDE.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        self.assertIn("Unknown publisher", text)


if __name__ == "__main__":
    unittest.main()
