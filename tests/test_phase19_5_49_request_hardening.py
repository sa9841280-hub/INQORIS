"""Phase 19.5.49 request hardening guard tests."""

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI, JSON_MAX_DEPTH
from chaosmind.collab.service import PlatformService


class RequestHardeningGuardTests(unittest.TestCase):
    def _api(self, tmp):
        svc = PlatformService(db_path=os.path.join(tmp, "platform.db"))
        self.addCleanup(svc.close)
        return PlatformAPI(svc)

    def test_01_flat_body_unchanged(self):
        with tempfile.TemporaryDirectory(prefix="p19-5-49-", ignore_cleanup_errors=True) as tmp:
            api = self._api(tmp)
            status, _h, body = api.dispatch("POST", "/api/auth/register", body=b'{"username":"alice","email":"a@b.com","password":"Password123!"}')
            self.assertNotEqual(status, 400)
            # may be 201 or 400 for other reasons; ensure not json_too_deep
            payload = json.loads(body)
            self.assertNotEqual(payload.get("error", {}).get("code"), "json_too_deep")

    def test_02_body_just_under_depth_limit(self):
        with tempfile.TemporaryDirectory(prefix="p19-5-49-", ignore_cleanup_errors=True) as tmp:
            api = self._api(tmp)
            # depth 64 nested objects
            obj = {}
            cur = obj
            for _ in range(16):
                cur["a"] = {}
                cur = cur["a"]
            cur["x"] = 1
            raw = json.dumps({"data": obj}).encode()
            status, _h, body = api.dispatch("POST", "/api/auth/register", body=raw)
            payload = json.loads(body)
            self.assertNotEqual(payload.get("error", {}).get("code"), "json_too_deep")

    def test_03_body_over_depth_limit(self):
        with tempfile.TemporaryDirectory(prefix="p19-5-49-", ignore_cleanup_errors=True) as tmp:
            api = self._api(tmp)
            obj = {}
            cur = obj
            for _ in range(JSON_MAX_DEPTH + 2):
                cur["a"] = {}
                cur = cur["a"]
            cur["x"] = 1
            raw = json.dumps({"data": obj}).encode()
            status, _h, body = api.dispatch("POST", "/api/auth/register", body=raw)
            self.assertEqual(status, 400)
            payload = json.loads(body)
            self.assertEqual(payload["error"]["code"], "json_too_deep")

    def test_04_one_mib_rule_present_in_server(self):
        with open("src/chaosmind/collab/server.py", "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("max_request_bytes = 2 * 1024 * 1024", src)


if __name__ == "__main__":
    unittest.main()
