"""Round 173 regression tests: GET /api/settings works for an organization owner.

The Settings page used to fail with HTTP 500 because the member query selected
``om.id`` (no such column) and filtered on ``om.organization_id`` (the real
column is ``om.org_id``). ``organization_members`` has a composite primary key
(org_id, user_id); the schema is correct and is not changed here.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from chaosmind.collab.server import create_server


class Round173SettingsOrgOwnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r173-settings-")
        self.addCleanup(self.tmp.cleanup)
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _stop(self):
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        try:
            self.httpd.server_close()
        except Exception:
            pass
        self.thread.join(timeout=5)
        try:
            self.svc.close()
        except Exception:
            pass

    def _json(self, method, path, body=None, token=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with self.opener.open(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def _get_text(self, path):
        with self.opener.open(self.base + path) as resp:
            return resp.status, resp.read().decode("utf-8")

    def _register_owner(self):
        status, reg = self._json("POST", "/api/auth/register", {
            "username": "orgowner", "email": "orgowner@example.com",
            "password": "Password123!", "display_name": "Org Owner"})
        self.assertIn(status, (200, 201), reg)
        token = reg["token"]
        status, org = self._json("POST", "/api/organizations", {
            "name": "Owner Org", "slug": "owner-org"}, token=token)
        self.assertIn(status, (200, 201), org)
        return token, reg["user"], org

    def test_get_settings_returns_200_for_org_owner(self):
        token, user, org = self._register_owner()
        status, body = self._json("GET", "/api/settings", token=token)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["user"]["username"], "orgowner")
        self.assertEqual(body["user"]["display_name"], "Org Owner")
        self.assertEqual(body["user"]["email"], "orgowner@example.com")
        self.assertEqual(body["plan"]["name"], "Free")
        self.assertIn("operations", body["usage"])
        self.assertIn("seats", body["usage"])
        self.assertIn("api_keys", body["usage"])
        self.assertIsInstance(body["storage_location"], str)
        self.assertIn("two_factor_enabled", body)
        self.assertIsInstance(body["sessions"], list)
        members = body["members"]
        self.assertEqual(len(members), 1, members)
        member = members[0]
        self.assertEqual(member["id"], user["id"])
        self.assertEqual(member["user_id"], user["id"])
        self.assertEqual(member["username"], "orgowner")
        self.assertEqual(member["email"], "orgowner@example.com")
        self.assertEqual(member["role"], "owner")
        self.assertEqual(member["organization"], org["name"])

    def test_get_settings_without_org_still_returns_200(self):
        status, reg = self._json("POST", "/api/auth/register", {
            "username": "noorg", "email": "noorg@example.com",
            "password": "Password123!", "display_name": "No Org"})
        self.assertIn(status, (200, 201), reg)
        status, body = self._json("GET", "/api/settings", token=reg["token"])
        self.assertEqual(status, 200, body)
        self.assertEqual(body["members"], [])

    def test_settings_and_security_routes_serve_shell_with_sidebar(self):
        for path in ("/settings", "/settings.html", "/security"):
            status, html = self._get_text(path)
            self.assertEqual(status, 200, path)
            self.assertIn('id="sidebar"', html, path)
            self.assertIn('id="view-settings"', html, path)
            self.assertIn('id="concurrency_value"', html, path)
            self.assertIn('aria-label="Operations at once"', html, path)

    def test_settings_payload_has_no_password_or_hash(self):
        token, _user, _org = self._register_owner()
        _status, body = self._json("GET", "/api/settings", token=token)
        text = json.dumps(body).lower()
        self.assertNotIn("password_hash", text)
        self.assertNotIn("password_salt", text)
        self.assertNotIn("password_iterations", text)


if __name__ == "__main__":
    unittest.main()
