"""Phase 19.5.20 test proving ``workflow_execution_keys.id`` is populated.

Real SQLite file and real migrations. No mocks.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_20_execution_key_id -v
"""
from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.workflow_execution import start_execution


class ExecutionKeyIdTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-20-keyid-", ignore_cleanup_errors=True
        )
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(os.path.join(self.tmp.name, "platform.db"))
        self.addCleanup(self.db.close)

    def test_start_execution_stores_non_null_unique_id(self):
        status1, id1 = start_execution(
            self.db,
            scope_id="proj-a",
            execution_type="workflow",
            idempotency_key="key-1",
            request_data={"seed": 1},
        )
        status2, id2 = start_execution(
            self.db,
            scope_id="proj-a",
            execution_type="workflow",
            idempotency_key="key-2",
            request_data={"seed": 2},
        )
        self.assertEqual(status1, "new")
        self.assertEqual(status2, "new")

        rows = {
            row["key"]: row["id"]
            for row in self.db.conn.execute(
                "SELECT key, id FROM workflow_execution_keys ORDER BY key"
            ).fetchall()
        }
        self.assertEqual(len(rows), 2)
        for key, stored_id in rows.items():
            self.assertIsNotNone(stored_id, key)
            self.assertIsInstance(stored_id, str, key)
            self.assertTrue(stored_id.strip(), key)
        self.assertEqual(rows["key-1"], id1)
        self.assertEqual(rows["key-2"], id2)
        self.assertNotEqual(rows["key-1"], rows["key-2"])


if __name__ == "__main__":
    unittest.main()
