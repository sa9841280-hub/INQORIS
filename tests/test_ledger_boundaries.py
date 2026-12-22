"""Focused ledger boundary tests."""

import os
import threading
import unittest
import tempfile
from pathlib import Path

from chaosmind.reproducibility.ledger import (
    LedgerError,
    ledger_path_for,
    publish_ledger,
)


def _result(run_id):
    return {"run_id": run_id, "value": 1}


class TestLedgerBoundaries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ledger_")

    def test_absolute_path_rejected_run_id(self):
        with self.assertRaises(LedgerError):
            ledger_path_for(self.tmp, "/abs/run")

    def test_absolute_path_rejected_windows_drive(self):
        with self.assertRaises(LedgerError):
            ledger_path_for(self.tmp, "C:\\run")

    def test_empty_run_id_rejected(self):
        with self.assertRaises(LedgerError):
            ledger_path_for(self.tmp, "")

    def test_none_run_id_rejected(self):
        with self.assertRaises(LedgerError):
            ledger_path_for(self.tmp, None)

    def test_nul_run_id_rejected(self):
        with self.assertRaises(LedgerError):
            ledger_path_for(self.tmp, "a\x00b")

    def test_path_traversal_rejected(self):
        with self.assertRaises(LedgerError):
            ledger_path_for(self.tmp, "../escape")

    def test_empty_filename_rejected(self):
        with self.assertRaises(LedgerError):
            publish_ledger(_result("r1"), self.tmp, filename="")

    def test_nul_filename_rejected(self):
        with self.assertRaises(LedgerError):
            publish_ledger(_result("r1"), self.tmp, filename="a\x00b")

    def test_absolute_filename_rejected(self):
        with self.assertRaises(LedgerError):
            publish_ledger(_result("r1"), self.tmp, filename="/abs.json")

    def test_existing_destination_protected(self):
        path = publish_ledger(_result("r1"), self.tmp)
        first = Path(path).read_text()
        with self.assertRaises(FileExistsError):
            publish_ledger(_result("r2"), self.tmp, filename=Path(path).name)
        self.assertEqual(Path(path).read_text(), first)

    def test_path_traversal_filename_rejected(self):
        with self.assertRaises(LedgerError):
            publish_ledger(_result("r1"), self.tmp, filename="../escape.json")

    def test_concurrent_publication_one_wins(self):
        barrier = threading.Barrier(2)
        results = {}

        def worker(i):
            barrier.wait()
            try:
                publish_ledger(_result("race"), self.tmp)
                results[i] = "ok"
            except FileExistsError:
                results[i] = "exists"
            except Exception as exc:  # pragma: no cover - unexpected
                results[i] = f"err:{exc}"

        t1 = threading.Thread(target=worker, args=(1,))
        t2 = threading.Thread(target=worker, args=(2,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        # Exactly one succeeds, the other sees an existing destination.
        self.assertEqual(sorted(results.values()), ["exists", "ok"])
        # The published record is not corrupted.
        path = list(Path(self.tmp).glob("*.ledger.json"))[0]
        from chaosmind.reproducibility.ledger import verify_ledger
        self.assertTrue(verify_ledger(path))

    def test_previously_published_record_untouched_after_failure(self):
        path = publish_ledger(_result("r1"), self.tmp)
        before = Path(path).read_bytes()
        try:
            publish_ledger(_result("r1"), self.tmp)
        except FileExistsError:
            pass
        self.assertEqual(Path(path).read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
