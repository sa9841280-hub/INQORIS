"""Tests for the Phase 14 experiment CLI."""

import contextlib
import io
import json
import os
import tempfile
import unittest

from chaosmind.cli import main
from chaosmind.collab.execution_adapters import (
    AdapterNotFoundError,
    ExecutionAdapter,
    ExecutionOutcome,
    MAX_TIMEOUT_SECONDS,
    get_adapter,
    register_adapter,
)
from chaosmind.collab.service import PlatformService

METRICS = [
    {"name": "accuracy", "direction": "higher_is_better", "unit": "ratio"},
]


class _CliOutputAdapter(ExecutionAdapter):
    adapter_id = "test_cli_output_adapter"
    adapter_version = "1"
    supported_modes = ("simulated",)

    def capabilities(self):
        return {"deterministic": True,
                "max_timeout_seconds": MAX_TIMEOUT_SECONDS}

    def validate_inputs(self, request):
        return None

    def execute(self, request):
        output = request.inputs.get("output", {})
        if not isinstance(output, dict):
            output = {}
        return ExecutionOutcome(
            status="completed", output=output, metrics={}, warnings=[],
            error=None, adapter_id=self.adapter_id,
            adapter_version=self.adapter_version, duration_ms=0,
            deterministic=True)


def _ensure_adapter(adapter):
    try:
        return get_adapter(adapter.adapter_id)
    except AdapterNotFoundError:
        return register_adapter(adapter)


