"""Phase 15 end-to-end cases A to G.

The only adapters used here are the deterministic test adapters. Their output
is not language-model research and it is not independent verification.
"""

from __future__ import annotations

import copy
import json
import unittest

from chaosmind.collab.agent_adapters import DeterministicSpecialistAdapter
from tests.phase15_support import (
    CLAIMS,
    OBJECTIVE,
    SUPPORT_ONLY_CLAIMS,
    Phase15Case,
)

VOLATILE_KEYS = {
    "run_id", "project_id", "investigation_id", "agent_id", "task_id",
    "origin_task_id", "finding_id", "challenge_id", "generated_at",
    "created_at", "resolved_by", "resolved_at", "status_updated_at",
    "duration_ms",
}


def strip_volatile(value):
    """Deep copy without generated ids and wall-clock timestamps."""
    if isinstance(value, dict):
        return {key: strip_volatile(item) for key, item in value.items()
                if key not in VOLATILE_KEYS}
    if isinstance(value, list):
        return [strip_volatile(item) for item in value]
    return value


class EndToEndCaseTests(Phase15Case):
    # Case A: a claim with supporting evidence is supported end to end.
    def test_case_a_supported_claim(self):
        run_id, run = self.run_to_end(claims=SUPPORT_ONLY_CLAIMS, seed=1)
        self.assertEqual(run["status"], "completed")
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        supported = {item["claim_id"]
                     for item in result["supported_findings"]}
        self.assertIn("claim-1-support", supported)
        entry = [item for item in result["findings"]
                 if item["claim_id"] == "claim-1-support"][0]
        self.assertEqual(entry["classification"], "supported")
        self.assertTrue(entry["evidence_support"])
        self.assertFalse(entry["evidence_contradict"])
        self.assertTrue(result["complete"])
        self.assertTrue(run["result_digest"])

    # Case B: a claim with contradicting evidence is contradicted.
    def test_case_b_contradicted_claim(self):
        run_id, run = self.run_to_end(claims=[CLAIMS[1]], seed=2)
        self.assertEqual(run["status"], "completed")
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        contradicted = {item["claim_id"]
                        for item in result["contradicted_findings"]}
        self.assertIn("claim-2-against", contradicted)
        entries = [item for item in result["findings"]
                   if item["claim_id"] == "claim-2-against"
                   and item["classification"] == "contradicted"]
        self.assertTrue(entries)
        self.assertTrue(entries[0]["evidence_contradict"])

    # Case C: contradicting evidence on the same claim needs a human.
    def test_case_c_conflicting_evidence_needs_human(self):
        run_id, run = self.run_to_end(claims=[CLAIMS[2]], seed=3)
        self.assertEqual(run["status"], "completed")
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        needs_human = {item["claim_id"] for item in result["needs_human"]}
        self.assertIn("claim-3-both", needs_human)
        accepted = [c for c in result["challenges"]
                    if c["status"] == "accepted"
                    and c["kind"] == "conflicting_evidence"]
        self.assertTrue(accepted)
        self.assertTrue(result["decisions_requiring_human_input"])
        tasks = self.svc.list_orchestration_tasks(
            self.actor_id, run_id)["tasks"]
        self.assertTrue(any(t["depth"] > 1 for t in tasks))

    # Case D: a claim with no evidence gets a structural challenge accepted.
    def test_case_d_insufficient_evidence(self):
        run_id, run = self.run_to_end(claims=[CLAIMS[3]], seed=4)
        self.assertEqual(run["status"], "completed")
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        insufficient = {item["claim_id"]
                        for item in result["insufficient_evidence"]}
        self.assertIn("claim-4-none", insufficient)
        accepted = [c for c in result["challenges"]
                    if c["status"] == "accepted"
                    and c["kind"] == "unsupported_claim"]
        self.assertTrue(accepted)
        self.assertTrue(result["unresolved_questions"])

    # Case E: the same flow through the documented API and permissions.
    def test_case_e_api_flow_and_permissions(self):
        create_path = f"/api/projects/{self.project['id']}/orchestrations"
        status, _, body = self.dispatch(
            "POST", create_path, token=self.token,
            body={"objective": OBJECTIVE, "claims": CLAIMS, "seed": 5},
        )
        self.assertEqual(status, 201)
        created = json.loads(body.decode("utf-8"))
        run_id = created["run"]["id"]
        self.assertEqual(len(created["tasks"]), 5)
        status, _, body = self.dispatch(
            "POST", f"/api/orchestrations/{run_id}/run",
            token=self.token, body={},
        )
        self.assertEqual(status, 200)
        ran = json.loads(body.decode("utf-8"))
        self.assertEqual(ran["run"]["status"], "completed")
        status, _, body = self.dispatch(
            "GET", f"/api/orchestrations/{run_id}/result", token=self.token)
        self.assertEqual(status, 200)
        result_payload = json.loads(body.decode("utf-8"))
        self.assertIn("result_digest", result_payload)
        self.assertIn("result", result_payload)
        status, _, body = self.dispatch(
            "GET", f"/api/orchestrations/{run_id}/report", token=self.token)
        self.assertEqual(status, 200)
        report = json.loads(body.decode("utf-8"))
        self.assertIn("multi-agent investigation report", report["markdown"])
        status, _, body = self.dispatch(
            "GET", f"/api/orchestrations/{run_id}/messages", token=self.token)
        self.assertEqual(status, 200)
        messages = json.loads(body.decode("utf-8"))
        self.assertGreater(messages["count"], 0)
        status, _, _ = self.dispatch(
            "GET", f"/api/orchestrations/{run_id}/result",
            token=self.other_token)
        self.assertIn(status, (403, 404))
        status, _, _ = self.dispatch(
            "GET", f"/api/orchestrations/{run_id}/result")
        self.assertEqual(status, 401)

    # Case F: stop, cancel and recover through the API.
    def test_case_f_cancel_and_resume_recovery(self):
        create_path = f"/api/projects/{self.project['id']}/orchestrations"
        status, _, body = self.dispatch(
            "POST", create_path, token=self.token,
            body={"objective": OBJECTIVE, "claims": SUPPORT_ONLY_CLAIMS},
        )
        self.assertEqual(status, 201)
        run_id = json.loads(body.decode("utf-8"))["run"]["id"]
        status, _, body = self.dispatch(
            "POST", f"/api/orchestrations/{run_id}/step",
            token=self.token, body={})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body.decode("utf-8"))["run"]["status"],
                         "paused")
        status, _, body = self.dispatch(
            "POST", f"/api/orchestrations/{run_id}/cancel",
            token=self.token, body={"reason": "operator cancelled the run"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body.decode("utf-8"))["run"]["status"],
                         "cancelled")
        status, _, _ = self.dispatch(
            "POST", f"/api/orchestrations/{run_id}/resume",
            token=self.token, body={})
        self.assertEqual(status, 409)
        status, _, body = self.dispatch(
            "POST", create_path, token=self.token,
            body={"objective": OBJECTIVE, "claims": SUPPORT_ONLY_CLAIMS},
        )
        second_id = json.loads(body.decode("utf-8"))["run"]["id"]
        status, _, _ = self.dispatch(
            "POST", f"/api/orchestrations/{second_id}/step",
            token=self.token, body={})
        self.assertEqual(status, 200)
        status, _, body = self.dispatch(
            "POST", f"/api/orchestrations/{second_id}/resume",
            token=self.token, body={"reason": "operator resumed the run"})
        self.assertEqual(status, 200)
        resumed = json.loads(body.decode("utf-8"))["run"]
        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(resumed["resume_count"], 1)


