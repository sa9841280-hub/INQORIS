"""Tests for the Phase 19.5.41 metrics endpoint."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

import chaosmind
from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


class MetricsEndpointTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="metrics41")
        self.tmp = tmp
        self.svc = PlatformService(
            db_path=os.path.join(tmp.name, "platform.db"),
            storage_dir=os.path.join(tmp.name, "uploads"),
        )
        reg = self.svc.register("metricsuser", "metrics@example.com", "password123")
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _get(self, path, token=None):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        return self.api.dispatch("GET", path, headers=headers)

    def test_01_requires_session(self):
        status, _, body = self._get("/api/v1/metrics")
        self.assertEqual(status, 401)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("error", data)

    def test_02_authenticated_returns_schema_and_package_version(self):
        status, _, body = self._get("/api/v1/metrics", token=self.token)
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["schema_version"], 36)
        self.assertEqual(data["package_version"], chaosmind.__version__)
        self.assertIn("uptime_seconds", data)
        self.assertIn("database", data)
        self.assertIn("rate_limiter", data)
        self.assertIn("sandbox", data)
        self.assertIn("email", data)

    def test_03_counts_move_after_user_org_project(self):
        status, _, body = self._get("/api/v1/metrics", token=self.token)
        before = json.loads(body.decode("utf-8"))["database"]
        reg2 = self.svc.register("metricsuser2", "metrics2@example.com", "password123")
        org = self.svc.create_organization(reg2["user"]["id"], "Metrics Org")
        proj = self.svc.create_project(reg2["user"]["id"], "Metrics Project")
        status, _, body = self._get("/api/v1/metrics", token=self.token)
        after = json.loads(body.decode("utf-8"))["database"]
        self.assertEqual(after["users"], before["users"] + 1)
        self.assertEqual(after["organizations"], before["organizations"] + 1)
        self.assertEqual(after["projects"], before["projects"] + 1)

    def test_04_no_email_or_token_shaped_string(self):
        status, _, body = self._get("/api/v1/metrics", token=self.token)
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertNotIn("metrics@example.com", text)
        self.assertNotIn(self.token, text)
        import re
        # no email address anywhere
        self.assertNotRegex(text, r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
        # the issued session token must not appear
        self.assertNotIn(self.token, text)


if __name__ == "__main__":
    unittest.main()
