"""Round 148 Workstream 2: server-verified desktop session security."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.errors import ForbiddenError, ValidationError
from chaosmind.collab.execution_lifecycle import (
    create_execution, local_unlimited_operations_enabled)
from chaosmind.collab.desktop_session import (
    issue_desktop_session, reset_desktop_sessions, validate_desktop_session)
from chaosmind.collab.plans import update_plan
from chaosmind.collab.service import PlatformService


class TestRound148DesktopSessionSecurity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r148-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.svc = PlatformService(db_path=self.db_path)
        self.addCleanup(self.svc.close)
        self.db = self.svc.db
        self._saved_env = os.environ.get("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS")
        os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
        self.addCleanup(self._restore_env)
        reset_desktop_sessions()
        update_plan(self.db, max_operations_per_month=1)
        owner = self.svc.register("owner", "owner@example.com", "password123")
        self.owner_id = owner["user"]["id"]
        project = self.svc.create_project(self.owner_id, "Proj", "proj",
                                         visibility="public")
        self.project_id = project["id"]
        self.outsider = self.svc.register("outsider", "outsider@example.com",
                                          "password123")
        self.outsider_id = self.outsider["user"]["id"]

    def _restore_env(self):
        os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        if self._saved_env is not None:
            os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = self._saved_env

    def _create(self, key, *, client_ip="127.0.0.1", session=None, actor=None):
        return create_execution(
            self.db, project_reference=self.project_id,
            actor_id=actor or self.owner_id, domain="engineering",
            request={"data": "run"}, idempotency_key=key,
            client_ip=client_ip,
            desktop_session=session.token if session is not None else None,
        )

    def test_01_authenticated_desktop_session_gets_exemption(self):
        session = issue_desktop_session(launcher_pid=os.getpid(), ttl_seconds=300)
        self.assertTrue(validate_desktop_session(session.token))
        self._create("k0", session=session)
        # Would raise if not exempt because the plan limit is 1.
        self._create("k1", session=session)

    def test_02_ordinary_local_client_without_session_gets_no_exemption(self):
        self._create("k0")
        with self.assertRaises(ValidationError):
            self._create("k1")

    def test_03_remote_client_gets_no_exemption_even_with_switch_on(self):
        self._create("k0", client_ip="203.0.113.5")
        with self.assertRaises(ValidationError):
            self._create("k1", client_ip="203.0.113.5")

    def test_04_expired_session_gets_no_exemption(self):
        session = issue_desktop_session(launcher_pid=os.getpid(), ttl_seconds=0)
        self._create("k0", session=session)
        with self.assertRaises(ValidationError):
            self._create("k1", session=session)

    def test_05_server_restart_invalidates_previous_identity(self):
        session = issue_desktop_session(launcher_pid=os.getpid(), ttl_seconds=300)
        reset_desktop_sessions()
        self.assertFalse(validate_desktop_session(session.token))
        self._create("k0", session=session)
        with self.assertRaises(ValidationError):
            self._create("k1", session=session)

    def test_06_unauthorised_project_access_denied_with_exemption_active(self):
        session = issue_desktop_session(launcher_pid=os.getpid(), ttl_seconds=300)
        with self.assertRaises(ForbiddenError):
            create_execution(
                self.db, project_reference=self.project_id,
                actor_id=self.outsider_id, domain="engineering",
                request={"data": "run"}, idempotency_key="x",
                client_ip="127.0.0.1",
                desktop_session=session.token,
            )

    def test_07_usage_records_mark_exactly_exempt_operations(self):
        session = issue_desktop_session(launcher_pid=os.getpid(), ttl_seconds=300)
        self._create("exempt", session=session)
        self._create("normal")
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT idempotency_key, progress_json FROM workflow_executions"
            ).fetchall()
        by_key = {r["idempotency_key"]: r["progress_json"] for r in rows}
        self.assertIn("quota_exempt", by_key["exempt"])
        self.assertNotIn("quota_exempt", by_key["normal"])

    def test_08_shared_and_hosted_operations_stay_accounted_normal(self):
        # A loopback client without a desktop session is still a normal,
        # accounted operation even when the switch is on.
        self._create("shared-hosted")
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT progress_json FROM workflow_executions "
                "WHERE idempotency_key = ?", ("shared-hosted",)).fetchone()
        self.assertNotIn("quota_exempt", row["progress_json"] or "")

    def test_09_switch_off_restores_original_behaviour(self):
        os.environ.pop("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", None)
        session = issue_desktop_session(launcher_pid=os.getpid(), ttl_seconds=300)
        self._create("k0", session=session)
        with self.assertRaises(ValidationError):
            self._create("k1", session=session)


if __name__ == "__main__":
    unittest.main()
