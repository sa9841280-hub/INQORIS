"""Tests for Round 111 onboarding and usage warnings."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.execution_lifecycle import create_execution, run_execution
from chaosmind.collab.service import PlatformService


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p111-onb-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        self.addCleanup(self.svc.close)
        self.api = PlatformAPI(self.svc)
        reg = self.svc.register("alice", "alice@example.com", "password123")
        self.actor = reg["user"]["id"]
        self.org = None
        self.project = None

    def _onboarding(self):
        return self.svc.get_onboarding(self.actor)

    def _run_one(self, project_ref, key):
        row = create_execution(
            self.svc.db, project_reference=project_ref, actor_id=self.actor,
            domain="engineering", request={}, idempotency_key=key)
        result = run_execution(self.svc.db, execution_id=row["id"])
        self.assertEqual(result["status"], "succeeded")
        return result

    def test_01_five_onboarding_states(self):
        self.assertEqual(self._onboarding()["next_step"], "create_organization")

        self.org = self.svc.create_organization(self.actor, "Acme")
        self.assertEqual(self._onboarding()["next_step"], "create_project")

        self.project = self.svc.create_project(
            self.actor, "First", org_id=self.org["id"])
        self.assertEqual(self._onboarding()["next_step"], "run_first_operation")

        self._run_one(self.project["slug"], "op-1")
        self.assertEqual(self._onboarding()["next_step"], "review_plan")

        self.svc.activate_subscription(self.actor, self.org["slug"], test_mode=True)
        self.assertEqual(self._onboarding()["next_step"], "set_up")
        self.assertIn("You are set up", self._onboarding()["next_step_text"])

    def test_02_warning_at_eighty_percent(self):
        from chaosmind.collab.plans import update_plan
        # Free default is 50 ops/month; set 100 to test the 80% warning threshold.
        update_plan(self.svc.db, max_operations_per_month=100)
        org = self.svc.create_organization(self.actor, "Acme")
        project = self.svc.create_project(self.actor, "First", org_id=org["id"])
        self.svc.activate_subscription(self.actor, org["slug"], test_mode=True)

        for i in range(79):
            self._run_one(project["slug"], "op-%d" % i)
        usage = self.svc.get_usage(self.actor)
        self.assertFalse(usage["operations_warning"])
        self.assertFalse(usage["operation_warning"])
        self.assertNotIn("close to your monthly operation limit", usage["warnings"])

        self._run_one(project["slug"], "op-79")
        usage = self.svc.get_usage(self.actor)
        self.assertTrue(usage["operations_warning"])
        self.assertTrue(usage["operation_warning"])
        self.assertIn("close to your monthly operation limit", usage["warnings"])

    def test_03_warning_absent_without_subscription(self):
        from chaosmind.collab.plans import update_plan
        # Free default is 50 ops/month; set 100 to test the 80% warning threshold.
        update_plan(self.svc.db, max_operations_per_month=100)
        org = self.svc.create_organization(self.actor, "Acme")
        project = self.svc.create_project(self.actor, "First", org_id=org["id"])
        for i in range(80):
            self._run_one(project["slug"], "op-%d" % i)
        usage = self.svc.get_usage(self.actor)
        self.assertFalse(usage["operations_warning"])
        self.assertFalse(usage["operation_warning"])
        self.assertEqual(usage["warnings"], [])

    def test_04_onboarding_endpoint_requires_session(self):
        status, headers, body = self.api.dispatch("GET", "/api/onboarding")
        self.assertEqual(status, 401)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("error", data)


if __name__ == "__main__":
    unittest.main()
