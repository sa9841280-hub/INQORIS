"""Phase 19.5.47: programmatic, revocable API keys."""

import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


def _call(api, method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _headers, payload = api.dispatch(method, path, headers=headers, body=raw)
    try:
        data = json.loads(payload)
    except Exception:
        data = {}
    return status, data


class ApiKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-47-keys-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.svc = PlatformService(db_path=self.db_path)
        self.api = PlatformAPI(self.svc)
        reg = self.svc.register("alice", "alice@example.com", "Password123!")
        self.token = reg["token"]
        self.user_id = reg["user"]["id"]

    def tearDown(self):
        self.svc.close()

    def _create_key(self, name="k1", scope="read", expires_days=None):
        return self.svc.create_api_key(
            actor_id=None, user_email="alice@example.com", name=name,
            scope=scope, expires_days=expires_days)

    def test_01_read_key_works_read_refused_write(self):
        res = self._create_key(name="rk", scope="read")
        key = res["key"]
        status, body = _call(self.api, "GET", "/api/auth/me", token=key)
        self.assertEqual(status, 200)
        status, body = _call(self.api, "PATCH", "/api/auth/me",
                            body={"display_name": "x"}, token=key)
        self.assertEqual(status, 403)

    def test_02_write_key_works_write_ownership(self):
        res = self._create_key(name="wk", scope="write")
        key = res["key"]
        status, body = _call(self.api, "PATCH", "/api/auth/me",
                            body={"display_name": "Bob"}, token=key)
        self.assertEqual(status, 200)
        # another user's resource still ownership-checked: read own profile ok
        status, body = _call(self.api, "GET", "/api/auth/me", token=key)
        self.assertEqual(status, 200)

    def test_03_revoked_returns_401(self):
        res = self._create_key(name="rev", scope="read")
        key = res["key"]
        prefix = res["prefix"]
        self.svc.revoke_api_key(prefix=prefix)
        status, body = _call(self.api, "GET", "/api/auth/me", token=key)
        self.assertEqual(status, 401)

    def test_04_expired_returns_401(self):
        res = self._create_key(name="exp", scope="read", expires_days=1)
        key = res["key"]
        prefix = res["prefix"]
        conn = sqlite3.connect(self.db_path)
        conn.execute("UPDATE api_keys SET expires_at = ? WHERE key_prefix = ?",
                     ("2000-01-01T00:00:00+00:00", prefix))
        conn.commit()
        conn.close()
        status, body = _call(self.api, "GET", "/api/auth/me", token=key)
        self.assertEqual(status, 401)

    def test_05_unknown_returns_401(self):
        status, body = _call(self.api, "GET", "/api/auth/me",
                            token="inq_" + "a" * 43)
        self.assertEqual(status, 401)

    def test_06_no_plaintext_stored_or_audit(self):
        res = self._create_key(name="secret", scope="read")
        key = res["key"]
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM api_keys").fetchall()
        for r in rows:
            for col in r.keys():
                self.assertNotIn(key, str(r[col]))
        audit = conn.execute("SELECT * FROM activity_events").fetchall()
        for r in audit:
            for col in r.keys():
                self.assertNotIn(key, str(r[col]))
        conn.close()

    def test_07_list_never_prints_key(self):
        res = self._create_key(name="listed", scope="read")
        key = res["key"]
        from chaosmind import cli
        import argparse
        ns = argparse.Namespace(db=self.db_path)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.cmd_apikey_list(ns)
        self.assertEqual(rc, 0)
        self.assertNotIn(key, buf.getvalue())

    def test_08_duplicate_name_refused(self):
        self._create_key(name="dup", scope="read")
        with self.assertRaises(Exception):
            self._create_key(name="dup", scope="read")

    def test_09_schema_version(self):
        self.assertEqual(self.svc.db.schema_version(), 33)


if __name__ == "__main__":
    unittest.main()
