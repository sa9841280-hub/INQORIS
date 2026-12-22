"""Regression tests for the canonical repository path contract."""

import os
import tempfile
import unittest

from chaosmind.analysis.source import analyze_project
from chaosmind.ingestion.project import ingest_project
from chaosmind.paths import (
    PathContractError,
    canonical_repo_path,
    component_id,
    component_matches,
    is_within_root,
    normalize_component_id,
    path_identity,
    paths_equal,
    resolve_in_root,
    split_component_id,
    to_native,
    to_posix,
)


class TestCanonicalRelativePaths(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="chaosmind-paths-")
        os.makedirs(os.path.join(self.root, "pkg", "sub"))
        with open(os.path.join(self.root, "pkg", "mod.py"), "w") as handle:
            handle.write("x = 1\n")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.root, ignore_errors=True)

    def test_windows_separators_are_canonical(self):
        self.assertEqual(canonical_repo_path("pkg\\mod.py", self.root), "pkg/mod.py")

    def test_duplicate_separators_and_dot(self):
        self.assertEqual(
            canonical_repo_path("./pkg//sub/../mod.py", self.root), "pkg/mod.py")

    def test_parent_inside_root_is_allowed(self):
        self.assertEqual(
            canonical_repo_path("pkg/sub/../mod.py", self.root), "pkg/mod.py")

    def test_parent_escape_is_rejected(self):
        with self.assertRaises(PathContractError):
            canonical_repo_path("../outside.py", self.root)
        with self.assertRaises(PathContractError):
            canonical_repo_path("pkg/../../outside.py", self.root)

    def test_absolute_path_inside_root(self):
        absolute = os.path.join(self.root, "pkg", "mod.py")
        self.assertEqual(canonical_repo_path(absolute, self.root), "pkg/mod.py")

    def test_absolute_path_outside_root_is_rejected(self):
        outside = os.path.join(tempfile.gettempdir(), "chaosmind-outside.py")
        with self.assertRaises(PathContractError):
            canonical_repo_path(outside, self.root)

    def test_foreign_drive_and_drive_relative_are_rejected(self):
        with self.assertRaises(PathContractError):
            canonical_repo_path("C:relative.py", self.root)
        if os.name == "nt":
            root_drive = os.path.splitdrive(os.path.abspath(self.root))[0].rstrip(":").upper()
            foreign = "Z" if root_drive != "Z" else "Y"
            with self.assertRaises(PathContractError):
                canonical_repo_path(f"{foreign}:/tmp/x.py", self.root)
        else:
            with self.assertRaises(PathContractError):
                canonical_repo_path("C:/tmp/x.py", self.root)

    def test_unc_path_is_rejected(self):
        with self.assertRaises(PathContractError):
            canonical_repo_path("//server/share/x.py", self.root)

    def test_empty_path_is_rejected(self):
        with self.assertRaises(PathContractError):
            canonical_repo_path("", self.root)
        with self.assertRaises(PathContractError):
            canonical_repo_path("   ", self.root)

    def test_resolve_in_root_and_containment(self):
        resolved = resolve_in_root("pkg/mod.py", self.root, must_exist=True)
        self.assertTrue(os.path.isfile(resolved))
        self.assertTrue(is_within_root(resolved, self.root))
        self.assertFalse(is_within_root(os.path.join(self.root, ".."), self.root))

    def test_identity_keeps_original(self):
        identity = path_identity("./pkg//mod.py", self.root)
        self.assertEqual(identity.original, "./pkg//mod.py")
        self.assertEqual(identity.relative, "pkg/mod.py")
        self.assertFalse(identity.is_symlink)

    def test_case_is_preserved(self):
        self.assertEqual(canonical_repo_path("pkg/MOD.py", self.root), "pkg/MOD.py")

    def test_paths_equal_case_option(self):
        self.assertFalse(paths_equal("pkg/mod.py", "pkg/MOD.py"))
        self.assertTrue(paths_equal("pkg/mod.py", "pkg/MOD.py", case_sensitive=False))

    def test_to_native_round_trip(self):
        canonical = canonical_repo_path("pkg\\mod.py", self.root)
        self.assertEqual(to_posix(to_native(canonical)), "pkg/mod.py")

    def test_symlink_escape_rejected_when_checked(self):
        outside = tempfile.mkdtemp(prefix="chaosmind-outside-")
        link = os.path.join(self.root, "escape")
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available for this user")
        try:
            self.assertEqual(canonical_repo_path("escape", self.root), "escape")
            with self.assertRaises(PathContractError):
                canonical_repo_path("escape/x.py", self.root, check_symlinks=True)
        finally:
            import shutil
            shutil.rmtree(outside, ignore_errors=True)


class TestComponentPaths(unittest.TestCase):
    def test_component_id_is_forward_slash(self):
        self.assertEqual(component_id("pkg\\mod.py", "run"), "pkg/mod.py::run")

    def test_normalize_component_id(self):
        self.assertEqual(normalize_component_id("pkg\\sub//mod.py::func"),
                         "pkg/sub/mod.py::func")
        self.assertEqual(split_component_id("a/b.py::f"), ("a/b.py", "f"))

    def test_component_matches_ground_truth(self):
        self.assertTrue(component_matches("pkg/mod.py::run", "pkg\\mod.py", "run"))
        self.assertFalse(component_matches("pkg/mod.py::other", "pkg/mod.py", "run"))
        self.assertFalse(component_matches("pkg/other.py::run", "pkg/mod.py", "run"))
        self.assertFalse(component_matches("not-a-component", "pkg/mod.py", "run"))


class TestIngestionAndAnalysisPaths(unittest.TestCase):
    def test_ingestion_emits_canonical_paths(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "pkg"))
            os.makedirs(os.path.join(td, "tests"))
            with open(os.path.join(td, "pkg", "mod.py"), "w") as handle:
                handle.write("def run():\n    return 1\n")
            with open(os.path.join(td, "tests", "test_mod.py"), "w") as handle:
                handle.write("def test_run():\n    assert True\n")
            spec = ingest_project(td)
            for rel in spec.source_files + spec.test_files + spec.config_files:
                self.assertNotIn("\\", rel)
                self.assertNotIn("..", rel.split("/"))

    def test_analysis_component_ids_are_canonical(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "pkg"))
            with open(os.path.join(td, "pkg", "mod.py"), "w") as handle:
                handle.write("def run():\n    return 1\n")
            analysis = analyze_project(td, ["pkg\\mod.py"], [])
            self.assertEqual(analysis.all_components(), ["pkg/mod.py::run"])


if __name__ == "__main__":
    unittest.main()
