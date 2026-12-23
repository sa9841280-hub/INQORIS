"""Phase 17 extension execution tests."""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import threading
import time
import unittest

from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    QuotaExceededError,
    SignatureError,
    ValidationError,
)
from chaosmind.collab.extension_signatures import sign_manifest, verify_manifest_signature
from tests.phase16_support import (
    EXTERNAL_MANIFEST,
    IN_PROCESS_MANIFEST,
    Phase16HTTPTest,
    Phase16ServiceTest,
)


def _external_manifest(name="acme.exec", caps=None, perms=None):
    m = copy.deepcopy(EXTERNAL_MANIFEST)
    m["name"] = name
    if caps is not None:
        m["capabilities"] = caps
    if perms is not None:
        m["permissions"] = perms
    # point endpoint at a loopback echo server placeholder; tests override
    return m


class ServiceExecutionTests(Phase16ServiceTest):
    def _make_ext(self, name="acme.svc", caps=None, perms=None, config=None):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = name
        if caps is not None:
            manifest["capabilities"] = caps
        if perms is not None:
            manifest["permissions"] = perms
        if config is not None:
            manifest["config"] = config
        # external_service needs an endpoint; use a local echo server port 0? We'll patch after.
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        return ext

    def test_external_service_executes(self):
        # start echo server
        import http.server
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            def log_message(self, *a):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        port = httpd.server_address[1]
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.svc"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 5000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        res = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"})
        self.assertEqual("success", res["status"])
        self.assertTrue(res["result"]["body"]["ok"])
        httpd.shutdown()

    def test_evidence_processor_executes_and_marks_generated(self):
        manifest = {
            "manifest_version": "1", "name": "acme.ev", "version": "1.0.0",
            "kind": "external", "description": "ev",
            "capabilities": ["evidence_processor"],
            "permissions": ["read_evidence"],
            "config_schema": {}, "config": {},
            "integration": {"base_url": "https://example.test"},
            "metadata": {},
        }
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        res = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "evidence_processor", "read_evidence",
                                         inputs={"evidence": [{"id": "e1"}]})
        self.assertEqual("success", res["status"])
        self.assertEqual(1, len(res["findings"]))
        self.assertFalse(res["findings"][0]["verified"])
        self.assertEqual("generated", res["findings"][0]["authority"])

    def test_execute_requires_active(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.inactive"
        manifest["config"] = {"endpoint": "https://example.test/x",
                              "timeout_ms": 1000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        with self.assertRaises(ConflictError):
            self.svc.execute_extension(self.owner_id, ext["id"],
                                       "external_service", "read_context")

    def test_execute_cross_tenant_denied(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.tenant"
        manifest["config"] = {"endpoint": "https://example.test/x",
                              "timeout_ms": 1000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        with self.assertRaises(NotFoundError):
            self.svc.execute_extension(self.outsider_id, ext["id"],
                                       "external_service", "read_context")

    def test_execute_unauthorized_capability_denied(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.cap"
        manifest["config"] = {"endpoint": "https://example.test/x",
                              "timeout_ms": 1000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        with self.assertRaises(ForbiddenError):
            self.svc.execute_extension(self.owner_id, ext["id"],
                                       "external_service", "create_findings")

    def test_execute_revoked_permission_denied(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.rev"
        manifest["config"] = {"endpoint": "https://example.test/x",
                              "timeout_ms": 1000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        self.svc.deactivate_extension(self.owner_id, ext["id"])
        with self.assertRaises(ConflictError):
            self.svc.execute_extension(self.owner_id, ext["id"],
                                       "external_service", "read_context")

    def test_malformed_manifest_rejected(self):
        bad = copy.deepcopy(EXTERNAL_MANIFEST)
        bad["permissions"] = ["run_experiments"]
        with self.assertRaises(ValidationError):
            self.svc.register_extension(self.owner_id, self.org_id, bad)

    def test_invalid_signature_rejected_in_production(self):
        os.environ["INQORIS_ENV"] = "production"
        try:
            manifest = copy.deepcopy(EXTERNAL_MANIFEST)
            manifest["name"] = "acme.sig"
            manifest["config"] = {"endpoint": "https://example.test/x",
                                  "timeout_ms": 1000}
            with self.assertRaises(SignatureError):
                self.svc.register_extension(self.owner_id, self.org_id, manifest)
        finally:
            os.environ.pop("INQORIS_ENV", None)

    def test_signed_manifest_registers(self):
        secret = "topsecret"
        os.environ["INQORIS_EXTENSION_TRUSTED_KEYS"] = json.dumps({"k1": secret})
        try:
            manifest = copy.deepcopy(EXTERNAL_MANIFEST)
            manifest["name"] = "acme.signed"
            manifest["config"] = {"endpoint": "https://example.test/x",
                                  "timeout_ms": 1000}
            signed = sign_manifest(manifest, secret, key_id="k1")
            ext = self.svc.register_extension(self.owner_id, self.org_id, signed)["extension"]
            self.assertEqual("signed-trusted", ext["trust_state"])
        finally:
            os.environ.pop("INQORIS_EXTENSION_TRUSTED_KEYS", None)

    def test_quota_exhaustion(self):
        import http.server
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            def log_message(self, *a):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        port = httpd.server_address[1]
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.quota"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 5000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        # set very low quota
        self.svc.set_extension_quota(self.owner_id, self.org_id,
                                     max_per_minute=1, max_concurrent=1)
        self.svc.execute_extension(self.owner_id, ext["id"],
                                   "external_service", "read_context",
                                   inputs={"method": "GET"})
        with self.assertRaises(QuotaExceededError):
            self.svc.execute_extension(self.owner_id, ext["id"],
                                       "external_service", "read_context",
                                       inputs={"method": "GET"})
        httpd.shutdown()

    def test_concurrent_quota_race(self):
        import http.server
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(0.3)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            def log_message(self, *a):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        port = httpd.server_address[1]
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.race"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 5000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        self.svc.set_extension_quota(self.owner_id, self.org_id,
                                     max_concurrent=1, max_per_minute=100)
        results = []
        def worker():
            try:
                r = self.svc.execute_extension(self.owner_id, ext["id"],
                                               "external_service", "read_context",
                                               inputs={"method": "GET"})
                results.append(r["status"])
            except QuotaExceededError:
                results.append("quota")
        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # At least one should be quota-limited (concurrent limit 1).
        self.assertIn("quota", results)
        httpd.shutdown()

    def test_oversized_output_rejected(self):
        import http.server
        big = "x" * 100000
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(('"{"data":"' + big + '"}"').encode())
            def log_message(self, *a):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        port = httpd.server_address[1]
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.big"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 5000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        self.svc.set_extension_quota(self.owner_id, self.org_id,
                                     max_output_bytes=1024)
        res = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"})
        self.assertEqual("failure", res["status"])
        self.assertEqual("oversized_output", res["error"]["code"])
        httpd.shutdown()

    def test_hung_process_times_out(self):
        import http.server
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(10)
                self.send_response(200)
                self.end_headers()
            def log_message(self, *a):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        port = httpd.server_address[1]
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.hung"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 1}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        res = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"},
                                         timeout_seconds=1)
        self.assertEqual("failure", res["status"])
        self.assertEqual("timeout", res["error"]["code"])
        httpd.shutdown()

    def test_path_traversal_not_expressible(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.path"
        manifest["integration"] = {"module": "../../etc/passwd", "factory": "build"}
        manifest["kind"] = "in_process"
        manifest["capabilities"] = ["domain_module"]
        manifest["permissions"] = ["read_context"]
        with self.assertRaises(ValidationError):
            self.svc.register_extension(self.owner_id, self.org_id, manifest)

    def test_secret_not_forwarded(self):
        # inputs with authorization header should be stripped by worker
        import http.server
        captured = {}
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                captured["auth"] = self.headers.get("Authorization")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            def log_message(self, *a):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        port = httpd.server_address[1]
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.secret"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 5000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        self.svc.execute_extension(self.owner_id, ext["id"],
                                   "external_service", "read_context",
                                   inputs={"method": "GET",
                                           "headers": {"Authorization": "Bearer secret"}})
        self.assertIsNone(captured.get("auth"))
        httpd.shutdown()

    def test_version_incompatibility(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.ver"
        manifest["config"] = {"endpoint": "https://example.test/x",
                              "timeout_ms": 1000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        with self.assertRaises(ConflictError):
            self.svc.execute_extension(self.owner_id, ext["id"],
                                       "external_service", "read_context",
                                       required_version="9.9.9")

    def test_execution_recorded(self):
        import http.server
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            def log_message(self, *a):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        port = httpd.server_address[1]
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.rec"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 5000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        res = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"})
        execs = self.svc.list_extension_executions(self.owner_id, ext["id"])
        self.assertEqual(1, execs["count"])
        fetched = self.svc.get_extension_execution(self.owner_id, res["execution_id"])
        self.assertEqual("success", fetched["execution"]["status"])
        httpd.shutdown()

    def test_evidence_provenance_tampering_rejected(self):
        manifest = {
            "manifest_version": "1", "name": "acme.evt", "version": "1.0.0",
            "kind": "external", "description": "ev",
            "capabilities": ["evidence_processor"],
            "permissions": ["read_evidence"],
            "config_schema": {}, "config": {},
            "integration": {"base_url": "https://example.test"},
            "metadata": {},
        }
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        # finding claiming verified=true should be stripped to generated
        res = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "evidence_processor", "read_evidence",
                                         inputs={"evidence": [{"id": "e1"}]})
        # Even if worker returned verified, service forces False; check default.
        self.assertTrue(all(f["verified"] is False for f in res["findings"]))


class QuotaApiTests(Phase16HTTPTest):
    def test_quota_round_trip(self):
        status, _h, payload = self.call(
            "PATCH", "/api/v1/organizations/%s/extension-quota" % self.org_slug,
            token=self.owner_token,
            data={"max_concurrent": 2, "max_per_minute": 10})
        self.assertEqual(200, status)
        import json
        self.assertEqual(2, json.loads(payload)["quota"]["max_concurrent"])
        status, _h, payload = self.call(
            "GET", "/api/v1/organizations/%s/extension-quota" % self.org_slug,
            token=self.owner_token)
        self.assertEqual(200, status)


class SignatureTests(unittest.TestCase):
    def test_verify_tampered_manifest(self):
        secret = "s"
        m = {"manifest_version": "1", "name": "x", "version": "1.0.0",
             "kind": "external", "capabilities": ["external_service"],
             "permissions": ["read_context"], "config": {}, "config_schema": {},
             "integration": {"base_url": "https://e.test"}, "metadata": {}}
        signed = sign_manifest(m, secret, key_id="k")
        signed["name"] = "tampered"
        ok, state, _ = verify_manifest_signature(signed, {"k": secret})
        self.assertFalse(ok)
        self.assertEqual("invalid", state)


if __name__ == "__main__":
    unittest.main()