class CaseGReproducibilityTests(unittest.TestCase):
    """Case G: identical inputs on two separate fresh databases."""

    def _run_on_fresh_database(self):
        from tests.phase15_support import new_environment
        env = new_environment()
        svc = env["svc"]
        created = svc.create_orchestration(
            env["actor_id"], env["project"]["id"], OBJECTIVE,
            claims=CLAIMS, seed=5,
        )
        run_id = created["run"]["id"]
        run = svc.run_orchestration(env["actor_id"], run_id)["run"]
        payload = svc.get_orchestration_result(env["actor_id"], run_id)
        report = svc.orchestration_report(env["actor_id"], run_id)
        evidence_count = None
        with svc.db.transaction() as conn:
            evidence_count = conn.execute(
                "SELECT COUNT(*) AS n FROM agent_run_evidence "
                "WHERE run_id = ?", (run_id,)).fetchone()["n"]
        svc.close()
        env["tmp"].cleanup()
        return payload, report, run, evidence_count

    def test_case_g_two_fresh_databases_have_identical_results(self):
        first_payload, first_report, first_run, first_evidence = \
            self._run_on_fresh_database()
        second_payload, second_report, second_run, second_evidence = \
            self._run_on_fresh_database()
        self.assertEqual(first_run["status"], "completed")
        self.assertEqual(second_run["status"], "completed")
        self.assertEqual(first_payload["result_digest"],
                         second_payload["result_digest"])
        first = copy.deepcopy(first_payload["result"])
        second = copy.deepcopy(second_payload["result"])
        # Content lists that must be byte-for-byte identical.
        for key in ("summary", "findings", "supported_findings",
                    "contradicted_findings", "unresolved_disagreements",
                    "insufficient_evidence", "needs_human",
                    "decisions_requiring_human_input", "challenges",
                    "evidence", "limitations", "uncertainty",
                    "unresolved_questions", "provider_note", "objective",
                    "seed", "config_fingerprint", "complete",
                    "result_digest", "schema_version"):
            self.assertEqual(first[key], second[key],
                             "result key differs: " + key)
        # The whole stored result is identical after dropping generated ids.
        self.assertEqual(strip_volatile(first), strip_volatile(second))
        self.assertEqual(first_evidence, second_evidence)
        # The report differs only in the per-run ids and run time lines.
        def report_body(text):
            lines = []
            for line in text.splitlines():
                if line.startswith("- Run: ") or line.startswith("Run time:"):
                    continue
                if line.startswith("- Run id: "):
                    continue
                lines.append(line)
            return "\n".join(lines)
        self.assertEqual(report_body(first_report["markdown"]),
                         report_body(second_report["markdown"]))
        self.assertEqual(first_report["result_digest"],
                         second_report["result_digest"])
        # The result honestly states that no model provider was called.
        self.assertIn("No language-model provider was called",
                      first["provider_note"])


class AdapterHonestyTests(unittest.TestCase):
    def test_deterministic_adapter_never_claims_model_research(self):
        adapter = DeterministicSpecialistAdapter()
        caps = adapter.capabilities()
        self.assertFalse(caps["llm"])
        self.assertFalse(caps["real_world_validation"])
        self.assertIn("not model research", caps["notes"])


if __name__ == "__main__":
    unittest.main()
