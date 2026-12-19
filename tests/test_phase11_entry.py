"""Tests for the Phase 11 domain workflow CLI entry."""

import argparse
import contextlib
import io
import json
import unittest

from chaosmind.core.workflow import WorkflowError, run_domain_workflow, solve_problem
from chaosmind.unified.registry import get_domain


def build_workflow_result(domain_name, seed=0):
    return run_domain_workflow(domain_name, seed=seed)


class RunDomainWorkflowTests(unittest.TestCase):
    def test_one_solved_stage(self):
        result = build_workflow_result("software_debugging", seed=0)
        self.assertEqual(len(result["stages"]), 1)
        self.assertEqual(result["stages"][0]["status"], "solved")
        self.assertTrue(result["validation"]["status"])

    def test_best_matches_solve_problem(self):
        domain = get_domain("software_debugging")
        problem = domain.build_problem()
        evaluator = domain.evaluator()
        direct = solve_problem(problem, evaluator, seed=0)
        direct_best = direct["final"]["best"]
        result = build_workflow_result("software_debugging", seed=0)
        wf_best = result["stages"][0]["best_candidate"]
        self.assertEqual(wf_best["candidate_id"],
                         direct_best["candidate_id"])

    def test_unknown_domain_raises_workflow_error(self):
        with self.assertRaises(WorkflowError) as ctx:
            build_workflow_result("bogus_domain", seed=0)
        message = str(ctx.exception)
        for name in ("engineering", "scientific", "software_debugging",
                     "software_debugging_generic"):
            self.assertIn(name, message)


class CmdWorkflowTests(unittest.TestCase):
    def test_json_output_has_workflow_id(self):
        from unittest import mock
        from chaosmind.cli import cmd_workflow
        canned = build_workflow_result("software_debugging", seed=0)
        args = argparse.Namespace(domain="software_debugging", seed=0,
                                  strategy="all", json=True)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer),                 mock.patch("chaosmind.cli.run_domain_workflow",
                           return_value=canned):
            code = cmd_workflow(args)
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload["workflow_id"], canned["workflow_id"])


if __name__ == "__main__":
    unittest.main()
