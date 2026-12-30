"""Round 150 Part B: professional global dashboard."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


def _service(tmp):
    return PlatformService(
        db_path=os.path.join(tmp, "platform.db"),
        storage_dir=os.path.join(tmp, "uploads"),
    )


class TestRound150Dashboard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r150-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svc = _service(self.tmp.name)
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.project = self.svc.create_project(self.owner_id, "Proj", "proj", visibility="public")
        self.api = PlatformAPI(self.svc)

    def test_api_aggregates_empty(self):
        ctx = {"actor_id": self.owner_id, "query": {"range": "7d"}, "params": {}, "data": {}}
        status, body = self.api._h_dashboard(ctx)
        self.assertEqual(status, 200)
        self.assertEqual(body["counts"]["projects"], 1)
        self.assertEqual(body["counts"]["executions"], 0)
        self.assertFalse(body["duration_ms"]["measured"])
        self.assertEqual(body["duration_ms"]["median"], None)

    def test_permission_refusal_invalid_range(self):
        ctx = {"actor_id": self.owner_id, "query": {"range": "99d"}, "params": {}, "data": {}}
        status, body = self.api._h_dashboard(ctx)
        self.assertEqual(status, 400)

    def test_permission_isolation(self):
        other = self.svc.register("other", "other@example.com", "password123")
        ctx = {"actor_id": other["user"]["id"], "query": {"range": "7d"}, "params": {}, "data": {}}
        status, body = self.api._h_dashboard(ctx)
        self.assertEqual(status, 200)
        self.assertEqual(body["counts"]["projects"], 0)

    def test_ui_source_no_hardcoded_numbers(self):
        path = os.path.join(os.path.dirname(__file__), "..", "src", "chaosmind",
                            "collab", "static", "dashboard.html")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("not measured", text)
        # panel text is built from API data, not literals
        self.assertNotIn("Projects: 42", text)


if __name__ == "__main__":
    unittest.main()
