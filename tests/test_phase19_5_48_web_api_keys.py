"""Phase 19.5.48 web API keys guard tests."""

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.server import STATIC_DIR, STATIC_FILES
from chaosmind.collab.service import PlatformService


def _read_static(url_path):
    filename = STATIC_FILES[url_path][0]
    with open(STATIC_DIR / filename, "r", encoding="utf-8") as fh:
        return fh.read()


class WebApiKeysGuardTests(unittest.TestCase):
    def test_01_index_html_contains_section_and_controls(self):
        html = _read_static("/")
        self.assertIn('id="view-apikeys"', html)
        self.assertIn('id="create-api-key-form"', html)
        self.assertIn('id="api-keys-list"', html)
        self.assertIn('id="new-api-key-value"', html)
        self.assertIn('id="create-api-key-result"', html)
        self.assertIn("will not be shown again", html)

    def test_02_app_js_wires_real_routes(self):
        js = _read_static("/static/app.js")
        self.assertIn('api("/api/auth/api-keys")', js)
        self.assertIn('api("/api/auth/api-keys", {method: "POST"', js)
        self.assertIn('api("/api/auth/api-keys/"', js)
        self.assertIn('method: "DELETE"', js)

    def test_03_list_response_has_no_key_or_hash(self):
        with tempfile.TemporaryDirectory(prefix="p19-5-48-", ignore_cleanup_errors=True) as tmp:
            svc = PlatformService(db_path=os.path.join(tmp, "platform.db"))
            try:
                reg = svc.register("alice", "alice@example.com", "Password123!")
                svc.create_api_key(actor_id=None, user_email="alice@example.com",
                                  name="web", scope="read")
                api = PlatformAPI(svc)
                status, _h, body = api.dispatch(
                    "GET", "/api/auth/api-keys",
                    headers={"Authorization": "Bearer " + reg["token"]})
                self.assertEqual(status, 200)
                payload = json.loads(body)
                self.assertIn("keys", payload)
                for key in payload["keys"]:
                    self.assertNotIn("key", key)
                    self.assertNotIn("key_hash", key)
                    self.assertIn("prefix", key)
            finally:
                svc.close()


    def test_04_app_js_revoke_uses_confirmation_and_marks_revoked(self):
        js = _read_static("/static/app.js")
        self.assertIn("window.confirm(", js)
        self.assertIn('status: ', js)

    def test_05_revoked_key_shows_revoked_at_in_list(self):
        with tempfile.TemporaryDirectory(prefix="p19-5-48-", ignore_cleanup_errors=True) as tmp:
            svc = PlatformService(db_path=os.path.join(tmp, "platform.db"))
            try:
                reg = svc.register("alice", "alice@example.com", "Password123!")
                created = svc.create_api_key(actor_id=reg["user"]["id"], user_email="alice@example.com",
                                           name="web", scope="read")
                svc.revoke_api_key_for_actor(reg["user"]["id"], created["prefix"])
                api = PlatformAPI(svc)
                status, _h, body = api.dispatch(
                    "GET", "/api/auth/api-keys",
                    headers={"Authorization": "Bearer " + reg["token"]})
                self.assertEqual(status, 200)
                payload = json.loads(body)
                key = payload["keys"][0]
                self.assertIsNotNone(key["revoked_at"])
            finally:
                svc.close()



if __name__ == "__main__":
    unittest.main()
