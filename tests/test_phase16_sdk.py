"""Phase 16 SDK tests that run against the real INQORIS HTTP API.

A local server on a loopback port serves a temporary database, so every SDK
call here is a real request. Failure handling is tested with replaceable
transports, because a network fault is hard to produce on purpose.
"""

from __future__ import annotations

import json
import pathlib
import unittest

from inqoris.sdk import (
    AuthenticationError,
    ConflictError,
    HTTPTransport,
    InqorisClient,
    InqorisTimeout,
    NotFoundError,
    RateLimitError,
    ServerError,
    TransportError,
    ValidationError,
)
from inqoris.sdk.transport import Response
from tests.phase16_support import EXTERNAL_MANIFEST, Phase16HTTPTest


class SDKLiveServerTests(Phase16HTTPTest):
    def _client(self, token=None, max_retries=0):
        return InqorisClient(self.base_url, token=token, timeout=10.0,
                             max_retries=max_retries)

    def test_health_and_version_need_no_token(self):
        client = self._client()
        self.assertEqual("ok", client.health()["status"])
        version = client.version()
        self.assertEqual("v1", version["api_version"])
        self.assertEqual("v1", client.last_api_version)

    def test_openapi_is_served_to_developers(self):
        document = self._client().openapi()
        self.assertEqual("3.0.3", document["openapi"])
        self.assertTrue(all(path.startswith("/api/v1")
                            for path in document["paths"]))

    def test_login_and_identity(self):
        client = self._client()
        result = client.login("ownerone", "password123")
        self.assertIn("token", result)
        self.assertEqual("ownerone", client.me()["user"]["username"])
        client.logout()
        self.assertIsNone(client.token)
        with self.assertRaises(AuthenticationError):
            client.me()

    def test_wrong_password_raises_authentication_error(self):
        with self.assertRaises(AuthenticationError) as caught:
            self._client().login("ownerone", "wrong-password")
        self.assertEqual(401, caught.exception.status)
        self.assertEqual("unauthorized", caught.exception.code)

    def test_project_lifecycle_and_pagination(self):
        client = self._client(self.owner_token)
        for index in range(3):
            client.create_project("SDK project %d" % index, "created by the sdk")
        first = client.list_projects(limit=2)
        self.assertEqual(2, len(first.items))
        self.assertIsNotNone(first.next_cursor)
        second = client.list_projects(limit=2,
                                      offset=int(first.next_cursor))
        self.assertTrue(second.items)
        fetched = client.get_project(first.items[0].id)
        self.assertEqual(first.items[0].id, fetched.id)
        self.assertIn("permissions", fetched.raw)

    def test_iter_projects_walks_every_page(self):
        client = self._client(self.owner_token)
        created = [client.create_project("Walk project %d" % index).id
                   for index in range(3)]
        names = [project.name for project in client.iter_projects(page_size=2)]
        self.assertGreaterEqual(len(names), 3)
        self.assertEqual(len(names), len(set(names)))
        walked = [project.id for project in client.iter_projects(page_size=2)]
        for project_id in created:
            self.assertIn(project_id, walked)

    def test_investigation_and_evidence_provenance(self):
        client = self._client(self.owner_token)
        project = client.create_project("SDK evidence project")
        investigation = client.create_investigation(project.id, seed=0)
        self.assertEqual("completed", investigation.status)
        bundle = client.list_evidence(investigation.id)
        self.assertEqual(investigation.id, bundle.investigation_id)
        self.assertIn("ranking", bundle.evidence)
        self.assertEqual("investigation_record",
                         bundle.provenance["source"])
        self.assertEqual(investigation.artifact_id,
                         bundle.provenance["artifact_id"])
        detail = client.get_investigation(investigation.id)
        self.assertEqual(project.id, detail.project_id)
        client.create_investigation(project.id, seed=1)
        page = client.list_investigations(project.id, limit=1)
        self.assertEqual(1, len(page.items))
        self.assertIsNotNone(page.next_cursor)
        second = client.list_investigations(
            project.id, limit=1, offset=int(page.next_cursor))
        self.assertEqual(1, len(second.items))
        self.assertNotEqual(page.items[0].id, second.items[0].id)

    def test_orchestration_operations_work_through_the_sdk(self):
        client = self._client(self.owner_token)
        project = client.create_project("SDK orchestration project")
        run = client.create_orchestration(
            project.id, "Decide whether the cache claim holds.",
            claims=[{"id": "c1", "statement": "The cache lowers latency.",
                     "evidence": [{"id": "e1", "summary": "trial shows lower latency",
                                   "direction": "supports"}]}],
            seed=0)
        self.assertEqual("created", run.status)
        finished = client.run_orchestration(run.id)
        self.assertEqual("completed", finished.status)
        result = client.get_orchestration_result(run.id)
        self.assertTrue(result["result_digest"])
        self.assertIn("markdown", result)
        report = client.orchestration_report(run.id)
        self.assertEqual(run.id, report["run_id"])

    def test_agent_registration_and_listing(self):
        client = self._client(self.owner_token)
        adapters = client.list_agent_adapters()
        self.assertTrue(any(item["adapter_id"] == "deterministic_specialist"
                            for item in adapters))
        agent = client.register_agent(
            "sdk-analyst", "analyst", description="Registered by the SDK",
            task_types=["causal_analysis"])
        self.assertEqual("analyst", agent.role)
        listed = client.list_agents(role="analyst")
        self.assertIn("sdk-analyst", [item.name for item in listed])

    def test_extension_operations_through_the_sdk(self):
        client = self._client(self.owner_token)
        manifest = dict(EXTERNAL_MANIFEST)
        manifest["name"] = "acme.sdk-extension"
        extension = client.register_extension(self.org_slug, manifest)
        self.assertEqual("registered", extension.status)
        active = client.activate_extension(extension.id)
        self.assertEqual("active", active.status)
        self.assertEqual("not_performed",
                         active.execution["code_execution"])
        listed = client.list_extensions(self.org_slug, status="active")
        self.assertIn(extension.id, [item.id for item in listed])
        self.assertEqual(extension.id, client.get_extension(extension.id).id)
        self.assertEqual("inactive", client.deactivate_extension(extension.id).status)

    def test_list_investigations_needs_a_project(self):
        status, _headers, payload = self.call(
            "GET", "/api/v1/investigations", token=self.owner_token)
        self.assertEqual(400, status)
        self.assertEqual("validation_error",
                         json.loads(payload)["error"]["code"])

    def test_invalid_input_raises_validation_error(self):
        client = self._client(self.owner_token)
        with self.assertRaises(ValidationError):
            client.create_project("")

    def test_missing_resource_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            self._client(self.owner_token).get_project("no-such-project")

    def test_expired_or_absent_token_raises_authentication_error(self):
        with self.assertRaises(AuthenticationError):
            self._client().list_projects()


