"""Tests for the blind static benchmark pipeline."""

import json
import os
import tempfile
import unittest

from chaosmind.benchmarks.static_engine import (
    ALLOWED_KEYS,
    diagnose_static,
    validate_engine_input,
)
from chaosmind.benchmarks.static_eval import (
    discover_source_files,
    prepare,
    random_ranking,
    rank_metrics,
    run,
    score,
    structural_ranking,
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _make_case(td, defect_file="pkg/a.py", defect_function="alpha"):
    case_root = os.path.join(td, "case")
    _write(os.path.join(case_root, "buggy", "pkg", "a.py"),
           "def alpha(value):\n    return value - 1\n")
    _write(os.path.join(case_root, "buggy", "pkg", "b.py"),
           "from pkg.a import alpha\n\n\ndef beta(value):\n    return alpha(value)\n")
    _write(os.path.join(case_root, "buggy", "tests", "test_a.py"),
           "from pkg.a import alpha\n\ndef test_alpha():\n    assert alpha(2) == 2\n")
    _write(os.path.join(case_root, "fixed", "pkg", "a.py"),
           "def alpha(value):\n    return value + 1\n")
    _write(os.path.join(case_root, "fixed", "pkg", "b.py"),
           "from pkg.a import alpha\n\n\ndef beta(value):\n    return alpha(value)\n")
    manifest = {
        "benchmark": "demo",
        "benchmark_revision": "r1",
        "cases": [{
            "case_id": "demo-1",
            "project": "demo",
            "repository_url": "https://example.invalid/demo",
            "license": "MIT",
            "buggy_revision": "a" * 40,
            "fixed_revision": "b" * 40,
            "buggy_root": "case/buggy",
            "fixed_root": "case/fixed",
            "test_file": "tests/test_a.py",
            "test_command": ["python", "-m", "pytest"],
            "ground_truth": {
                "defect_file": defect_file,
                "defect_function": defect_function,
                "defect_lines": [2],
                "verification": "static diff inspection",
            },
        }],
    }
    path = os.path.join(td, "manifest.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle)
    return path


class TestBlindEngineInput(unittest.TestCase):
    def test_input_has_exactly_allowed_keys_and_no_tests(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = _make_case(td)
            work = os.path.join(td, "work")
            prepared = prepare(manifest, td, work)
            self.assertEqual(len(prepared["prepared"]), 1)
            item = prepared["prepared"][0]
            with open(item["engine_input"], encoding="utf-8") as handle:
                payload = json.load(handle)
            self.assertEqual(set(payload), set(ALLOWED_KEYS))
            self.assertEqual(payload["source_files"], ["pkg/a.py", "pkg/b.py"])
            text = json.dumps(payload)
            self.assertNotIn("defect", text)
            self.assertNotIn("ground_truth", text)
            self.assertNotIn("test_a", text)
            self.assertNotIn("fixed", text)

    def test_snapshot_contains_only_buggy_sources(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = _make_case(td)
            item = prepare(manifest, td, os.path.join(td, "work"))["prepared"][0]
            copied = []
            for dirpath, _, filenames in os.walk(item["snapshot_root"]):
                for name in filenames:
                    copied.append(os.path.relpath(
                        os.path.join(dirpath, name), item["snapshot_root"]).replace("\\", "/"))
            self.assertEqual(sorted(copied), ["pkg/a.py", "pkg/b.py"])
            with open(os.path.join(item["snapshot_root"], "pkg", "a.py"),
                      encoding="utf-8") as handle:
                self.assertIn("value - 1", handle.read())
            self.assertFalse(os.path.exists(os.path.join(item["snapshot_root"], "tests")))
            self.assertFalse(os.path.exists(os.path.join(item["snapshot_root"], "fixed")))

    def test_ground_truth_key_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_engine_input({
                "case_id": "x", "project": "x", "snapshot_root": ".",
                "source_files": ["a.py"], "ground_truth": {"defect_file": "a.py"},
            })

    def test_test_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "tests"))
            _write(os.path.join(td, "tests", "test_a.py"), "x = 1\n")
            with self.assertRaises(ValueError):
                validate_engine_input({
                    "case_id": "x", "project": "x", "snapshot_root": td,
                    "source_files": ["tests/test_a.py"],
                })

    def test_engine_abstains_without_test_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = _make_case(td)
            item = prepare(manifest, td, os.path.join(td, "work"))["prepared"][0]
            with open(item["engine_input"], encoding="utf-8") as handle:
                payload = json.load(handle)
            result = diagnose_static(payload)
            self.assertEqual(result["status"], "abstained")
            self.assertTrue(result["abstain"])
            self.assertIn("no failing tests", result["reason"])
            self.assertTrue(result["file_ranking"])
            self.assertEqual(result["records_count"], 0)
            self.assertNotIn("defect_file", json.dumps(result))

    def test_excluded_case_is_not_prepared(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = _make_case(td)
            prepared = prepare(manifest, td, os.path.join(td, "work"),
                               exclude=("demo-1",))
            self.assertEqual(prepared["prepared"], [])
            self.assertEqual(prepared["excluded"][0]["case_id"], "demo-1")

    def test_missing_license_blocks_case(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = _make_case(td)
            with open(manifest, encoding="utf-8") as handle:
                data = json.load(handle)
            data["cases"][0]["license"] = ""
            with open(manifest, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            prepared = prepare(manifest, td, os.path.join(td, "work"))
            self.assertEqual(prepared["prepared"], [])
            self.assertIn("license", prepared["blocked"][0]["reason"])


class TestRankingsAndMetrics(unittest.TestCase):
    def test_source_discovery_skips_test_directories(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "pkg", "a.py"), "x = 1\n")
            _write(os.path.join(td, "pkg", "tests", "test_a.py"), "x = 1\n")
            _write(os.path.join(td, "tests", "test_b.py"), "x = 1\n")
            self.assertEqual(discover_source_files(td), ["pkg/a.py"])

    def test_random_ranking_is_seeded(self):
        files = ["a.py", "b.py", "c.py", "d.py"]
        self.assertEqual(random_ranking(files, 7), random_ranking(files, 7))
        self.assertEqual(sorted(random_ranking(files, 7)), sorted(files))

    def test_structural_ranking_is_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            _write(os.path.join(td, "a.py"), "def alpha():\n    return 1\n")
            _write(os.path.join(td, "b.py"),
                   "from a import alpha\n\ndef beta():\n    return alpha()\n")
            first = structural_ranking(td, ["a.py", "b.py"])
            second = structural_ranking(td, ["a.py", "b.py"])
            self.assertEqual(first, second)
            self.assertEqual(first[0][0], "a.py")
            self.assertGreater(first[1]["a.py"], 0.0)

    def test_rank_metrics(self):
        self.assertEqual(rank_metrics(["a.py", "b.py"], "a.py")["top1"], True)
        self.assertEqual(rank_metrics(["a.py", "b.py", "c.py"], "c.py")["top3"], True)
        self.assertAlmostEqual(rank_metrics(["a.py", "b.py"], "b.py")["reciprocal_rank"], 0.5)
        missing = rank_metrics(["a.py"], "z.py")
        self.assertIsNone(missing["rank"])
        self.assertEqual(missing["reciprocal_rank"], 0.0)
        abstract = rank_metrics(None, "a.py")
        self.assertFalse(abstract["applicable"])


class TestEndToEnd(unittest.TestCase):
    def test_run_scores_after_engine_and_is_reproducible(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = _make_case(td)
            out1 = os.path.join(td, "r1.json")
            out2 = os.path.join(td, "r2.json")
            r1 = run(manifest, td, os.path.join(td, "work1"), out1)
            r2 = run(manifest, td, os.path.join(td, "work2"), out2)

            case = r1["cases"][0]
            self.assertEqual(case["chaosmind"]["status"], "abstained")
            self.assertEqual(case["ground_truth"]["defect_file"], "pkg/a.py")
            self.assertTrue(case["defect_file_in_engine_sources"])
            self.assertFalse(r1["evaluation"]["external_code_executed"])

            # The engine output exists before scoring and has no ground truth.
            diagnosis_path = os.path.join(td, "work1", "cases", "demo-1", "diagnosis.json")
            with open(diagnosis_path, encoding="utf-8") as handle:
                diagnosis = json.load(handle)
            for key in ("defect_file", "defect_function", "defect_lines",
                        "ground_truth"):
                self.assertNotIn(key, diagnosis)

            self.assertEqual(r1["cases"], r2["cases"])
            self.assertEqual(r1["summary"], r2["summary"])

            with open(out1, "rb") as handle:
                hash1 = __import__("hashlib").sha256(handle.read()).hexdigest()
            with open(out2, "rb") as handle:
                hash2 = __import__("hashlib").sha256(handle.read()).hexdigest()
            self.assertEqual(hash1, hash2)

    def test_invalid_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "manifest.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"benchmark": "x", "benchmark_revision": "r", "cases": []}, handle)
            with self.assertRaises(ValueError):
                prepare(path, td, os.path.join(td, "work"))


if __name__ == "__main__":
    unittest.main()
