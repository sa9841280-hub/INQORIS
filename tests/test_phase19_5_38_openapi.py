"""Phase 19.5.38 OpenAPI description tests (Round 83)."""
from __future__ import annotations

import json
import unittest

from chaosmind import __version__
from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.db import Database
from chaosmind.collab.openapi import _path_from_pattern, build_openapi_document
from chaosmind.collab.service import PlatformService


class OpenAPITests(unittest.TestCase):
    def setUp(self):
        self.service = PlatformService(db_path=":memory:")
        self.api = PlatformAPI(self.service)
        self.doc = build_openapi_document(self.api)

    def tearDown(self):
        self.service.close()

    def test_01_route_table_and_document_counts_match(self):
        route_count = len(self.api._routes)
        doc_count = sum(len(methods) for methods in self.doc["paths"].values())
        self.assertEqual(route_count, doc_count)
        for method, compiled, _auth, _handler in self.api._routes:
            path = _path_from_pattern(compiled.pattern)
            self.assertIn(path, self.doc["paths"])
            self.assertIn(method.lower(), self.doc["paths"][path])

    def test_02_document_loads_from_route_without_session(self):
        status, _headers, body = self.api.dispatch(
            "GET", "/api/v1/openapi.json", headers={}, body=b"")
        self.assertEqual(status, 200)
        loaded = json.loads(body.decode("utf-8"))
        self.assertIsInstance(loaded, dict)
        self.assertEqual(loaded.get("openapi"), "3.0.3")

    def test_03_every_path_has_nonempty_summary(self):
        for path, methods in self.doc["paths"].items():
            for method, operation in methods.items():
                self.assertTrue(operation.get("summary"),
                                msg="%s %s" % (method, path))

    def test_04_version_and_schema_version_match_code(self):
        self.assertEqual(self.doc["info"]["version"], __version__)
        self.assertEqual(self.doc["info"]["schema_version"],
                         self.service.db.schema_version())
        self.assertEqual(self.doc["info"]["x-schema-version"],
                         self.service.db.schema_version())


if __name__ == "__main__":
    unittest.main()
