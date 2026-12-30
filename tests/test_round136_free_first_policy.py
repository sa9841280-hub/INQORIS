"""Round 136 free-first local policy tests."""

import os
import tempfile
import unittest
from unittest.mock import patch

from chaosmind.collab.execution_lifecycle import (
    create_execution, local_unlimited_operations_enabled)
from chaosmind.collab.desktop_session import issue_desktop_session
from chaosmind.collab.service import PlatformService
from chaosmind.collab.errors import ValidationError
from chaosmind.collab.plans import update_plan


class FreeFirstPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r136-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.svc = PlatformService(db_path=self.db_path)
        self.addCleanup(self.svc.close)
        self.db = self.svc.db

    def _project(self, owner_id):
        return self.svc.create_project(owner_id, "Proj", "proj",
                                       visibility="public")

    def test_01_quota_enforced_switch_off(self):
        os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self._project(owner_id)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k0")
        with self.assertRaises(ValidationError) as ctx:
            create_execution(self.db, project_reference=project["id"],
                             actor_id=owner_id, domain="engineering",
                             request={"data": "run"}, idempotency_key="k1")
        self.assertIn("operation limit", str(ctx.exception))

    def test_02_quota_not_enforced_switch_on_local(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        self.addCleanup(lambda: os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None))
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self._project(owner_id)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k0",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)
        # second should not raise
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k1",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)

    def test_03_usage_history_still_written_switch_on(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        self.addCleanup(lambda: os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None))
        session = issue_desktop_session(launcher_pid=__import__("os").getpid(), ttl_seconds=300)
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self._project(owner_id)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k0",
                         client_ip="127.0.0.1",
                         desktop_session=session.token)
        count = self.db.conn.execute(
            "SELECT COUNT(*) FROM workflow_executions").fetchone()[0]
        self.assertEqual(count, 1)
        row = self.db.conn.execute(
            "SELECT progress_json FROM workflow_executions").fetchone()
        self.assertIn("quota_exempt", row["progress_json"])

    def test_04_remote_client_counted_and_refused(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        self.addCleanup(lambda: os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None))
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        project = self._project(owner_id)
        create_execution(self.db, project_reference=project["id"],
                         actor_id=owner_id, domain="engineering",
                         request={"data": "run"}, idempotency_key="k0",
                         client_ip="203.0.113.5")
        with self.assertRaises(ValidationError) as ctx:
            create_execution(self.db, project_reference=project["id"],
                             actor_id=owner_id, domain="engineering",
                             request={"data": "run"}, idempotency_key="k1",
                             client_ip="203.0.113.5")
        self.assertIn("operation limit", str(ctx.exception))

    def test_05_switch_off_by_default(self):
        os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        self.assertFalse(local_unlimited_operations_enabled())

    def test_06_seats_unchanged_switch_on(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        self.addCleanup(lambda: os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None))
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        org = self.svc.create_organization(owner_id, "Org")
        # fill 5 seats
        for i in range(4):
            u = self.svc.register("user%02d" % i, "user%02d@example.com" % i, "password123")
            inv = self.svc.invite_org_member(owner_id, org["slug"],
                                             "user%02d@example.com" % i, "viewer")
            self.svc.accept_invitation(u["user"]["id"], inv["token"])
        u5 = self.svc.register("user05", "user05@example.com", "password123")
        inv5 = self.svc.invite_org_member(owner_id, org["slug"],
                                          "user05@example.com", "viewer")
        with self.assertRaises(ValidationError):
            self.svc.accept_invitation(u5["user"]["id"], inv5["token"])

    def test_07_api_keys_unchanged_switch_on(self):
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        self.addCleanup(lambda: os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None))
        owner = self.svc.register("owner", "owner@example.com", "password123")
        owner_id = owner["user"]["id"]
        for i in range(5):
            self.svc.create_api_key_for_actor(owner_id, "key%d" % i, "read")
        with self.assertRaises(ValidationError):
            self.svc.create_api_key_for_actor(owner_id, "key5", "read")


if __name__ == "__main__":
    unittest.main()