class ExperimentCLITests(unittest.TestCase):
    def setUp(self):
        _ensure_adapter(_CliOutputAdapter())
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.svc = PlatformService(db_path=self.db_path)
        alb = self.svc.register("alice", "alice@example.com", "password123")
        self.actor = alb["user"]["id"]
        org = self.svc.create_organization(self.actor, "Acme")
        project = self.svc.create_project(
            self.actor, "CLI Project", org_id=org["id"])
        self.project_id = project["id"]
        investigation = self.svc.create_investigation_record(
            self.actor, self.project_id, "CLI study", "Why?")
        self.investigation_id = investigation["id"]
        self.svc.add_investigation_ref(
            self.actor, self.investigation_id, "hypothesis", "hyp-1",
            label="H1")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _cli(self, *args):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = main(list(args))
        stdout = out.getvalue()
        parsed = None
        if stdout.strip():
            parsed = json.loads(stdout)
        return code, parsed, stdout, err.getvalue()

    def _common(self, after_action=True):
        return ["--actor", self.actor, "--db", self.db_path]

    def _create(self, title, *, accuracy=0.9, group="grp-cli"):
        inputs_path = os.path.join(self.tmp.name, "inputs.json")
        with open(inputs_path, "w", encoding="utf-8") as handle:
            json.dump({"output": {"accuracy": accuracy}}, handle)
        args = ["experiment", "create"] + self._common() + [
            "--project", self.project_id,
            "--investigation", self.investigation_id,
            "--title", title,
            "--objective", "Check model",
            "--hypothesis", "hyp-1",
            "--group", group,
            "--strategy", "manual",
            "--execution-mode", "simulated",
            "--inputs", "@" + inputs_path,
            "--parameters", '{"family": "easy"}',
            "--criteria",
            json.dumps([{"name": "acc high", "metric": "accuracy",
                         "operator": ">=", "value": 0.8,
                         "required": True}]),
            "--metrics", json.dumps(METRICS),
        ]
        return self._cli(*args)

    def _run_ready(self, exp_id):
        code, _, _, err = self._cli(
            "experiment", "transition", *self._common(), exp_id,
            "--to-state", "planned", "--reason", "ready")
        self.assertEqual(code, 0, msg=err)
        code, run, _, err = self._cli(
            "experiment", "run", *self._common(), exp_id,
            "--adapter", "test_cli_output_adapter", "--timeout", "30")
        self.assertEqual(code, 0, msg=err)
        return run

    def test_every_cli_action_prints_json(self):
        code, created, _, err = self._create("CLI experiment", accuracy=0.9)
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(created["title"], "CLI experiment")
        self.assertEqual(created["group_id"], "grp-cli")
        self.assertEqual(created["inputs"]["output"]["accuracy"], 0.9)
        exp_id = created["id"]
        code, listed, _, err = self._cli(
            "experiment", "--actor", self.actor, "--db", self.db_path,
            "list", "--project", self.project_id,
            "--investigation", self.investigation_id,
            "--group", "grp-cli", "--state", "draft")
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["id"], exp_id)
        code, shown, _, err = self._cli(
            "experiment", "show", *self._common(), exp_id)
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(shown["id"], exp_id)
        code, transitioned, _, err = self._cli(
            "experiment", "transition", *self._common(), exp_id,
            "--to-state", "planned", "--reason", "ready")
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(transitioned["state"], "planned")
        code, run, _, err = self._cli(
            "experiment", "run", *self._common(), exp_id,
            "--adapter", "test_cli_output_adapter", "--timeout", "30")
        self.assertEqual(code, 0, msg=err)
        for key in ("id", "experiment_id", "status", "seed", "output",
                    "metrics", "adapter_id"):
            self.assertIn(key, run)
        self.assertEqual(run["status"], "completed")
        code, runs, _, err = self._cli(
            "experiment", "runs", *self._common(), exp_id)
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(runs["total"], 1)
        self.assertEqual(runs["items"][0]["id"], run["id"])
        # Second run for comparison.
        code, second, _, err = self._create("CLI second", accuracy=0.7)
        self.assertEqual(code, 0, msg=err)
        run2 = self._run_ready(second["id"])
        code, comparison, _, err = self._cli(
            "experiment", "compare", *self._common(),
            "--project", self.project_id, run["id"], run2["id"],
            "--metrics", json.dumps(METRICS))
        self.assertEqual(code, 0, msg=err)
        for key in ("metrics", "missing_data", "uncertainty"):
            self.assertIn(key, comparison)
        best = {m["name"]: m["best_run_id"]
                for m in comparison["metrics"]}
        self.assertEqual(best["accuracy"], run["id"])
        code, validation, _, err = self._cli(
            "experiment", "validate", *self._common(), run["id"])
        self.assertEqual(code, 0, msg=err)
        for key in ("id", "overall", "kind", "criteria", "run_id"):
            self.assertIn(key, validation)
        self.assertEqual(validation["kind"], "automated")
        self.assertEqual(validation["overall"], "met")
        code, evidence, _, err = self._cli(
            "experiment", "evidence", *self._common(), run["id"],
            "--hypothesis", "hyp-1", "--relation", "supports",
            "--note", "cli note")
        self.assertEqual(code, 0, msg=err)
        for key in ("id", "target_type", "target_id", "relation", "note"):
            self.assertIn(key, evidence)
        self.assertEqual(evidence["target_type"], "evidence")
        self.assertEqual(evidence["target_id"], run["id"])
        self.assertEqual(evidence["relation"], "supports")
        self.assertEqual(evidence["note"], "cli note")

    def test_refused_calls_exit_nonzero_with_clear_message(self):
        code, parsed, stdout, err = self._cli(
            "experiment", "show", *self._common(), "missing-experiment")
        self.assertNotEqual(code, 0)
        self.assertIn("Error:", err)
        self.assertIn("not_found", err)
        self.assertIsNone(parsed)
        code, created, _, err = self._create("Refused experiment")
        self.assertEqual(code, 0, msg=err)
        code, parsed, stdout, err = self._cli(
            "experiment", "transition", *self._common(), created["id"],
            "--to-state", "completed")
        self.assertNotEqual(code, 0)
        self.assertIn("Error:", err)
        self.assertIn("validation_error", err)
        self.assertIsNone(parsed)
        code, parsed, stdout, err = self._cli(
            "experiment", "create", *self._common(),
            "--project", self.project_id,
            "--investigation", self.investigation_id,
            "--title", "Broken JSON", "--inputs", "{bad")
        self.assertNotEqual(code, 0)
        self.assertIn("Error:", err)
        code, parsed, stdout, err = self._cli(
            "experiment", "show", "--db", self.db_path,
            "missing-without-actor")
        self.assertNotEqual(code, 0)
        self.assertIn("--actor", err)


if __name__ == "__main__":
    unittest.main()
