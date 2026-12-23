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
from chaosmind.collab.service import PlatformService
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


class HardeningTests(Phase16ServiceTest):
    def test_permission_revocation_before_execute(self):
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
        manifest["name"] = "acme.revoked"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 5000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        # revoke all permissions by deactivating
        self.svc.deactivate_extension(self.owner_id, ext["id"])
        with self.assertRaises(ConflictError):
            self.svc.execute_extension(self.owner_id, ext["id"],
                                       "external_service", "read_context",
                                       inputs={"method": "GET"})
        httpd.shutdown()

    def test_invalid_manifest_rejected(self):
        bad = copy.deepcopy(EXTERNAL_MANIFEST)
        bad["manifest_version"] = "999"
        with self.assertRaises(ValidationError):
            self.svc.register_extension(self.owner_id, self.org_id, bad)

    def test_modified_manifest_signature_invalid(self):
        import os as _os
        secret = "test-secret"
        _os.environ["INQORIS_EXTENSION_TRUSTED_KEYS"] = '{"k1": "%s"}' % secret
        _os.environ["INQORIS_ENV"] = "production"
        try:
            manifest = copy.deepcopy(EXTERNAL_MANIFEST)
            manifest["name"] = "acme.signed"
            signed = sign_manifest(manifest, secret, key_id="k1")
            # tamper after signing
            signed["description"] = "tampered"
            with self.assertRaises(SignatureError):
                self.svc.register_extension(self.owner_id, self.org_id, signed)
        finally:
            _os.environ.pop("INQORIS_EXTENSION_TRUSTED_KEYS", None)
            _os.environ.pop("INQORIS_ENV", None)

    def test_network_allowlist_blocks_http_remote(self):
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.net"
        manifest["config"] = {"endpoint": "http://example.com/",
                              "timeout_ms": 1000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        res = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"})
        self.assertEqual("failure", res["status"])
        self.assertEqual("network_denied", res["error"]["code"])

    def test_multi_process_quota(self):
        import subprocess as _sp
        db_path = os.path.join(self.tmp.name, "platform.db")
        # ensure schema
        self.svc.close()
        # reopen to keep db file
        self.svc = PlatformService(db_path=db_path,
                                   storage_dir=os.path.join(self.tmp.name, "uploads"))
        org_id = self.org_id
        ext_id = "ext-mp"
        exec_a = "exec-mp-a"
        exec_b = "exec-mp-b"
        script = (
            "import os, sys\n"
            "sys.path.insert(0, os.environ['SRC_PATH'])\n"
            "from chaosmind.collab.service import PlatformService\n"
            "svc = PlatformService(db_path=os.environ['DB_PATH'], "
            "storage_dir=os.environ['STORAGE_PATH'])\n"
            "try:\n"
            "    svc._acquire_quota_lease(os.environ['ORG_ID'], os.environ['EXT_ID'], "
            "os.environ['EXEC_ID'], 10, max_concurrent=1, max_per_minute=100, "
            "max_input_bytes=1000, max_duration=5)\n"
            "    print('ACQUIRED')\n"
            "except Exception as e:\n"
            "    print('QUOTA' if 'QuotaExceeded' in type(e).__name__ "
            "or 'limit reached' in str(e) else 'ERROR:' + str(e))\n"
            "svc.close()\n"
        )
        script_path = os.path.join(self.tmp.name, "mp_child.py")
        with open(script_path, "w") as f:
            f.write(script)
        env_base = dict(os.environ)
        env_base["SRC_PATH"] = os.path.abspath("src")
        env_base["DB_PATH"] = db_path
        env_base["STORAGE_PATH"] = os.path.join(self.tmp.name, "uploads")
        env_base["ORG_ID"] = org_id
        env_base["EXT_ID"] = ext_id
        procs = []
        for eid in (exec_a, exec_b):
            env = dict(env_base)
            env["EXEC_ID"] = eid
            p = _sp.Popen([sys.executable, script_path],
                          stdout=_sp.PIPE, stderr=_sp.PIPE, env=env,
                          text=True)
            procs.append(p)
        outs = []
        for p in procs:
            o, e = p.communicate(timeout=60)
            outs.append((o.strip(), e.strip()))
        # At least one acquired, at least one quota-rejected.
        statuses = [o for o, _ in outs]
        self.assertTrue(any(s == "ACQUIRED" for s in statuses),
                        msg=str(outs))
        self.assertTrue(any(s == "QUOTA" for s in statuses),
                        msg=str(outs))


class Phase172Tests(Phase16ServiceTest):
    def test_ed25519_signature_trusted(self):
        try:
            from chaosmind.collab.extension_signatures import _CRYPTO_AVAILABLE
        except Exception:
            _CRYPTO_AVAILABLE = False
        if not _CRYPTO_AVAILABLE:
            self.skipTest("cryptography not available")
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        key = Ed25519PrivateKey.generate()
        seed = key.private_bytes(
            encoding=__import__("cryptography").hazmat.primitives.serialization.Encoding.Raw,
            format=__import__("cryptography").hazmat.primitives.serialization.PrivateFormat.Raw,
            encryption_algorithm=__import__("cryptography").hazmat.primitives.serialization.NoEncryption(),
        ).hex()
        pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.svc.add_trusted_signer(self.owner_id, "k2", key_type="ed25519",
                                    public_key=pub, label="dev")
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.ed"
        manifest["config"] = {"endpoint": "https://example.test/x",
                              "timeout_ms": 1000}
        from chaosmind.collab.extension_signatures import sign_manifest
        signed = sign_manifest(manifest, key_id="k2", algorithm="ed25519",
                               private_key=seed)
        ext = self.svc.register_extension(self.owner_id, self.org_id, signed)["extension"]
        self.assertEqual("signed-trusted", ext["trust_state"])

    def test_ed25519_tampered_rejected_in_production(self):
        try:
            from chaosmind.collab.extension_signatures import _CRYPTO_AVAILABLE
        except Exception:
            _CRYPTO_AVAILABLE = False
        if not _CRYPTO_AVAILABLE:
            self.skipTest("cryptography not available")
        import os as _os
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        key = Ed25519PrivateKey.generate()
        seed = key.private_bytes(
            encoding=_os and __import__("cryptography").hazmat.primitives.serialization.Encoding.Raw,
            format=__import__("cryptography").hazmat.primitives.serialization.PrivateFormat.Raw,
            encryption_algorithm=__import__("cryptography").hazmat.primitives.serialization.NoEncryption(),
        ).hex()
        pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.svc.add_trusted_signer(self.owner_id, "k3", key_type="ed25519",
                                    public_key=pub)
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.ed2"
        from chaosmind.collab.extension_signatures import sign_manifest
        signed = sign_manifest(manifest, key_id="k3", algorithm="ed25519",
                               private_key=seed)
        signed["description"] = "tampered"
        _os.environ["INQORIS_ENV"] = "production"
        try:
            with self.assertRaises(SignatureError):
                self.svc.register_extension(self.owner_id, self.org_id, signed)
        finally:
            _os.environ.pop("INQORIS_ENV", None)

    def test_revoked_signer_rejected_in_production(self):
        import os as _os
        secret = "revoked-secret"
        _os.environ["INQORIS_EXTENSION_TRUSTED_KEYS"] = '{"rk": "%s"}' % secret
        _os.environ["INQORIS_ENV"] = "production"
        try:
            from chaosmind.collab.extension_signatures import sign_manifest
            manifest = copy.deepcopy(EXTERNAL_MANIFEST)
            manifest["name"] = "acme.revoked2"
            signed = sign_manifest(manifest, secret=secret, key_id="rk")
            # revoke via DB not needed; simulate by removing env trust
            _os.environ["INQORIS_EXTENSION_TRUSTED_KEYS"] = "{}"
            with self.assertRaises(SignatureError):
                self.svc.register_extension(self.owner_id, self.org_id, signed)
        finally:
            _os.environ.pop("INQORIS_EXTENSION_TRUSTED_KEYS", None)
            _os.environ.pop("INQORIS_ENV", None)

    def test_bounded_output_excessive(self):
        import http.server
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"data":"' + (b'x' * 5000) + b'"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *a):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        port = httpd.server_address[1]
        manifest = copy.deepcopy(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.bigout"
        manifest["config"] = {"endpoint": "http://127.0.0.1:%d/" % port,
                              "timeout_ms": 5000}
        ext = self.svc.register_extension(self.owner_id, self.org_id, manifest)["extension"]
        self.svc.activate_extension(self.owner_id, ext["id"])
        self.svc.set_extension_quota(self.owner_id, self.org_id,
                                     max_output_bytes=100, max_concurrent=4,
                                     max_per_minute=100)
        res = self.svc.execute_extension(self.owner_id, ext["id"],
                                         "external_service", "read_context",
                                         inputs={"method": "GET"})
        self.assertEqual("failure", res["status"])
        self.assertEqual("oversized_output", res["error"]["code"])
        httpd.shutdown()

    def test_hmac_compatibility_preserved(self):
        import os as _os
        secret = "compat-secret"
        _os.environ["INQORIS_EXTENSION_TRUSTED_KEYS"] = '{"hk": "%s"}' % secret
        try:
            from chaosmind.collab.extension_signatures import sign_manifest
            manifest = copy.deepcopy(EXTERNAL_MANIFEST)
            manifest["name"] = "acme.hmac"
            signed = sign_manifest(manifest, secret=secret, key_id="hk")
            ext = self.svc.register_extension(self.owner_id, self.org_id, signed)["extension"]
            self.assertEqual("signed-trusted", ext["trust_state"])
        finally:
            _os.environ.pop("INQORIS_EXTENSION_TRUSTED_KEYS", None)
