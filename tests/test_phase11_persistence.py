"""Tests for saving Phase 11 workflow runs in the collab database."""

import unittest

from chaosmind.collab.errors import UnauthorizedError

from tests.test_phase10_7c import make_service
from tests.test_phase11_workflow import make_single_problem, simple_evaluator
from chaosmind.core.workflow import run_problem_workflow


def build_workflow():
    problem = make_single_problem()
    return run_problem_workflow(problem, simple_evaluator)


class SaveProblemWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.svc, self.actor, self.tmp = make_service("wf")
        self.project = self.svc.create_project(
            self.actor, "WF Project", "desc", visibility="private")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_save_and_get_roundtrip(self):
        result = build_workflow()
        saved = self.svc.save_problem_workflow(
            self.actor, self.project["id"], result, domain="test")
        self.assertTrue(saved["id"])
        self.assertEqual(saved["status"], "completed")
        self.assertEqual(saved["validation_status"],
                         result["validation"]["status"])
        self.assertEqual(saved["problem_name"], result["problem_name"])
        self.assertEqual(len(saved["stages"]), len(result["stages"]))
        fetched = self.svc.get_problem_workflow(self.actor, saved["id"])
        self.assertEqual(fetched["id"], saved["id"])
        self.assertEqual(len(fetched["stages"]), len(result["stages"]))
        self.assertEqual(fetched["problem_name"], result["problem_name"])

    def test_repeated_save_creates_new_row(self):
        first = self.svc.save_problem_workflow(
            self.actor, self.project["id"], build_workflow())
        second = self.svc.save_problem_workflow(
            self.actor, self.project["id"], build_workflow())
        self.assertNotEqual(first["id"], second["id"])
        self.assertIsNotNone(
            self.svc.get_problem_workflow(self.actor, first["id"]))

    def test_save_refused_for_outsider(self):
        result = build_workflow()
        with self.assertRaises(UnauthorizedError):
            self.svc.save_problem_workflow(
                "ghost", self.project["id"], result)
        conn = self.svc.db.connect()
        try:
            count = conn.execute(
                "SELECT COUNT(*) FROM problem_workflows").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
