import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.operations_code_review import CodeReviewStaticOperation
from chaosmind.collab.security import user_key_dir
from chaosmind.collab.server import create_server
from chaosmind.collab.service import PlatformService


class TestPhase115SecurityCloseout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p115-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.svc = PlatformService(db_path=self.db_path)
        self.addCleanup(self.svc.close)
        self.api = PlatformAPI(self.svc)

    def _restore_env(self, name, old):
        if old is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = old

    def test_login_body_over_64kib_returns_413(self):
        body = b'{"username":"x","password":"' + b"a" * 70000 + b'"}'
        status, _h, data = self.api.dispatch(
            "POST", "/api/auth/login", body=body,
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 413)
        payload = json.loads(data)
        self.assertEqual(payload["error"]["code"], "payload_too_large")

    def test_normal_route_body_over_2mib_returns_413(self):
        body = b'{"x":"' + b"a" * (2 * 1024 * 1024 + 10) + b'"}'
        status, _h, data = self.api.dispatch(
            "POST", "/api/projects", body=body,
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 413)
        payload = json.loads(data)
        self.assertEqual(payload["error"]["code"], "payload_too_large")

    def test_deep_json_returns_400(self):
        obj = {}
        cur = obj
        for _ in range(40):
            cur["a"] = {}
            cur = cur["a"]
        cur["x"] = 1
        raw = json.dumps({"data": obj}).encode()
        status, _h, data = self.api.dispatch(
            "POST", "/api/auth/register", body=raw,
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        payload = json.loads(data)
        self.assertEqual(payload["error"]["code"], "json_too_deep")

    def test_large_json_array_returns_400(self):
        raw = json.dumps({"items": list(range(10001))}).encode()
        status, _h, data = self.api.dispatch(
            "POST", "/api/auth/register", body=raw,
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        payload = json.loads(data)
        self.assertEqual(payload["error"]["code"], "json_too_many_elements")

    def test_login_lockout_store_error_returns_429_generic(self):
        svc = self.svc
        svc.register("alice", "alice@example.com", "password1")
        with patch.object(
                svc, "_check_login_lock",
                side_effect=sqlite3.OperationalError("boom")):
            body = json.dumps(
                {"identifier": "alice", "password": "password1"}).encode()
            status, _h, data = self.api.dispatch(
                "POST", "/api/auth/login", body=body,
                headers={"Content-Type": "application/json"})
        self.assertEqual(status, 429)
        payload = json.loads(data)
        self.assertEqual(payload["error"]["code"], "rate_limited")
        self.assertEqual(
            payload["error"]["message"], "too many failed login attempts; try again later")
        self.assertNotIn("alice", json.dumps(payload))

    def test_env_override_request_bytes(self):
        old = os.environ.get("CHAOSMIND_MAX_REQUEST_BYTES")
        os.environ["CHAOSMIND_MAX_REQUEST_BYTES"] = "1024"
        self.addCleanup(self._restore_env, "CHAOSMIND_MAX_REQUEST_BYTES", old)
        body = b"x" * 2000
        status, _h, data = self.api.dispatch(
            "POST", "/api/projects", body=body,
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 413)
        payload = json.loads(data)
        self.assertEqual(payload["error"]["code"], "payload_too_large")

    def test_env_override_json_depth(self):
        old = os.environ.get("CHAOSMIND_JSON_MAX_DEPTH")
        os.environ["CHAOSMIND_JSON_MAX_DEPTH"] = "2"
        self.addCleanup(self._restore_env, "CHAOSMIND_JSON_MAX_DEPTH", old)
        raw = json.dumps({"a": {"b": {"c": 1}}}).encode()
        status, _h, data = self.api.dispatch(
            "POST", "/api/auth/register", body=raw,
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        payload = json.loads(data)
        self.assertEqual(payload["error"]["code"], "json_too_deep")

    def test_env_override_json_items(self):
        old = os.environ.get("CHAOSMIND_JSON_MAX_ITEMS")
        os.environ["CHAOSMIND_JSON_MAX_ITEMS"] = "2"
        self.addCleanup(self._restore_env, "CHAOSMIND_JSON_MAX_ITEMS", old)
        raw = json.dumps({"items": [1, 2, 3]}).encode()
        status, _h, data = self.api.dispatch(
            "POST", "/api/auth/register", body=raw,
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        payload = json.loads(data)
        self.assertEqual(payload["error"]["code"], "json_too_many_elements")

    def test_wildcard_origin_rejected_at_startup(self):
        old = os.environ.get("CHAOSMIND_ALLOWED_ORIGINS")
        os.environ["CHAOSMIND_ALLOWED_ORIGINS"] = "https://example.com,*"
        self.addCleanup(self._restore_env, "CHAOSMIND_ALLOWED_ORIGINS", old)
        with self.assertRaises(ValueError) as ctx:
            create_server(db_path=self.db_path, host="127.0.0.1", port=0,
                         access_log=False)
        self.assertIn("*", str(ctx.exception))

    def test_exact_origin_accepted(self):
        old = os.environ.get("CHAOSMIND_ALLOWED_ORIGINS")
        os.environ["CHAOSMIND_ALLOWED_ORIGINS"] = "https://example.com"
        self.addCleanup(self._restore_env, "CHAOSMIND_ALLOWED_ORIGINS", old)
        httpd, svc = create_server(db_path=self.db_path, host="127.0.0.1",
                                   port=0, access_log=False)
        self.addCleanup(httpd.server_close)
        self.addCleanup(svc.close)
        from chaosmind.collab.server import _allowed_origins
        self.assertIn("https://example.com", _allowed_origins())

    def test_analysis_root_defaults_to_user_data_folder(self):
        old_local = os.environ.get("LOCALAPPDATA")
        old_xdg = os.environ.get("XDG_DATA_HOME")
        os.environ["LOCALAPPDATA"] = self.tmp.name
        os.environ["XDG_DATA_HOME"] = self.tmp.name
        self.addCleanup(self._restore_env, "LOCALAPPDATA", old_local)
        self.addCleanup(self._restore_env, "XDG_DATA_HOME", old_xdg)
        data_dir = os.path.dirname(user_key_dir())
        os.makedirs(data_dir, exist_ok=True)
        op = CodeReviewStaticOperation()
        result = op.run({}, {})
        self.assertEqual(
            result["provenance"]["root"],
            os.path.realpath(data_dir))

    def test_analysis_root_outside_allowed_base_refused(self):
        base = os.path.join(self.tmp.name, "allowed")
        outside = os.path.join(self.tmp.name, "outside")
        os.makedirs(base, exist_ok=True)
        os.makedirs(outside, exist_ok=True)
        old_roots = os.environ.get("CHAOSMIND_ANALYSIS_ROOTS")
        old_root = os.environ.get("CHAOSMIND_ANALYSIS_ROOT")
        os.environ["CHAOSMIND_ANALYSIS_ROOTS"] = base
        os.environ.pop("CHAOSMIND_ANALYSIS_ROOT", None)
        self.addCleanup(self._restore_env, "CHAOSMIND_ANALYSIS_ROOTS", old_roots)
        self.addCleanup(self._restore_env, "CHAOSMIND_ANALYSIS_ROOT", old_root)
        op = CodeReviewStaticOperation()
        with self.assertRaises(ValueError) as ctx:
            op.run({}, {"root": outside})
        self.assertIn("outside the allowed", str(ctx.exception))

    def test_analysis_root_inside_allowed_base_works(self):
        base = os.path.join(self.tmp.name, "allowed")
        os.makedirs(base, exist_ok=True)
        old_roots = os.environ.get("CHAOSMIND_ANALYSIS_ROOTS")
        os.environ["CHAOSMIND_ANALYSIS_ROOTS"] = base
        self.addCleanup(self._restore_env, "CHAOSMIND_ANALYSIS_ROOTS", old_roots)
        op = CodeReviewStaticOperation()
        self.assertEqual(op.validate({"root": base}), [])
        result = op.run({}, {"root": base})
        self.assertEqual(result["provenance"]["root"], os.path.realpath(base))


if __name__ == "__main__":
    unittest.main()
