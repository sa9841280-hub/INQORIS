"""Round 150/151 Part B: professional global dashboard."""

from __future__ import annotations

import os
import shutil
import subprocess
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
        self.assertEqual(body["duration_ms"]["reason"], "no duration rows")
        self.assertIsNone(body.get("audit_error"))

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

    def test_ui_panels_match_markup(self):
        path = os.path.join(os.path.dirname(__file__), "..", "src", "chaosmind",
                            "collab", "static", "dashboard.js")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        html_path = os.path.join(os.path.dirname(__file__), "..", "src", "chaosmind",
                            "collab", "static", "dashboard.html")
        with open(html_path, encoding="utf-8") as fh:
            markup = fh.read()
        for pid in __import__("re").findall(r"getElementById\('([^']+)'\)", text):
            self.assertIn('id="%s"' % pid, markup, "panel id missing: %s" % pid)
        # no numeric data literals in textContent assignments
        for line in text.splitlines():
            if 'textContent' in line and any(ch.isdigit() for ch in line):
                self.fail("numeric literal in textContent line: %s" % line)

    def test_dashboard_script_executes(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")
        harness = os.path.join(os.path.dirname(__file__), "dashboard_harness.js")
        result = subprocess.run([node, harness], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + "\n" + result.stderr)
        self.assertIn("PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
