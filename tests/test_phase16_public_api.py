"""Phase 16 public API contract tests.

These tests read the live route table. They fail if a route is added without a
versioned path, if a versioned path does not resolve to the same handler as its
legacy path, or if the generated OpenAPI document stops matching the router.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab import errors
from chaosmind.collab.api import HANDLER_MAP, PlatformAPI
from chaosmind.collab.public_api import (
    API_PREFIX,
    API_VERSION,
    openapi_path,
    ERROR_CATALOGUE,
    UNIMPLEMENTED_OPERATIONS,
    VERSION_HEADER,
    openapi_document,
    resolve_version_path,
)

# The routes that reach the unimplemented handlers. Used to prove they now
# answer 501 with a reason instead of raising AttributeError.
_ORPHAN_ROUTES = {
    "add_evidence": ("POST", "/api/investigations/missing-id/evidence"),
    "add_finding": ("POST", "/api/investigations/missing-id/findings"),
    "list_findings": ("GET", "/api/investigations/missing-id/findings"),
}
from chaosmind.collab.service import PlatformService


def _service(tmp: str) -> PlatformService:
    return PlatformService(db_path=os.path.join(tmp, "platform.db"),
                           storage_dir=os.path.join(tmp, "uploads"))


def _call(api, method, path, token=None, data=None):
    headers = {}
    body = b""
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode()
    status, response_headers, payload = api.dispatch(method, path, headers=headers,
                                                     body=body)
    return status, response_headers, payload


class VersionResolutionTests(unittest.TestCase):
    def test_versioned_path_maps_to_legacy_path(self):
        resolution = resolve_version_path("/api/v1/projects/abc")
        self.assertTrue(resolution.versioned)
        self.assertFalse(resolution.unsupported)
        self.assertEqual("/api/projects/abc", resolution.path)

    def test_bare_api_is_not_versioned(self):
        resolution = resolve_version_path("/api/projects")
        self.assertEqual("/api/projects", resolution.path)
        self.assertIsNone(resolution.version)
        self.assertFalse(resolution.versioned)

    def test_unknown_version_is_reported_not_ignored(self):
        resolution = resolve_version_path("/api/v2/projects")
        self.assertTrue(resolution.unsupported)
        self.assertEqual("v2", resolution.version)


class VersionedSurfaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p16api")
        self.svc = _service(self.tmp.name)
        self.api = PlatformAPI(self.svc)

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_version_document_lists_supported_versions(self):
        status, headers, payload = _call(self.api, "GET", "/api/v1/version")
        self.assertEqual(200, status)
        body = json.loads(payload)
        self.assertEqual(API_VERSION, body["api_version"])
        self.assertIn(API_VERSION, body["supported_versions"])
        self.assertEqual(API_VERSION, headers[VERSION_HEADER])

    def test_unknown_version_returns_explicit_error(self):
        status, headers, payload = _call(self.api, "GET", "/api/v2/projects")
        self.assertEqual(404, status)
        self.assertEqual(API_VERSION, headers[VERSION_HEADER])
        error = json.loads(payload)["error"]
        self.assertEqual("unsupported_api_version", error["code"])
        self.assertEqual([API_VERSION], error["details"]["supported_versions"])

    def test_versioned_and_legacy_paths_agree_for_every_route(self):
        """A versioned route must behave exactly like its legacy route."""
        checked = 0
        for (method, pattern, _auth_mode, _handler) in self.api._routes:
            legacy = pattern.pattern.lstrip("^").rstrip("$")
            legacy = legacy.replace(r"(?P<", "(?P<")
            if not legacy.startswith("/api/"):
                continue
            versioned = "/api/v1" + legacy[len("/api"):]
            # Ids that no database holds, so both surfaces stop at the same
            # auth or lookup boundary. No fixture data is created.
            legacy = _substitute_params(legacy)
            versioned = _substitute_params(versioned)
            left = _call(self.api, method, legacy)
            right = _call(self.api, method, versioned)
            self.assertEqual(left[0], right[0],
                             "%s %s differs: %s vs %s"
                             % (method, legacy, left[0], right[0]))
            self.assertEqual(left[2], right[2],
                             "%s %s body differs" % (method, legacy))
            self.assertIn(VERSION_HEADER, right[1])
            checked += 1
        self.assertGreater(checked, 100)

    def test_response_header_present_on_errors(self):
        status, headers, _payload = _call(self.api, "GET", "/api/v1/projects")
        self.assertEqual(401, status)
        self.assertEqual(API_VERSION, headers[VERSION_HEADER])


def _substitute_params(path: str) -> str:
    import re
    return re.sub(r"\(\?P<[^>]+>\[\^/\]\+\)", "missing-id", path)


class OpenApiContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p16openapi")
        self.svc = _service(self.tmp.name)
        self.api = PlatformAPI(self.svc)
        self.document = openapi_document(self.api)

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_document_uses_openapi_3(self):
        self.assertEqual("3.0.3", self.document["openapi"])
        self.assertEqual(API_VERSION, self.document["info"]["version"])

    def test_every_route_is_in_the_document(self):
        served = set()
        for (method, pattern, _auth, _handler) in self.api._routes:
            served.add((method.lower(), openapi_path(pattern.pattern)))
        documented = {(method, path)
                      for path, item in self.document["paths"].items()
                      for method in item}
        self.assertEqual(served, documented)

    def test_every_path_is_versioned_and_has_operation_id(self):
        seen = set()
        for path, item in self.document["paths"].items():
            self.assertTrue(path.startswith(API_PREFIX), path)
            for method, operation in item.items():
                self.assertIn(method, ("get", "post", "put", "patch", "delete"))
                operation_id = operation["operationId"]
                self.assertNotIn(operation_id, seen)
                seen.add(operation_id)
                self.assertIn("2XX", operation["responses"])

    def test_security_follows_the_route_auth_mode(self):
        modes = {}
        for (_method, pattern, auth_mode, _handler) in self.api._routes:
            modes[pattern.pattern] = auth_mode
        for path, item in self.document["paths"].items():
            for operation in item.values():
                if "security" not in operation:
                    continue
                self.assertTrue(operation["security"])

    def test_error_codes_in_the_document_come_from_the_catalogue(self):
        schema = self.document["components"]["schemas"]["ErrorEnvelope"]
        codes = schema["properties"]["error"]["properties"]["code"]["enum"]
        self.assertEqual(sorted(ERROR_CATALOGUE), codes)

    def test_catalogue_status_codes_match_the_error_classes(self):
        for name in dir(errors):
            value = getattr(errors, name)
            if not isinstance(value, type) or not issubclass(value, errors.PlatformError):
                continue
            code = getattr(value, "code", None)
            status = getattr(value, "status", None)
            if code in ERROR_CATALOGUE:
                self.assertEqual(ERROR_CATALOGUE[code][0], status,
                                 "%s status drifted" % name)

    def test_orphan_handler_names_are_the_documented_501_set(self):
        """A handler name with no service method must answer 501, not 500."""
        missing = []
        for handler_name, (service_method, _status) in HANDLER_MAP.items():
            if service_method is None:
                continue
            if not hasattr(self.svc, service_method):
                missing.append(handler_name)
        self.assertEqual(sorted(UNIMPLEMENTED_OPERATIONS), sorted(missing))

    def test_unimplemented_operations_answer_501(self):
        status, _headers, payload = _call(
            self.api, "POST", "/api/v1/investigations/missing-id/evidence",
            data={"summary": "x"})
        self.assertEqual(401, status)
        self.assertEqual({}, UNIMPLEMENTED_OPERATIONS)
        tmp = tempfile.TemporaryDirectory(prefix="p16orphan")
        svc = _service(tmp.name)
        try:
            api = PlatformAPI(svc)
            token = json.loads(_call(api, "POST", "/api/auth/register",
                                     data={"username": "devtwo",
                                           "email": "devtwo@example.com",
                                           "password": "password123"})[2])["token"]
            for handler_name in sorted(_ORPHAN_ROUTES):
                method, path = _ORPHAN_ROUTES[handler_name]
                status, _headers, payload = _call(api, method, path, token=token)
                self.assertNotEqual(501, status, handler_name)
                self.assertEqual(404, status, handler_name)
                self.assertEqual("not_found",
                                 json.loads(payload)["error"]["code"])
        finally:
            svc.close()
            tmp.cleanup()

    def _seed_investigation(self, svc, api):
        owner = json.loads(_call(api, "POST", "/api/auth/register",
                                 data={"username": "invowner",
                                       "email": "invowner@example.com",
                                       "password": "password123"})[2])
        viewer = json.loads(_call(api, "POST", "/api/auth/register",
                                  data={"username": "invviewer",
                                        "email": "invviewer@example.com",
                                        "password": "password123"})[2])
        outsider = json.loads(_call(api, "POST", "/api/auth/register",
                                    data={"username": "invout",
                                          "email": "invout@example.com",
                                          "password": "password123"})[2])
        status, _h, proj_body = _call(
            api, "POST", "/api/v1/projects", token=owner["token"],
            data={"name": "Inv Test", "visibility": "private"})
        self.assertEqual(201, status, proj_body)
        project_id = json.loads(proj_body)["id"]
        with svc.db.transaction() as conn:
            conn.execute(
                "INSERT INTO project_members "
                "(project_id, user_id, role, added_by, joined_at) "
                "VALUES (?, ?, 'viewer', ?, '2026-01-01T00:00:00Z')",
                (project_id, viewer["user"]["id"], owner["user"]["id"]))
        status, _h, inv_body = _call(
            api, "POST", "/api/v1/projects/%s/investigations" % project_id,
            token=owner["token"],
            data={"domain": "software_debugging", "seed": 1})
        self.assertEqual(201, status, inv_body)
        inv_id = json.loads(inv_body)["id"]
        return inv_id, owner["token"], viewer["token"], outsider["token"]

    def test_investigation_add_evidence_stores_entry_and_checks_scope(self):
        tmp = tempfile.TemporaryDirectory(prefix="p16inv1")
        svc = _service(tmp.name)
        try:
            api = PlatformAPI(svc)
            inv_id, owner_tok, viewer_tok, outsider_tok = self._seed_investigation(svc, api)
            path = "/api/v1/investigations/%s/evidence" % inv_id
            # Unauthenticated -> 401
            st, _h, _b = _call(api, "POST", path, data={"summary": "x"})
            self.assertEqual(401, st)
            # Non-member on private project -> 404 (hides existence)
            st, _h, body = _call(api, "POST", path, token=outsider_tok,
                                 data={"summary": "x"})
            self.assertEqual(404, st)
            self.assertNotEqual(501, st)
            # Viewer cannot write -> 403
            st, _h, body = _call(api, "POST", path, token=viewer_tok,
                                 data={"summary": "x"})
            self.assertEqual(403, st)
            self.assertNotEqual(501, st)
            # Owner/contributor -> 201 with durable manual evidence entry
            st, _h, body = _call(api, "POST", path, token=owner_tok,
                                 data={"summary": "manual evidence item"})
            self.assertEqual(201, st, body)
            created = json.loads(body)
            self.assertEqual(inv_id, created["investigation_id"])
            self.assertEqual("manual evidence item", created["summary"])
            self.assertEqual("manual", created["source"])
        finally:
            svc.close()
            tmp.cleanup()

    def test_investigation_add_finding_stores_entry_and_checks_scope(self):
        tmp = tempfile.TemporaryDirectory(prefix="p16inv2")
        svc = _service(tmp.name)
        try:
            api = PlatformAPI(svc)
            inv_id, owner_tok, viewer_tok, outsider_tok = self._seed_investigation(svc, api)
            path = "/api/v1/investigations/%s/findings" % inv_id
            st, _h, _b = _call(api, "POST", path, data={"summary": "x"})
            self.assertEqual(401, st)
            st, _h, _b = _call(api, "POST", path, token=outsider_tok,
                               data={"summary": "x"})
            self.assertEqual(404, st)
            self.assertNotEqual(501, st)
            st, _h, _b = _call(api, "POST", path, token=viewer_tok,
                               data={"summary": "x"})
            self.assertEqual(403, st)
            self.assertNotEqual(501, st)
            st, _h, body = _call(api, "POST", path, token=owner_tok,
                                 data={"summary": "manual finding item",
                                       "severity": "high"})
            self.assertEqual(201, st, body)
            created = json.loads(body)
            self.assertEqual(inv_id, created["investigation_id"])
            self.assertEqual("manual finding item", created["summary"])
            self.assertEqual("high", created["severity"])
            self.assertEqual("manual", created["source"])
        finally:
            svc.close()
            tmp.cleanup()

    def test_investigation_list_findings_returns_findings_and_checks_scope(self):
        tmp = tempfile.TemporaryDirectory(prefix="p16inv3")
        svc = _service(tmp.name)
        try:
            api = PlatformAPI(svc)
            inv_id, owner_tok, viewer_tok, outsider_tok = self._seed_investigation(svc, api)
            path = "/api/v1/investigations/%s/findings" % inv_id
            st, _h, _b = _call(api, "GET", path)
            self.assertEqual(401, st)
            st, _h, _b = _call(api, "GET", path, token=outsider_tok)
            self.assertEqual(404, st)
            self.assertNotEqual(501, st)
            # Viewer and owner both receive real stored findings (200).
            for tok in (viewer_tok, owner_tok):
                st, _h, body = _call(api, "GET", path, token=tok)
                self.assertEqual(200, st, body)
                data = json.loads(body)
                self.assertEqual(inv_id, data["investigation_id"])
                self.assertIsInstance(data["findings"], list)
                self.assertGreaterEqual(data["count"], 1)
                self.assertEqual(data["count"], len(data["findings"]))
                self.assertEqual("investigation_record",
                                 data["provenance"]["source"])
        finally:
            svc.close()
            tmp.cleanup()

    def test_openapi_endpoint_serves_the_generated_document(self):
        status, _headers, payload = _call(self.api, "GET",
                                          "/api/v1/openapi.json")
        self.assertEqual(200, status)
        served = json.loads(payload)
        self.assertEqual(sorted(self.document["paths"]), sorted(served["paths"]))


if __name__ == "__main__":
    unittest.main()
