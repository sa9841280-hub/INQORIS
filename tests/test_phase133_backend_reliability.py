"""Round 133 backend reliability checks."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.errors import ForbiddenError, PlatformError
from chaosmind.collab.execution_lifecycle import (
    create_execution,
    get_execution,
    record_unknown,
    retry_run,
    retry_unknown_execution,
)


def _setup_project(db, admin="user1", member="user2"):
    with db.transaction() as conn:
        for uid, name in ((admin, "admin"), (member, "member")):
            conn.execute(
                "INSERT INTO users (id, username, email, display_name, bio, password_hash, "
                "password_salt, password_iterations, is_active, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, '', 'hash', 'salt', 1, 1, '2026-01-01T00:00:00Z', "
                "'2026-01-01T00:00:00Z')",
                (uid, name, name + "@example.com", name.title()),
            )
        conn.execute(
            "INSERT INTO projects (id, name, slug, owner_id, status, visibility, "
            "created_at, updated_at) VALUES ('p1', 'Test Project', 'test-project', ?, "
            "'active', 'public', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
            (admin,),
        )
        conn.execute(
            "INSERT INTO project_members (project_id, user_id, role, joined_at) "
            "VALUES ('p1', ?, 'admin', '2026-01-01T00:00:00Z')",
            (admin,),
        )
        conn.execute(
            "INSERT INTO project_members (project_id, user_id, role, joined_at) "
            "VALUES ('p1', ?, 'contributor', '2026-01-01T00:00:00Z')",
            (member,),
        )


class TestPhase133BackendReliability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p133-")
        self.db_path = os.path.join(self.tmp, "platform.db")
        self.db = Database(self.db_path)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_unknown_does_not_auto_retry(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k1")
        record_unknown(self.db, execution_id=row["id"], reason="timeout")
        with self.assertRaises(PlatformError):
            retry_run(self.db, execution_id=row["id"], actor_id="user1")
        self.assertEqual(get_execution(self.db, row["id"])["status"], "unknown")

    def test_confirm_requires_permission(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k2")
        record_unknown(self.db, execution_id=row["id"], reason="timeout")
        with self.assertRaises(ForbiddenError):
            retry_unknown_execution(self.db, execution_id=row["id"], actor_id="user2",
                                    confirm=True)

    def test_concurrent_confirm_one_run(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k3")
        record_unknown(self.db, execution_id=row["id"], reason="timeout")

        results = {}

        def worker(i):
            try:
                r = retry_unknown_execution(self.db, execution_id=row["id"],
                                           actor_id="user1", confirm=True)
                results[i] = ("ok", r["status"])
            except Exception as exc:  # noqa: BLE001
                results[i] = ("err", type(exc).__name__)

        t1 = threading.Thread(target=worker, args=(1,))
        t2 = threading.Thread(target=worker, args=(2,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        ok_count = sum(1 for v in results.values() if v[0] == "ok")
        self.assertEqual(ok_count, 1)
        self.assertNotEqual(get_execution(self.db, row["id"])["status"], "unknown")

    def test_retry_attempt_recorded(self):
        _setup_project(self.db)
        row = create_execution(self.db, project_reference="p1", actor_id="user1",
                               domain="engineering", request={}, idempotency_key="k4")
        record_unknown(self.db, execution_id=row["id"], reason="timeout")
        retry_unknown_execution(self.db, execution_id=row["id"], actor_id="user1",
                                confirm=True)
        self.assertGreaterEqual(get_execution(self.db, row["id"])["attempt_count"], 1)


if __name__ == "__main__":
    unittest.main()
