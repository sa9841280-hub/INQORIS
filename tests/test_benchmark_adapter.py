"""Tests for the external benchmark adapter."""

import json
import os
import tempfile
import unittest

from chaosmind.benchmarks.adapter import (
    GroundTruth,
    evidence_line_matches,
    evidence_matches_ground_truth,
    load_bugsinpy_metadata,
    load_manifest,
    parse_key_value,
    validate_case,
    write_case_outputs,
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _case(root, case_id="case-1"):
    return {
        "case_id": case_id,
        "project": "demo",
        "repository_url": "https://example.invalid/demo",
        "license": "MIT",
        "buggy_revision": "a" * 40,
        "fixed_revision": "b" * 40,
        "buggy_root": "buggy",
        "fixed_root": "fixed",
        "test_file": "tests/test_demo.py",
        "test_command": ["python", "-m", "pytest", "tests/test_demo.py"],
        "ground_truth": {
            "defect_file": "demo.py",
            "defect_function": "add",
            "defect_lines": [3],
            "verification": "static diff inspection; dynamic execution blocked",
        },
    }


class TestBenchmarkAdapter(unittest.TestCase):
    def test_valid_manifest_and_ground_truth_separation(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "buggy", "demo.py"), "def add(a, b):\n    return a - b\n")
            _write(os.path.join(td, "fixed", "demo.py"), "def add(a, b):\n    return a + b\n")
            _write(os.path.join(td, "buggy", "tests", "test_demo.py"), "def test_add():\n    assert True\n")
            _write(os.path.join(td, "fixed", "tests", "test_demo.py"), "def test_add():\n    assert True\n")
            manifest = {"benchmark": "demo", "benchmark_revision": "r1", "cases": [_case(td)]}
            path = os.path.join(td, "manifest.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(manifest, handle)
            cases = load_manifest(path, base_dir=td)
            self.assertEqual(len(cases), 1)
            engine = cases[0].engine_input()
            truth = cases[0].ground_truth_payload()
            self.assertNotIn("ground_truth", engine)
            self.assertNotIn("defect_file", engine)
            self.assertNotIn("defect_function", engine)
            self.assertEqual(truth["defect_function"], "add")
            self.assertEqual(truth["defect_lines"], [3])

    def test_missing_revision_is_rejected(self):
        errors = validate_case({})
        self.assertTrue(errors)
        self.assertTrue(any("missing field" in e for e in errors))

    def test_invalid_revision_is_rejected(self):
        raw = _case(None)
        raw["buggy_revision"] = "not-a-sha"
        errors = validate_case(raw)
        self.assertTrue(any("buggy_revision" in e for e in errors))

    def test_equal_revisions_are_rejected(self):
        raw = _case(None)
        raw["fixed_revision"] = raw["buggy_revision"]
        errors = validate_case(raw)
        self.assertTrue(any("must differ" in e for e in errors))

    def test_missing_test_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "buggy", "demo.py"), "x = 1\n")
            _write(os.path.join(td, "fixed", "demo.py"), "x = 2\n")
            errors = validate_case(_case(td), base_dir=td)
            self.assertTrue(any("test_file not found" in e for e in errors))

    def test_ground_truth_file_must_exist_in_buggy_root(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "buggy", "demo.py"), "x = 1\n")
            _write(os.path.join(td, "fixed", "demo.py"), "x = 2\n")
            _write(os.path.join(td, "buggy", "tests", "test_demo.py"), "def test_x():\n    assert True\n")
            _write(os.path.join(td, "fixed", "tests", "test_demo.py"), "def test_x():\n    assert True\n")
            raw = _case(td)
            raw["ground_truth"]["defect_file"] = "missing.py"
            errors = validate_case(raw, base_dir=td)
            self.assertTrue(any("defect_file not found" in e for e in errors))

    def test_path_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            raw = _case(td)
            raw["buggy_root"] = "../outside"
            errors = validate_case(raw, base_dir=td)
            self.assertTrue(any("escapes base_dir" in e for e in errors))

    def test_write_outputs_creates_two_files(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "buggy", "demo.py"), "x = 1\n")
            _write(os.path.join(td, "fixed", "demo.py"), "x = 2\n")
            _write(os.path.join(td, "buggy", "tests", "test_demo.py"), "def test_x():\n    assert True\n")
            _write(os.path.join(td, "fixed", "tests", "test_demo.py"), "def test_x():\n    assert True\n")
            manifest = {"benchmark": "demo", "benchmark_revision": "r1", "cases": [_case(td)]}
            path = os.path.join(td, "manifest.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(manifest, handle)
            cases = load_manifest(path, base_dir=td)
            out = write_case_outputs(cases, os.path.join(td, "out"))
            self.assertTrue(os.path.isfile(out["engine_input"]))
            self.assertTrue(os.path.isfile(out["ground_truth"]))
            with open(out["engine_input"], encoding="utf-8") as handle:
                engine = json.load(handle)
            with open(out["ground_truth"], encoding="utf-8") as handle:
                truth = json.load(handle)
            self.assertNotIn("defect_function", engine[0])
            self.assertEqual(truth[0]["defect_function"], "add")

    def test_manifest_paths_are_canonical(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "buggy", "demo.py"), "def add(a, b):\n    return a - b\n")
            _write(os.path.join(td, "fixed", "demo.py"), "def add(a, b):\n    return a + b\n")
            _write(os.path.join(td, "buggy", "tests", "test_demo.py"), "def test_add():\n    assert True\n")
            _write(os.path.join(td, "fixed", "tests", "test_demo.py"), "def test_add():\n    assert True\n")
            raw = _case(td)
            raw["test_file"] = "tests\\test_demo.py"
            raw["ground_truth"]["defect_file"] = ".\\demo.py"
            manifest = {"benchmark": "demo", "benchmark_revision": "r1", "cases": [raw]}
            path = os.path.join(td, "manifest.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(manifest, handle)
            case = load_manifest(path, base_dir=td)[0]
            self.assertEqual(case.test_file, "tests/test_demo.py")
            self.assertEqual(case.test_file_original, "tests\\test_demo.py")
            self.assertEqual(case.ground_truth.defect_file, "demo.py")
            self.assertEqual(case.ground_truth.defect_file_original, ".\\demo.py")
            self.assertEqual(case.ground_truth_payload()["defect_file"], "demo.py")

    def test_ground_truth_path_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "buggy", "demo.py"), "x = 1\n")
            _write(os.path.join(td, "fixed", "demo.py"), "x = 2\n")
            _write(os.path.join(td, "buggy", "tests", "test_demo.py"), "def test_x():\n    assert True\n")
            _write(os.path.join(td, "fixed", "tests", "test_demo.py"), "def test_x():\n    assert True\n")
            raw = _case(td)
            raw["ground_truth"]["defect_file"] = "../outside.py"
            errors = validate_case(raw, base_dir=td)
            self.assertTrue(any("escapes the repository root" in e for e in errors))

    def test_evaluator_matching_uses_canonical_paths(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "buggy", "demo.py"), "x = 1\n")
            truth = GroundTruth(defect_file="demo.py", defect_function="add")
            root = os.path.join(td, "buggy")
            self.assertTrue(evidence_matches_ground_truth("demo.py::add", truth, root))
            self.assertTrue(evidence_matches_ground_truth("./demo.py::add", truth, root))
            self.assertFalse(evidence_matches_ground_truth("demo.py::sub", truth, root))
            self.assertFalse(evidence_matches_ground_truth("other.py::add", truth, root))
            self.assertFalse(evidence_matches_ground_truth("not-a-component", truth, root))
            self.assertTrue(evidence_line_matches([85, 90], [85]))
            self.assertFalse(evidence_line_matches([80], [85]))

    def test_parse_key_value(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "bug.info")
            _write(path, 'python_version="3.8.1"\nbuggy_commit_id="abc123"\n')
            data = parse_key_value(path)
            self.assertEqual(data["python_version"], "3.8.1")
            self.assertEqual(data["buggy_commit_id"], "abc123")

    def test_bugsinpy_metadata_reader(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "project.info"), 'github_url="https://example.invalid/p"\nstatus="OK"\n')
            _write(os.path.join(td, "bugs", "1", "bug.info"),
                   'python_version="3.8.1"\nbuggy_commit_id="a"*40\nfixed_commit_id="b"*40\ntest_file="tests/test_x.py"\n')
            _write(os.path.join(td, "bugs", "1", "run_test.sh"), "pytest tests/test_x.py\n")
            data = load_bugsinpy_metadata(td, 1)
            self.assertEqual(data["github_url"], "https://example.invalid/p")
            self.assertEqual(data["test_file"], "tests/test_x.py")
            self.assertIn("pytest", data["run_test"])


if __name__ == "__main__":
    unittest.main()
