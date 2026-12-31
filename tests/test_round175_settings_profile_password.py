"""Focused regression tests for _h_settings_profile password verification.

Ported from Round 175 (commit 6f497a4, Defect A2) without UI-only assertions.
Verifies that POST /api/settings/profile checks current_password in constant
time before any profile write or activity event, including display-name-only
saves.
"""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


class TestRound175SettingsProfilePassword(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r175-profile-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svc = PlatformService(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        self.addCleanup(self.svc.close)
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.api = PlatformAPI(self.svc)

    def _ctx(self, actor_id=None, body=None, params=None):
        return {
            "actor_id": actor_id or self.owner_id,
            "query": {},
            "params": params or {},
            "body": body or {},
            "data": {},
        }

    def _activity_count(self):
        with self.svc.db.transaction() as conn:
            return conn.execute(
                "SELECT COUNT(*) AS n FROM activity_events WHERE actor_id = ?",
                (self.owner_id,),
            ).fetchone()["n"]

    def test_profile_wrong_password_is_403_with_no_change_and_no_activity(self):
        before_rows = self._activity_count()
        status, body = self.api._h_settings_profile(self._ctx(body={
            "display_name": "Changed Name",
            "current_password": "wrong-password",
        }))
        self.assertEqual(status, 403)
        self.assertEqual(body["error"]["code"], "unauthorized")
        _, settings = self.api._h_settings_get(self._ctx())
        self.assertNotEqual(settings["user"]["display_name"], "Changed Name")
        self.assertEqual(self._activity_count(), before_rows)

    def test_profile_empty_password_is_403_with_no_change_and_no_activity(self):
        before_rows = self._activity_count()
        status, body = self.api._h_settings_profile(self._ctx(body={
            "display_name": "Empty Password Name",
            "current_password": "",
        }))
        self.assertEqual(status, 403)
        self.assertEqual(body["error"]["code"], "unauthorized")
        _, settings = self.api._h_settings_get(self._ctx())
        self.assertNotEqual(settings["user"]["display_name"], "Empty Password Name")
        self.assertEqual(self._activity_count(), before_rows)

    def test_profile_missing_password_stays_400(self):
        before_rows = self._activity_count()
        status, _body = self.api._h_settings_profile(self._ctx(body={
            "display_name": "No Password",
        }))
        self.assertEqual(status, 400)
        _, settings = self.api._h_settings_get(self._ctx())
        self.assertNotEqual(settings["user"]["display_name"], "No Password")
        self.assertEqual(self._activity_count(), before_rows)

    def test_profile_email_wrong_password_is_403_with_no_change_and_no_activity(self):
        before_rows = self._activity_count()
        status, body = self.api._h_settings_profile(self._ctx(body={
            "display_name": "New Display",
            "email": "new@example.com",
            "current_password": "wrong-password",
        }))
        self.assertEqual(status, 403)
        self.assertEqual(body["error"]["code"], "unauthorized")
        _, settings = self.api._h_settings_get(self._ctx())
        self.assertNotEqual(settings["user"]["display_name"], "New Display")
        self.assertEqual(settings["user"]["email"], "owner@example.com")
        self.assertEqual(self._activity_count(), before_rows)

    def test_profile_correct_password_returns_200_and_updates_display_name(self):
        status, _body = self.api._h_settings_profile(self._ctx(body={
            "display_name": "Changed Name",
            "current_password": "password123",
        }))
        self.assertEqual(status, 200)
        _, settings = self.api._h_settings_get(self._ctx())
        self.assertEqual(settings["user"]["display_name"], "Changed Name")

    def test_profile_correct_password_returns_200_and_updates_email_and_name(self):
        status, _body = self.api._h_settings_profile(self._ctx(body={
            "display_name": "Updated Owner",
            "email": "updated@example.com",
            "current_password": "password123",
        }))
        self.assertEqual(status, 200)
        _, settings = self.api._h_settings_get(self._ctx())
        self.assertEqual(settings["user"]["display_name"], "Updated Owner")
        self.assertEqual(settings["user"]["email"], "updated@example.com")


if __name__ == "__main__":
    unittest.main()
