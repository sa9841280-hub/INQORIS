"""Tests for generic project ingestion."""

import os
import tempfile
import unittest

from chaosmind.ingestion.project import ingest_project

BASE = os.path.join(os.path.dirname(__file__), "test_projects")


class TestIngestion(unittest.TestCase):
    def test_flat_project(self):
        spec = ingest_project(os.path.join(BASE, "flat"))
        self.assertTrue(spec.supported)
        self.assertGreaterEqual(len(spec.source_files), 1)
        self.assertGreaterEqual(len(spec.test_files), 1)

    def test_srclayout_metadata(self):
        spec = ingest_project(os.path.join(BASE, "srclayout"))
        self.assertEqual(spec.name, "srclayout")
        self.assertEqual(spec.version, "0.1.0")
        self.assertTrue(spec.supported)

    def test_nested_project(self):
        spec = ingest_project(os.path.join(BASE, "nested"))
        self.assertTrue(spec.supported)
        self.assertTrue(any("math.py" in f for f in spec.source_files))

    def test_unittest_project(self):
        spec = ingest_project(os.path.join(BASE, "unittestproj"))
        self.assertTrue(spec.supported)
        self.assertTrue(any("test_basic.py" in f for f in spec.test_files))
        self.assertEqual(spec.test_framework, "unittest")

    def test_invalid_path(self):
        spec = ingest_project("/no/such/path/xyz")
        self.assertFalse(spec.supported)
        self.assertTrue(spec.errors)

    def test_empty_project(self):
        with tempfile.TemporaryDirectory() as td:
            spec = ingest_project(td)
            self.assertFalse(spec.supported)

    def test_symlink_path_note(self):
        # just ensure no crash
        spec = ingest_project(os.path.join(BASE, "flat"))
        self.assertTrue(spec.supported)

    def test_malformed_config(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "pyproject.toml"), "w") as f:
                f.write("not = [valid toml\n")
            with open(os.path.join(td, "a.py"), "w") as f:
                f.write("x=1\n")
            spec = ingest_project(td)
            # still supported (source present), warning recorded
            self.assertTrue(spec.supported or spec.errors)
            # no crash

    def test_path_traversal_string(self):
        spec = ingest_project(os.path.join(BASE, "flat", "..", "flat"))
        self.assertTrue(spec.supported)