"""Tests for ledger publication safety and report no-overwrite behavior."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from chaosmind.reproducibility.ledger import (
    publish_ledger,
    verify_ledger,
    ledger_path_for,
    LedgerError,
)
from chaosmind.unified.report import write_reports


class TestLedgerPublication(unittest.TestCase):
    def test_publish_and_verify(self):
        with tempfile.TemporaryDirectory() as directory:
            result = {"run_id": "run-1", "value": 42}
            path = publish_ledger(result, directory)
            self.assertTrue(Path(path).exists())
            self.assertTrue(verify_ledger(path))

    def test_duplicate_run_id_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            result = {"run_id": "run-dup", "value": 1}
            publish_ledger(result, directory)
            with self.assertRaises(FileExistsError):
                publish_ledger({"run_id": "run-dup", "value": 2}, directory)

    def test_path_traversal_run_id_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(LedgerError):
                publish_ledger({"run_id": "../escape", "value": 1}, directory)

    def test_simple_filename_required(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(LedgerError):
                publish_ledger({"run_id": "run-1", "value": 1}, directory,
                               filename="nested/name.json")

    def test_destination_containment(self):
        with tempfile.TemporaryDirectory() as directory:
            # A run_id with a separator must be rejected.
            with self.assertRaises(LedgerError):
                ledger_path_for(directory, "a/b")

    def test_corruption_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = publish_ledger({"run_id": "run-corrupt", "value": 7}, directory)
            # Tamper with the file.
            p = Path(path)
            text = p.read_text(encoding="utf-8")
            p.write_text(text.replace("7", "8"), encoding="utf-8")
            with self.assertRaises(LedgerError):
                verify_ledger(path)

    def test_existing_record_untouched_on_duplicate(self):
        with tempfile.TemporaryDirectory() as directory:
            first = publish_ledger({"run_id": "run-keep", "value": "original"}, directory)
            original_text = Path(first).read_text(encoding="utf-8")
            try:
                publish_ledger({"run_id": "run-keep", "value": "replacement"}, directory)
            except FileExistsError:
                pass
            self.assertEqual(Path(first).read_text(encoding="utf-8"), original_text)


class TestReportPublication(unittest.TestCase):
    def _make_result(self, rid):
        return {
            "run_id": rid,
            "domain": "engineering",
            "problem": {"description": "d", "variables": [], "objectives": [],
                        "constraints": [], "assumptions": []},
            "experiments": {"n_planned": 1, "estimated_cost": 1.0},
            "evidence": {"contradictions": [], "uncertainty": {}},
            "final": {"best": None, "abstain": False, "reason": "r"},
            "limitations": [],
        }

    def test_writes_json_and_markdown(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self._make_result("run-report")
            json_path, md_path = write_reports(result, out_dir=directory)
            self.assertTrue(Path(json_path).exists())
            self.assertTrue(Path(md_path).exists())
            self.assertTrue(json_path.endswith(".json"))
            self.assertTrue(md_path.endswith(".md"))

    def test_collision_produces_unique_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self._make_result("run-collide")
            p1_json, p1_md = write_reports(result, out_dir=directory)
            # Second write with the same run id must not overwrite.
            p2_json, p2_md = write_reports(result, out_dir=directory)
            self.assertNotEqual(p1_json, p2_json)
            self.assertNotEqual(p1_md, p2_md)
            self.assertTrue(Path(p1_json).exists())
            self.assertTrue(Path(p2_json).exists())
            # Original content preserved.
            self.assertEqual(json.loads(Path(p1_json).read_text())["run_id"],
                             "run-collide")

    def test_no_overwrite_on_collision(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self._make_result("run-keep2")
            first_json, _ = write_reports(result, out_dir=directory)
            first_text = Path(first_json).read_text(encoding="utf-8")
            write_reports(result, out_dir=directory)
            # The first file's content is unchanged.
            self.assertEqual(Path(first_json).read_text(encoding="utf-8"), first_text)


if __name__ == "__main__":
    unittest.main()
