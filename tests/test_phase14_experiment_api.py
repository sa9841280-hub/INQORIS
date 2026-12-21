"""Tests for the Phase 14 experiment API routes."""

import json
import unittest

from chaosmind.collab.execution_adapters import (
    AdapterNotFoundError,
    ExecutionAdapter,
    ExecutionOutcome,
    MAX_TIMEOUT_SECONDS,
    get_adapter,
    register_adapter,
)
from tests.test_phase12_workspace_api import WorkspaceAPITests

METRICS = [
    {"name": "accuracy", "direction": "higher_is_better", "unit": "ratio"},
]


class _ApiOutputAdapter(ExecutionAdapter):
    adapter_id = "test_api_output_adapter"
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


class _ApiFailAdapter(_ApiOutputAdapter):
    adapter_id = "test_api_fail_adapter"

    def execute(self, request):
        raise RuntimeError("api adapter failure")


def _ensure_adapter(adapter):
    try:
        return get_adapter(adapter.adapter_id)
    except AdapterNotFoundError:
        return register_adapter(adapter)


class ExperimentAPITests(WorkspaceAPITests):
    def setUp(self):
        super().setUp()
        _ensure_adapter(_ApiOutputAdapter())
        _ensure_adapter(_ApiFailAdapter())
        self.project = self.svc.create_project(
            self.alice_id, "Experiment API Project", org_id=self.org["id"])
        self.investigation = self.svc.create_investigation_record(
            self.alice_id, self.project["id"], "Thermal study",
            "Why does cell 3 overheat?")

    def _member(self, username, role):
        user_id, token = self._register(username)
        email = username + "@example.com"
        org_inv = self.svc.invite_org_member(
            self.alice_id, self.org["id"], email, "viewer")
        self.svc.accept_invitation(user_id, org_inv["token"])
        proj_inv = self.svc.invite_project_member(
            self.alice_id, self.project["id"], email, role)
        self.svc.accept_invitation(user_id, proj_inv["token"])
        return user_id, token

    @staticmethod
    def _error(raw):
        return json.loads(raw.decode("utf-8"))["error"]

    def _create_exp(self, token=None, **overrides):
        body = {"investigation_id": self.investigation["id"],
                "title": "Run experiment"}
        body.update(overrides)
        st, _, raw = self._post(
            f"/api/projects/{self.project['id']}/experiments", body,
            token=token or self.alice_token)
        return st, json.loads(raw.decode("utf-8")), raw

    def _transition(self, exp_id, to_state, token=None, reason=None):
        body = {"to_state": to_state}
        if reason is not None:
            body["reason"] = reason
        return self._post(
            f"/api/experiments/{exp_id}/transition", body,
            token=token or self.alice_token)

    def _start_run(self, exp_id, token=None, adapter_id=None):
        body = {}
        if adapter_id is not None:
            body["adapter_id"] = adapter_id
        st, _, raw = self._post(
            f"/api/experiments/{exp_id}/runs", body,
            token=token or self.alice_token)
        return st, json.loads(raw.decode("utf-8"))

    def _completed_run(self, output, *, group_id="grp-a",
                       success_criteria=None, metrics=None):
        st, exp, _ = self._create_exp(
            group_id=group_id, inputs={"output": output},
            success_criteria=success_criteria or [],
            metrics=metrics or METRICS)
        self.assertEqual(st, 201)
        st, _, _ = self._transition(exp["id"], "planned")
        self.assertEqual(st, 200)
        st, run = self._start_run(
            exp["id"], adapter_id="test_api_output_adapter")
        self.assertEqual(st, 201)
        self.assertEqual(run["status"], "completed")
        return exp, run

    def test_create_list_get_patch_transition_archive_and_dependencies(self):
        st, exp, raw = self._create_exp(
            title="Initial title", group_id="grp-a",
            inputs={"x": 1}, parameters={"y": 2},
            success_criteria=[{"name": "c", "metric": "x",
                               "operator": ">=", "value": 1,
                               "required": True}],
            metrics=METRICS)
        self.assertEqual(st, 201)
        self.assertEqual(exp["title"], "Initial title")
        self.assertEqual(exp["state"], "draft")
        self.assertEqual(exp["version"], 1)
        st, _, raw = self._create_exp(bogus=1)
        self.assertEqual(st, 400)
        self.assertEqual(self._error(raw)["code"], "validation_error")
        body = {"investigation_id": self.investigation["id"]}
        st, _, raw = self._post(
            f"/api/projects/{self.project['id']}/experiments", body,
            token=self.alice_token)
        self.assertEqual(st, 400)
        self.assertEqual(self._error(raw)["code"], "validation_error")
        st, _, raw = self._get(
            f"/api/projects/{self.project['id']}/experiments"
            "?group_id=grp-a&state=draft&include_archived=false",
            token=self.alice_token)
        self.assertEqual(st, 200)
        listed = json.loads(raw.decode("utf-8"))
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["id"], exp["id"])
        st, _, raw = self._get(
            f"/api/projects/{self.project['id']}/experiments"
            "?investigation_id=" + self.investigation["id"],
            token=self.alice_token)
        self.assertEqual(st, 200)
        self.assertEqual(
            json.loads(raw.decode("utf-8"))["total"], 1)
        st, _, raw = self._get(
            f"/api/projects/{self.project['id']}/experiments?state=bogus",
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._get(
            f"/api/experiments/{exp['id']}", token=self.alice_token)
        self.assertEqual(st, 200)
        self.assertEqual(
            json.loads(raw.decode("utf-8"))["id"], exp["id"])
        st, _, raw = self._get(
            "/api/experiments/missing-experiment",
            token=self.alice_token)
        self.assertEqual(st, 404)
        self.assertEqual(self._error(raw)["code"], "not_found")
        st, _, raw = self._patch(
            f"/api/experiments/{exp['id']}",
            {"title": "Updated title", "base_version": 1},
            token=self.alice_token)
        self.assertEqual(st, 200)
        patched = json.loads(raw.decode("utf-8"))
        self.assertEqual(patched["title"], "Updated title")
        self.assertEqual(patched["version"], 2)
        st, _, raw = self._patch(
            f"/api/experiments/{exp['id']}",
            {"title": "Stale update", "base_version": 1},
            token=self.alice_token)
        self.assertEqual(st, 409)
        err = self._error(raw)
        self.assertEqual(err["code"], "version_conflict")
        self.assertIn("details", err)
        st, _, raw = self._patch(
            f"/api/experiments/{exp['id']}", {"bogus": 1},
            token=self.alice_token)
        self.assertEqual(st, 400)
        self.assertEqual(self._error(raw)["code"], "validation_error")
        st, _, raw = self._post(
            f"/api/experiments/{exp['id']}/transition", {},
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            f"/api/experiments/{exp['id']}/transition",
            {"to_state": "planned", "extra": 1}, token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._transition(exp["id"], "planned")
        self.assertEqual(st, 200)
        self.assertEqual(
            json.loads(raw.decode("utf-8"))["state"], "planned")
        st, _, raw = self._get(
            f"/api/experiments/{exp['id']}/state-events",
            token=self.alice_token)
        self.assertEqual(st, 200)
        events = json.loads(raw.decode("utf-8"))
        self.assertEqual(events["total"], 1)
        self.assertEqual(events["items"][0]["to_state"], "planned")
        st, _, raw = self._transition(exp["id"], "completed")
        self.assertEqual(st, 400)
        self.assertEqual(self._error(raw)["code"], "validation_error")
        # Dependency rule for queued.
        st, dep, _ = self._create_exp(title="Dependency")
        self.assertEqual(st, 201)
        st, _, raw = self._post(
            f"/api/experiments/{exp['id']}/dependencies", {},
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            f"/api/experiments/{exp['id']}/dependencies",
            {"depends_on_id": dep["id"], "extra": 1},
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            f"/api/experiments/{dep['id']}/dependencies",
            {"depends_on_id": dep["id"]}, token=self.alice_token)
        self.assertEqual(st, 400)
        self.assertEqual(self._error(raw)["code"], "validation_error")
        st, _, raw = self._post(
            f"/api/experiments/{exp['id']}/dependencies",
            {"depends_on_id": dep["id"]}, token=self.alice_token)
        self.assertEqual(st, 201)
        st, _, raw = self._post(
            f"/api/experiments/{exp['id']}/dependencies",
            {"depends_on_id": dep["id"]}, token=self.alice_token)
        self.assertEqual(st, 409)
        self.assertEqual(self._error(raw)["code"], "conflict")
        st, _, raw = self._get(
            f"/api/experiments/{exp['id']}/dependencies",
            token=self.alice_token)
        self.assertEqual(st, 200)
        deps = json.loads(raw.decode("utf-8"))
        self.assertEqual(deps["total"], 1)
        self.assertEqual(deps["dependencies"], [dep["id"]])
        st, _, raw = self._transition(exp["id"], "queued")
        self.assertEqual(st, 400)
        self.assertIn("dependency", self._error(raw)["message"])
        for state in ("planned", "queued", "running", "completed"):
            st, _, _ = self._transition(dep["id"], state)
            self.assertEqual(st, 200)
        st, _, raw = self._transition(exp["id"], "queued")
        self.assertEqual(st, 200)
        st, _, raw = self._transition(exp["id"], "cancelled")
        self.assertEqual(st, 400)
        st, _, raw = self._transition(
            exp["id"], "cancelled", reason="cancel it")
        self.assertEqual(st, 200)
        st, _, raw = self._post(
            f"/api/experiments/{exp['id']}/archive", {},
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            f"/api/experiments/{exp['id']}/archive",
            {"reason": "no longer needed"}, token=self.alice_token)
        self.assertEqual(st, 200)
        self.assertIsNotNone(
            json.loads(raw.decode("utf-8"))["archived_at"])
        st, _, raw = self._get(
            f"/api/projects/{self.project['id']}/experiments",
            token=self.alice_token)
        ids = [i["id"]
               for i in json.loads(raw.decode("utf-8"))["items"]]
        self.assertNotIn(exp["id"], ids)
        st, _, raw = self._get(
            f"/api/projects/{self.project['id']}/experiments"
            "?include_archived=true", token=self.alice_token)
        ids = [i["id"]
               for i in json.loads(raw.decode("utf-8"))["items"]]
        self.assertIn(exp["id"], ids)
        st, _, raw = self._transition(
            dep["id"], "running")
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            "/api/experiments/missing/transition",
            {"to_state": "planned"}, token=self.alice_token)
        self.assertEqual(st, 404)
        # Remove dependency flow.
        st, exp2, _ = self._create_exp(title="Dependent two")
        st, _, raw = self._post(
            f"/api/experiments/{exp2['id']}/dependencies",
            {"depends_on_id": dep["id"]}, token=self.alice_token)
        self.assertEqual(st, 201)
        st, _, raw = self._delete(
            f"/api/experiments/{exp2['id']}/dependencies/{dep['id']}",
            token=self.alice_token)
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(raw.decode("utf-8"))["removed"])
        st, _, raw = self._delete(
            f"/api/experiments/{exp2['id']}/dependencies/{dep['id']}",
            token=self.alice_token)
        self.assertEqual(st, 404)

    def test_comparison_route_returns_json_and_markdown(self):
        exp1, run1 = self._completed_run({"accuracy": 0.8})
        exp2, run2 = self._completed_run({"accuracy": 0.9})
        path = f"/api/projects/{self.project['id']}/experiment-comparisons"
        st, _, raw = self._post(
            path, {"run_ids": [run1["id"], run2["id"]],
                   "metrics": METRICS}, token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(raw.decode("utf-8"))
        for key in ("metrics", "missing_data", "uncertainty",
                    "report_markdown"):
            self.assertIn(key, data)
        self.assertEqual(data["metrics"][0]["best_run_id"], run2["id"])
        self.assertIn("## Metric: accuracy", data["report_markdown"])
        self.assertIn("never a real-world validation",
                      data["report_markdown"])
        st, _, raw = self._post(path, {}, token=self.alice_token)
        self.assertEqual(st, 400)
        self.assertEqual(self._error(raw)["code"], "validation_error")
        st, _, raw = self._post(
            path, {"run_ids": [run1["id"]], "bogus": 1},
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            path, {"run_ids": ["missing-run"]}, token=self.alice_token)
        self.assertEqual(st, 404)
        st, fail_exp, _ = self._create_exp(
            group_id="grp-a", inputs={"output": {}})
        self.assertEqual(st, 201)
        self._transition(fail_exp["id"], "planned")
        st, failed = self._start_run(
            fail_exp["id"], adapter_id="test_api_fail_adapter")
        self.assertEqual(st, 201)
        self.assertEqual(failed["status"], "failed")
        st, _, raw = self._post(
            path, {"run_ids": [run1["id"], failed["id"]]},
            token=self.alice_token)
        self.assertEqual(st, 400)
        self.assertIn("failed", self._error(raw)["message"])

    def test_validation_routes_and_review_rows(self):
        exp, run = self._completed_run(
            {"accuracy": 0.9},
            success_criteria=[{"name": "accuracy high",
                               "metric": "accuracy", "operator": ">=",
                               "value": 0.8, "required": True}])
        auto = self.svc.evaluate_experiment_run(self.alice_id, run["id"])
        self.assertEqual(auto["kind"], "automated")
        self.assertEqual(auto["overall"], "met")
        st, _, raw = self._get(
            f"/api/experiments/{exp['id']}/validations",
            token=self.alice_token)
        self.assertEqual(st, 200)
        listed = json.loads(raw.decode("utf-8"))
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["id"], auto["id"])
        st, _, raw = self._get(
            f"/api/experiment-validations/{auto['id']}",
            token=self.alice_token)
        self.assertEqual(st, 200)
        self.assertEqual(
            json.loads(raw.decode("utf-8"))["kind"], "automated")
        st, _, raw = self._get(
            "/api/experiment-validations/missing-validation",
            token=self.alice_token)
        self.assertEqual(st, 404)
        self.assertEqual(self._error(raw)["code"], "not_found")
        carol_id, carol_token = self._member("carol", "admin")
        st, _, raw = self._post(
            f"/api/experiment-validations/{auto['id']}/human-review",
            {"notes": "extra", "bogus": 1}, token=carol_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            f"/api/experiment-validations/{auto['id']}/human-review",
            {"notes": "carol checked"}, token=carol_token)
        self.assertEqual(st, 201)
        review = json.loads(raw.decode("utf-8"))
        self.assertNotEqual(review["id"], auto["id"])
        self.assertEqual(review["kind"], "human_review")
        self.assertEqual(review["overall"], auto["overall"])
        self.assertEqual(review["run_id"], run["id"])
        self.assertEqual(review["notes"], "carol checked")
        st, _, raw = self._get(
            f"/api/experiment-validations/{auto['id']}",
            token=self.alice_token)
        self.assertEqual(
            json.loads(raw.decode("utf-8"))["kind"], "automated")
        st, _, raw = self._post(
            f"/api/experiment-validations/{review['id']}/human-review",
            {"notes": "again"}, token=carol_token)
        self.assertEqual(st, 400)
        self.assertEqual(self._error(raw)["code"], "validation_error")
        st, _, raw = self._post(
            f"/api/experiment-validations/{review['id']}"
            "/independent-verification", {"notes": "same actor"},
            token=carol_token)
        self.assertEqual(st, 403)
        self.assertEqual(self._error(raw)["code"], "forbidden")
        exp2, run2 = self._completed_run(
            {"accuracy": 0.85},
            success_criteria=[{"name": "accuracy high",
                               "metric": "accuracy", "operator": ">=",
                               "value": 0.8, "required": True}])
        auto2 = self.svc.evaluate_experiment_run(
            self.alice_id, run2["id"])
        erin_id, _ = self._member("erin", "admin")
        second_review = self.svc.record_human_review(
            erin_id, auto2["id"], "erin human review")
        self.assertNotEqual(second_review["id"], auto2["id"])
        self.assertEqual(second_review["kind"], "human_review")
        self.assertEqual(second_review["validated_by"], erin_id)
        st, _, raw = self._post(
            f"/api/experiment-validations/{second_review['id']}"
            "/independent-verification", {"notes": "extra", "bogus": 1},
            token=carol_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            f"/api/experiment-validations/{second_review['id']}"
            "/independent-verification",
            {"notes": "independent check"}, token=carol_token)
        self.assertEqual(st, 201)
        verified = json.loads(raw.decode("utf-8"))
        self.assertEqual(verified["kind"], "independent_verification")
        self.assertEqual(verified["overall"], auto2["overall"])
        self.assertEqual(verified["run_id"], run2["id"])
        st, _, raw = self._post(
            f"/api/experiment-validations/{second_review['id']}"
            "/independent-verification", {"notes": "creator"},
            token=self.alice_token)
        self.assertEqual(st, 403)
        self.assertIn("creator", self._error(raw)["message"].lower())
        st, _, raw = self._post(
            "/api/experiment-validations/missing-validation"
            "/human-review", {"notes": "x"}, token=carol_token)
        self.assertEqual(st, 404)

    def test_evidence_routes(self):
        self.svc.add_investigation_ref(
            self.alice_id, self.investigation["id"], "hypothesis", "hyp-1",
            label="H1")
        _, run1 = self._completed_run({"accuracy": 0.9})
        _, run2 = self._completed_run({"accuracy": 0.4})
        st, _, raw = self._post(
            f"/api/experiment-runs/{run1['id']}/evidence", {},
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            f"/api/experiment-runs/{run1['id']}/evidence",
            {"hypothesis_id": "hyp-1", "relation": "supports",
             "bogus": 1}, token=self.alice_token)
        self.assertEqual(st, 400)
        st, _, raw = self._post(
            f"/api/experiment-runs/{run1['id']}/evidence",
            {"hypothesis_id": "hyp-1", "relation": "supports",
             "note": "matches H1"}, token=self.alice_token)
        self.assertEqual(st, 201)
        link = json.loads(raw.decode("utf-8"))
        self.assertEqual(link["target_type"], "evidence")
        self.assertEqual(link["target_id"], run1["id"])
        self.assertEqual(link["relation"], "supports")
        self.assertEqual(link["note"], "matches H1")
        st, _, raw = self._get(
            f"/api/experiment-runs/{run1['id']}/evidence",
            token=self.alice_token)
        self.assertEqual(st, 200)
        listed = json.loads(raw.decode("utf-8"))
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["relation"], "supports")
        self.assertEqual(listed["items"][0]["note"], "matches H1")
        st, _, raw = self._post(
            f"/api/experiment-runs/{run2['id']}/evidence",
            {"hypothesis_id": "hyp-1", "relation": "contradicts"},
            token=self.alice_token)
        self.assertEqual(st, 201)
        st, _, raw = self._post(
            f"/api/experiment-runs/{run1['id']}/evidence",
            {"hypothesis_id": "hyp-1", "relation": "contradicts"},
            token=self.alice_token)
        self.assertEqual(st, 409)
        self.assertEqual(self._error(raw)["code"], "conflict")
        st, _, raw = self._post(
            f"/api/experiment-runs/{run1['id']}/evidence",
            {"hypothesis_id": "hyp-missing", "relation": "supports"},
            token=self.alice_token)
        self.assertEqual(st, 400)
        self.assertEqual(self._error(raw)["code"], "validation_error")
        st, _, raw = self._post(
            f"/api/experiment-runs/{run1['id']}/evidence",
            {"hypothesis_id": "hyp-1", "relation": "neutral"},
            token=self.alice_token)
        self.assertEqual(st, 400)
        st, fail_exp, _ = self._create_exp(group_id="grp-a")
        self._transition(fail_exp["id"], "planned")
        st, failed = self._start_run(
            fail_exp["id"], adapter_id="test_api_fail_adapter")
        self.assertEqual(failed["status"], "failed")
        st, _, raw = self._post(
            f"/api/experiment-runs/{failed['id']}/evidence",
            {"hypothesis_id": "hyp-1", "relation": "supports"},
            token=self.alice_token)
        self.assertEqual(st, 400)
        self.assertIn("failed", self._error(raw)["message"])
        st, _, _ = self._get(
            "/api/experiment-runs/missing-run/evidence",
            token=self.alice_token)
        self.assertEqual(st, 404)
        st, _, _ = self._post(
            "/api/experiment-runs/missing-run/evidence",
            {"hypothesis_id": "hyp-1", "relation": "supports"},
            token=self.alice_token)
        self.assertEqual(st, 404)

    def test_permission_matrix_viewer_contributor_admin_outsider(self):
        bob_id, bob_token = self._member("bob", "viewer")
        erin_id, erin_token = self._member("erin", "contributor")
        carol_id, carol_token = self._member("carol", "admin")
        dave_id, dave_token = self._register("dave")
        self.svc.add_investigation_ref(
            self.alice_id, self.investigation["id"], "hypothesis", "hyp-1")
        done_exp, run = self._completed_run({"accuracy": 0.9})
        auto = self.svc.evaluate_experiment_run(self.alice_id, run["id"])
        st, draft, _ = self._create_exp(title="Permission target")
        st, dep, _ = self._create_exp(title="Permission dependency")
        st, _, raw = self._post(
            f"/api/experiments/{draft['id']}/dependencies",
            {"depends_on_id": dep["id"]}, token=self.alice_token)
        self.assertEqual(st, 201)
        project_path = f"/api/projects/{self.project['id']}/experiments"
        compare_path = (f"/api/projects/{self.project['id']}"
                        "/experiment-comparisons")
        # Viewer: reads allowed, writes forbidden.
        st, _, _ = self._get(project_path, token=bob_token)
        self.assertEqual(st, 200)
        st, _, _ = self._get(
            f"/api/experiments/{draft['id']}", token=bob_token)
        self.assertEqual(st, 200)
        st, _, _ = self._get(
            f"/api/experiments/{draft['id']}/state-events",
            token=bob_token)
        self.assertEqual(st, 200)
        st, _, _ = self._get(
            f"/api/experiments/{draft['id']}/dependencies",
            token=bob_token)
        self.assertEqual(st, 200)
        st, _, _ = self._post(
            compare_path, {"run_ids": [run["id"]]}, token=bob_token)
        self.assertEqual(st, 200)
        st, _, _ = self._get(
            f"/api/experiments/{done_exp['id']}/validations",
            token=bob_token)
        self.assertEqual(st, 200)
        st, _, _ = self._get(
            f"/api/experiment-validations/{auto['id']}", token=bob_token)
        self.assertEqual(st, 200)
        st, _, _ = self._get(
            f"/api/experiment-runs/{run['id']}/evidence", token=bob_token)
        self.assertEqual(st, 200)
        viewer_writes = (
            ("POST", project_path, {"investigation_id":
                                    self.investigation["id"],
                                    "title": "No"}),
            ("PATCH", f"/api/experiments/{draft['id']}",
             {"title": "No"}),
            ("POST", f"/api/experiments/{draft['id']}/transition",
             {"to_state": "planned"}),
            ("POST", f"/api/experiments/{draft['id']}/archive",
             {"reason": "not allowed"}),
            ("POST", f"/api/experiments/{draft['id']}/dependencies",
             {"depends_on_id": dep["id"]}),
            ("DELETE", f"/api/experiments/{draft['id']}/dependencies/"
                       f"{dep['id']}", None),
            ("POST", f"/api/experiment-validations/{auto['id']}"
                     "/human-review", {"notes": "no"}),
            ("POST", f"/api/experiment-validations/{auto['id']}"
                     "/independent-verification", {"notes": "no"}),
            ("POST", f"/api/experiment-runs/{run['id']}/evidence",
             {"hypothesis_id": "hyp-1", "relation": "supports"}),
        )
        for method, path, body in viewer_writes:
            if method == "POST":
                st, _, raw = self._post(path, body, token=bob_token)
            elif method == "PATCH":
                st, _, raw = self._patch(path, body, token=bob_token)
            else:
                st, _, raw = self._delete(path, token=bob_token)
            self.assertEqual(st, 403, msg=path)
            self.assertEqual(self._error(raw)["code"], "forbidden",
                             msg=path)
        # Contributor: creates and changes, but no admin actions.
        st, erin_exp, raw = self._create_exp(
            token=erin_token, title="Erin experiment")
        self.assertEqual(st, 201)
        st, _, _ = self._patch(
            f"/api/experiments/{erin_exp['id']}", {"title": "Erin updated"},
            token=erin_token)
        self.assertEqual(st, 200)
        st, _, _ = self._transition(erin_exp["id"], "planned",
                                    token=erin_token)
        self.assertEqual(st, 200)
        st, _, raw = self._post(
            f"/api/experiments/{erin_exp['id']}/archive",
            {"reason": "not admin"}, token=erin_token)
        self.assertEqual(st, 403)
        st, _, raw = self._post(
            f"/api/experiments/{erin_exp['id']}/dependencies",
            {"depends_on_id": dep["id"]}, token=erin_token)
        self.assertEqual(st, 201)
        st, _, _ = self._delete(
            f"/api/experiments/{erin_exp['id']}/dependencies/{dep['id']}",
            token=erin_token)
        self.assertEqual(st, 200)
        st, _, _ = self._post(
            compare_path, {"run_ids": [run["id"]]}, token=erin_token)
        self.assertEqual(st, 200)
        st, _, raw = self._post(
            f"/api/experiment-validations/{auto['id']}/human-review",
            {"notes": "no"}, token=erin_token)
        self.assertEqual(st, 403)
        st, _, raw = self._post(
            f"/api/experiment-runs/{run['id']}/evidence",
            {"hypothesis_id": "hyp-1", "relation": "supports"},
            token=erin_token)
        self.assertEqual(st, 201)
        # Admin: creates, archives and records reviews.
        st, carol_exp, raw = self._create_exp(
            token=carol_token, title="Carol experiment")
        self.assertEqual(st, 201)
        st, _, _ = self._patch(
            f"/api/experiments/{carol_exp['id']}", {"title": "Carol updated"},
            token=carol_token)
        self.assertEqual(st, 200)
        st, _, _ = self._transition(carol_exp["id"], "planned",
                                    token=carol_token)
        self.assertEqual(st, 200)
        st, _, raw = self._post(
            f"/api/experiments/{carol_exp['id']}/archive",
            {"reason": "admin archive"}, token=carol_token)
        self.assertEqual(st, 200)
        st, _, _ = self._post(
            f"/api/experiment-validations/{auto['id']}/human-review",
            {"notes": "carol admin review"}, token=carol_token)
        self.assertEqual(st, 201)
        # Outsider: every route hides resources with NotFound.
        outsider_requests = (
            ("POST", project_path,
             {"investigation_id": self.investigation["id"], "title": "No"}),
            ("GET", project_path, None),
            ("GET", f"/api/experiments/{draft['id']}", None),
            ("PATCH", f"/api/experiments/{draft['id']}",
             {"title": "No"}),
            ("POST", f"/api/experiments/{draft['id']}/transition",
             {"to_state": "planned"}),
            ("POST", f"/api/experiments/{draft['id']}/archive",
             {"reason": "not allowed"}),
            ("GET", f"/api/experiments/{draft['id']}/state-events", None),
            ("POST", f"/api/experiments/{draft['id']}/dependencies",
             {"depends_on_id": dep["id"]}),
            ("DELETE", f"/api/experiments/{draft['id']}/dependencies/"
                       f"{dep['id']}", None),
            ("GET", f"/api/experiments/{draft['id']}/dependencies", None),
            ("POST", compare_path, {"run_ids": [run["id"]]}),
            ("GET", f"/api/experiments/{done_exp['id']}/validations",
             None),
            ("GET", f"/api/experiment-validations/{auto['id']}", None),
            ("POST", f"/api/experiment-validations/{auto['id']}"
                     "/human-review", {"notes": "no"}),
            ("POST", f"/api/experiment-validations/{auto['id']}"
                     "/independent-verification", {"notes": "no"}),
            ("POST", f"/api/experiment-runs/{run['id']}/evidence",
             {"hypothesis_id": "hyp-1", "relation": "supports"}),
            ("GET", f"/api/experiment-runs/{run['id']}/evidence", None),
        )
        for method, path, body in outsider_requests:
            if method == "GET":
                st, _, raw = self._get(path, token=dave_token)
            elif method == "POST":
                st, _, raw = self._post(path, body, token=dave_token)
            elif method == "PATCH":
                st, _, raw = self._patch(path, body, token=dave_token)
            else:
                st, _, raw = self._delete(path, token=dave_token)
            self.assertEqual(st, 404, msg=path)
            self.assertEqual(self._error(raw)["code"], "not_found",
                             msg=path)


if __name__ == "__main__":
    unittest.main()
