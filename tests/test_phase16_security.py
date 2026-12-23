"""Phase 16 security tests for the developer-facing surface.

The cases here are the ones a developer client can reach: authentication,
tenant isolation, extension registration abuse, resource exhaustion and the
scope of the SDK.
"""

from __future__ import annotations

import copy
import json
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.rate_limit import RateLimiter
from inqoris.sdk import InqorisClient
from tests.phase16_support import (
    EXTERNAL_MANIFEST,
    Phase16HTTPTest,
    Phase16ServiceTest,
)


class AuthenticationBoundaryTests(Phase16HTTPTest):
    def test_required_versioned_routes_reject_a_missing_token(self):
        paths = ["/api/v1/projects", "/api/v1/agents", "/api/v1/orchestrations",
                 "/api/v1/investigations", "/api/v1/auth/me",
                 "/api/v1/jobs", "/api/v1/federation/peers"]
        for path in paths:
            status, headers, payload = self.call("GET", path)
            self.assertEqual(401, status, path)
            self.assertEqual("v1", headers["X-Inqoris-API-Version"])
            self.assertEqual("unauthorized", json.loads(payload)["error"]["code"])

    def test_garbage_token_is_rejected(self):
        status, _headers, payload = self.call(
            "GET", "/api/v1/projects", token="not-a-session")
        self.assertEqual(401, status)
        self.assertEqual("unauthorized", json.loads(payload)["error"]["code"])

    def test_revoked_token_stops_working(self):
        session = self.svc.login("ownerone", "password123")
        token = session["token"]
        self.assertEqual(200, self.call("GET", "/api/v1/auth/me", token=token)[0])
        self.assertEqual(200, self.call("POST", "/api/v1/auth/logout",
                                        token=token, data={})[0])
        status, _headers, _payload = self.call("GET", "/api/v1/auth/me",
                                               token=token)
        self.assertEqual(401, status)

    def test_security_headers_are_present_on_versioned_replies(self):
        status, headers, _payload = self.call("GET", "/api/v1/version")
        self.assertEqual(200, status)
        self.assertEqual("nosniff", headers["X-Content-Type-Options"])
        self.assertEqual("DENY", headers["X-Frame-Options"])
        self.assertEqual("no-store", headers["Cache-Control"])


class TenantIsolationTests(Phase16HTTPTest):
    def test_outsider_cannot_read_a_private_project(self):
        owner_project = self.svc.create_project(self.owner_id, "Private project",
                                                visibility="private")
        outsider = self.svc.register(
            "outsider2", "outsider2@example.com", "password123")
        status, _headers, _payload = self.call(
            "GET", "/api/v1/projects/" + owner_project["id"],
            token=outsider["token"])
        self.assertIn(status, (403, 404))
        self.assertNotEqual(200, status)

    def test_extension_of_another_tenant_is_not_visible(self):
        extension = self.svc.register_extension(
            self.owner_id, self.org_id, EXTERNAL_MANIFEST)["extension"]
        other = self.svc.register(
            "outsider3", "outsider3@example.com", "password123")
        other_org = self.svc.create_organization(other["user"]["id"], "Other org")
        status, _headers, payload = self.call(
            "GET", "/api/v1/organizations/%s/extensions" % other_org["slug"],
            token=other["token"])
        self.assertEqual(200, status)
        self.assertEqual(0, json.loads(payload)["count"])
        status, _headers, payload = self.call(
            "GET", "/api/v1/extensions/" + extension["id"],
            token=other["token"])
        self.assertEqual(404, status)
        self.assertNotIn(extension["name"], payload.decode())


class ExtensionAbuseTests(Phase16ServiceTest):
    def test_non_member_cannot_register_an_extension(self):
        with self.assertRaises(Exception):
            self.svc.register_extension(self.outsider_id, self.org_id,
                                        EXTERNAL_MANIFEST)

    def test_registration_is_rejected_before_any_storage(self):
        bad = copy.deepcopy(EXTERNAL_MANIFEST)
        bad["capabilities"] = ["external_service", "filesystem_write"]
        with self.assertRaises(Exception):
            self.svc.register_extension(self.owner_id, self.org_id, bad)
        listed = self.svc.list_extensions(self.owner_id, self.org_id)
        self.assertEqual(0, listed["count"])

    def test_manifest_cannot_smuggle_config_outside_its_schema(self):
        bad = copy.deepcopy(EXTERNAL_MANIFEST)
        bad["config"] = {"endpoint": "https://example.test",
                         "database_url": "postgres://secret"}
        with self.assertRaises(Exception):
            self.svc.register_extension(self.owner_id, self.org_id, bad)

    def test_huge_manifest_is_rejected(self):
        bad = copy.deepcopy(EXTERNAL_MANIFEST)
        bad["metadata"] = {"payload": "a" * 100000}
        with self.assertRaises(Exception):
            self.svc.register_extension(self.owner_id, self.org_id, bad)


class RateLimitTests(unittest.TestCase):
    def test_requests_are_refused_when_the_bucket_is_empty(self):
        import os
        import tempfile
        from chaosmind.collab.service import PlatformService

        tmp = tempfile.TemporaryDirectory(prefix="p16rate")
        svc = PlatformService(db_path=os.path.join(tmp.name, "p.db"),
                              storage_dir=os.path.join(tmp.name, "u"))
        try:
            api = PlatformAPI(svc, rate_limiter=RateLimiter(
                requests_per_minute=1, burst=1))
            first = api.dispatch("GET", "/api/v1/version",
                                 headers={}, body=b"")
            second = api.dispatch("GET", "/api/v1/version",
                                  headers={}, body=b"")
            self.assertEqual(200, first[0])
            self.assertEqual(429, second[0])
            self.assertEqual("rate_limited",
                             json.loads(second[2])["error"]["code"])
        finally:
            svc.close()
            tmp.cleanup()


class SDLScopeTests(unittest.TestCase):
    def test_sdk_exposes_no_privileged_operation(self):
        client = InqorisClient("http://127.0.0.1:9", max_retries=0)
        names = [name for name in dir(client) if not name.startswith("_")]
        forbidden = ("federation", "admin", "rotate", "revoke", "backup",
                     "migrate", "delete_user", "impersonate")
        for name in names:
            for word in forbidden:
                self.assertNotIn(word, name.lower(),
                                 "SDK exposes %s" % name)

    def test_sdk_does_not_send_a_token_to_a_public_endpoint(self):
        seen = {}

        class Recorder:
            def request(self, method, url, headers, body, timeout):
                seen.update(headers)
                return type("R", (), {"status": 200, "headers": {},
                                      "body": b'{"status": "ok"}',
                                      "api_version": None,
                                      "json": lambda self: {"status": "ok"}})()

        client = InqorisClient("http://127.0.0.1:9", token="secret-token",
                               transport=Recorder(), max_retries=0)
        client.health()
        self.assertNotIn("Authorization", seen)


if __name__ == "__main__":
    unittest.main()