class SDKFailureTests(unittest.TestCase):
    def _client(self, transport, **kwargs):
        return InqorisClient("http://127.0.0.1:9", transport=transport,
                             retry_backoff=0.0, **kwargs)

    def test_network_failure_is_a_transport_error(self):
        class Failing:
            calls = 0

            def request(self, method, url, headers, body, timeout):
                Failing.calls += 1
                raise TransportError("connection refused")

        with self.assertRaises(TransportError):
            self._client(Failing(), max_retries=2).health()
        self.assertEqual(3, Failing.calls)

    def test_timeout_is_reported_as_a_timeout(self):
        class Slow:
            def request(self, method, url, headers, body, timeout):
                raise InqorisTimeout("timed out")

        with self.assertRaises(InqorisTimeout):
            self._client(Slow(), max_retries=0).health()

    def test_server_error_raises_server_error(self):
        class Broken:
            def request(self, method, url, headers, body, timeout):
                return Response(500, {"Content-Type": "application/json"},
                                b'{"error": {"code": "internal_error", '
                                b'"message": "boom"}}')

        with self.assertRaises(ServerError) as caught:
            self._client(Broken()).health()
        self.assertEqual(500, caught.exception.status)
        self.assertEqual("boom", caught.exception.message)

    def test_rate_limit_is_retried_then_succeeds(self):
        class Throttled:
            calls = 0

            def request(self, method, url, headers, body, timeout):
                Throttled.calls += 1
                if Throttled.calls < 3:
                    return Response(429, {}, b'{"error": {"code": '
                                     b'"rate_limited", "message": "slow down"}}')
                return Response(200, {"X-Inqoris-API-Version": "v1"},
                                b'{"status": "ok"}')

        client = self._client(Throttled(), max_retries=2)
        self.assertEqual("ok", client.health()["status"])
        self.assertEqual(3, Throttled.calls)

    def test_rate_limit_raises_when_retries_are_spent(self):
        class AlwaysThrottled:
            def request(self, method, url, headers, body, timeout):
                return Response(429, {}, b'{"error": {"code": "rate_limited",'
                                 b' "message": "slow down"}}')

        with self.assertRaises(RateLimitError):
            self._client(AlwaysThrottled(), max_retries=1).health()

    def test_malformed_reply_is_a_transport_error(self):
        class Garbage:
            def request(self, method, url, headers, body, timeout):
                return Response(200, {}, b"<html>not json</html>")

        with self.assertRaises(TransportError):
            self._client(Garbage()).health()

    def test_conflict_error_class_mapping(self):
        class Conflict:
            def request(self, method, url, headers, body, timeout):
                return Response(409, {}, b'{"error": {"code": "conflict", '
                                 b'"message": "duplicate"}}')

        with self.assertRaises(ConflictError):
            self._client(Conflict()).register("abc", "a@b.co", "password123")

    def test_bad_construction_is_rejected(self):
        with self.assertRaises(ValueError):
            InqorisClient("")
        with self.assertRaises(ValueError):
            InqorisClient("http://x", timeout=0)
        with self.assertRaises(ValueError):
            InqorisClient("http://x", max_retries=-1)


class SDKIndependenceTests(unittest.TestCase):
    def test_sdk_source_does_not_import_the_platform(self):
        package = (pathlib.Path(__file__).resolve().parents[1] / "src"
                   / "inqoris" / "sdk")
        files = sorted(package.rglob("*.py"))
        self.assertTrue(files)
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("import chaosmind", text, str(path))
            self.assertNotIn("from chaosmind", text, str(path))

    def test_sdk_uses_only_the_standard_library(self):
        import ast
        package = (pathlib.Path(__file__).resolve().parents[1] / "src"
                   / "inqoris" / "sdk")
        allowed = {"__future__", "json", "time", "socket", "urllib",
                   "dataclasses", "typing",
                   "pathlib", "hashlib", "re", "sys", "copy", "unittest",
                   "http", "importlib", "os"}
        for path in package.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""] if node.level == 0 else []
                else:
                    continue
                for name in names:
                    root = name.split(".")[0]
                    if root in ("inqoris", ""):
                        continue
                    self.assertIn(root, allowed,
                                  "%s imports %s" % (path.name, name))


if __name__ == "__main__":
    unittest.main()
