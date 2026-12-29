"""Phase 15.1 adversarial tests: evidence direction, timeouts, providers.

All adapters here are rule-based or fake test adapters. Their output is not
language-model research and it is not independent scientific verification.
"""

from __future__ import annotations

import time
import unittest

from chaosmind.collab.agent_adapters import (
    AgentAdapter,
    LLMAdapterInterface,
    register_agent_adapter,
    unregister_agent_adapter,
    validate_agent_output,
)
from tests.phase15_support import Phase15Case, SUPPORT_ONLY_CLAIMS


def _empty_output(role, summary="adapter output"):
    return validate_agent_output({
        "role": role,
        "summary": summary,
        "findings": [],
        "evidence_refs": [],
        "questions": [],
        "challenges": [],
        "uncertainty": {"level": "low", "notes": "test adapter"},
    }, role=role)


def _finding_output(role, finding):
    return validate_agent_output({
        "role": role,
        "summary": "adapter output",
        "findings": [finding],
        "evidence_refs": [],
        "questions": [],
        "challenges": [],
        "uncertainty": {"level": "low", "notes": "test adapter"},
    }, role=role)


class _HangingResearcher(AgentAdapter):
    """Adapter that ignores its deadline, to test bounded scheduling."""

    adapter_id = "test_hanging_researcher"
    adapter_version = "1"
    provider = "test-hanging"
    deterministic = False
    thread_safe = True
    roles = ("researcher",)
    sleep_seconds = 4.0

    def capabilities(self):
        return {"deterministic": False, "roles": list(self.roles)}

    def execute(self, brief):
        time.sleep(self.sleep_seconds)
        return _finding_output(brief["role"], {
            "claim_id": None,
            "statement": "late output that must be discarded",
            "confidence": 0.9,
            "evidence_support": [],
            "evidence_contradict": [],
            "assumptions": [],
            "limitations": ["late output"],
        })


class _DeclaredDeterministicResearcher(AgentAdapter):
    adapter_id = "test_declared_deterministic_researcher"
    adapter_version = "1"
    provider = "test-declared"
    deterministic = True
    thread_safe = True
    roles = ("researcher",)

    def capabilities(self):
        return {"deterministic": True, "roles": list(self.roles)}

    def execute(self, brief):
        return _empty_output(brief["role"], summary="declared deterministic")


def _fake_transport(prompt, timeout):
    return {
        "role": "researcher",
        "summary": "fake provider output for tests",
        "findings": [],
        "evidence_refs": [],
        "questions": [],
        "challenges": [],
        "uncertainty": {"level": "medium", "notes": "fake transport"},
    }


def _register(svc, actor_id, name, role, adapter):
    register_agent_adapter(adapter, replace=True)
    unregister = (lambda: unregister_agent_adapter(adapter.adapter_id))
    svc.register_agent(actor_id, name, role, adapter_id=adapter.adapter_id)
    return unregister


class EvidenceDirectionTests(Phase15Case):
    """A claim is never supported by evidence recorded against it."""

    def _result(self, claims):
        run_id, run = self.run_to_end(claims=claims)
        self.assertEqual(run["status"], "completed")
        return self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]

    def test_contradicting_single_observation_is_never_support(self):
        claims = [{
            "id": "claim-contra",
            "statement": "The queue doubles throughput.",
            "evidence": [{"id": "ev-c", "summary": "load test shows no change",
                          "direction": "contradicts"}],
        }]
        result = self._result(claims)
        related = [f for f in result["findings"]
                   if f["claim_id"] == "claim-contra"]
        self.assertTrue(related)
        for finding in related:
            self.assertNotEqual(finding["classification"], "supported",
                                finding["statement"])
            self.assertFalse(finding["evidence_support"],
                             finding["statement"])
        self.assertTrue(any(f["classification"] == "contradicted"
                            for f in related))
        self.assertEqual(
            [f["claim_id"] for f in result["supported_findings"]], [])
        self.assertIn("claim-contra",
                      [f["claim_id"] for f in result["contradicted_findings"]])

    def test_ambiguous_shared_evidence_is_not_listed_as_support(self):
        claims = [
            {"id": "claim-a", "statement": "The cache helps.", "evidence": [
                {"id": "ev-shared", "summary": "one trial", "direction": "supports"}]},
            {"id": "claim-b", "statement": "The cache hurts.", "evidence": [
                {"id": "ev-shared", "summary": "one trial", "direction": "contradicts"}]},
        ]
        result = self._result(claims)
        for finding in result["findings"]:
            support = {ref["id"] for ref in finding["evidence_support"]}
            against = {ref["id"] for ref in finding["evidence_contradict"]}
            self.assertEqual(support & against, set(), finding["statement"])
        # A finding for one claim may use the item on one side only. The item
        # supports claim-a and contradicts claim-b, so each finding must follow
        # the direction recorded for its own claim.
        for finding in result["findings"]:
            support = {ref["id"] for ref in finding["evidence_support"]}
            against = {ref["id"] for ref in finding["evidence_contradict"]}
            if finding["claim_id"] == "claim-b":
                self.assertNotIn("ev-shared", support, finding["statement"])
                self.assertIn("ev-shared", against, finding["statement"])
            if finding["claim_id"] == "claim-a":
                self.assertIn("ev-shared", support, finding["statement"])
                self.assertNotIn("ev-shared", against, finding["statement"])
        # The shared item points both ways, so the shared finding states the
        # dependency and files it under neither side.
        shared = [f for f in result["findings"] if f["claim_id"] is None]
        self.assertTrue(shared)
        for finding in shared:
            self.assertNotIn("ev-shared",
                             {ref["id"] for ref in finding["evidence_support"]})
            self.assertNotIn("ev-shared",
                             {ref["id"] for ref in finding["evidence_contradict"]})
            self.assertIn("ev-shared", finding["statement"])

    def test_missing_evidence_is_never_reported_as_support(self):
        claims = [{
            "id": "claim-none",
            "statement": "The scheduler improves fairness.",
            "evidence": [],
        }]
        result = self._result(claims)
        related = [f for f in result["findings"]
                   if f["claim_id"] == "claim-none"]
        self.assertTrue(related)
        for finding in related:
            self.assertFalse(finding["evidence_support"])
            self.assertFalse(finding["evidence_contradict"])
            self.assertNotEqual(finding["classification"], "supported")
        self.assertIn("claim-none", [
            f["claim_id"] for f in result["insufficient_evidence"]])

    def test_mixed_evidence_stays_a_human_decision(self):
        claims = [{
            "id": "claim-both-directions",
            "statement": "The patch halves the error rate.",
            "evidence": [
                {"id": "ev-for", "summary": "trial A", "direction": "supports"},
                {"id": "ev-against", "summary": "trial B",
                 "direction": "contradicts"},
            ],
        }]
        result = self._result(claims)
        self.assertIn("claim-both-directions",
                      [f["claim_id"] for f in result["needs_human"]])
        for finding in result["findings"]:
            support = {ref["id"] for ref in finding["evidence_support"]}
            against = {ref["id"] for ref in finding["evidence_contradict"]}
            self.assertEqual(support & against, set())
            self.assertNotIn("ev-against", support)


class StoredResultOrderTests(Phase15Case):
    """The stored result must not depend on generated ids or timing."""

    @staticmethod
    def _without_timing(value):
        if isinstance(value, dict):
            return {
                key: StoredResultOrderTests._without_timing(item)
                for key, item in value.items()
                if key != "duration_ms"
            }
        if isinstance(value, list):
            return [StoredResultOrderTests._without_timing(item)
                    for item in value]
        return value

    def test_repeated_identical_runs_store_the_same_result(self):
        first = None
        for _ in range(5):
            created = self.create_run(seed=3)
            done = self.svc.run_orchestration(
                self.actor_id, created["run"]["id"])
            stored = done["run"]["result"]
            self.assertTrue(stored["needs_human"])
            if first is None:
                first = stored
                continue
            self.assertEqual(first["result_digest"], stored["result_digest"])
            self.assertEqual(first["needs_human"], stored["needs_human"])
            self.assertEqual(self._without_timing(first),
                             self._without_timing(stored))

    def test_repeated_runs_record_non_negative_elapsed_time(self):
        created = self.create_run(seed=3)
        done = self.svc.run_orchestration(
            self.actor_id, created["run"]["id"])
        stored = done["run"]["result"]
        self.assertTrue(stored["contributions"])
        for contribution in stored["contributions"]:
            self.assertIn("duration_ms", contribution)
            self.assertIsInstance(contribution["duration_ms"], int)
            self.assertGreaterEqual(contribution["duration_ms"], 0)


class BoundedTimeoutTests(Phase15Case):
    """A slow adapter cannot hold the run open past its task timeout."""

    def test_hanging_adapter_is_bounded_and_its_output_is_discarded(self):
        unregister = _register(
            self.svc, self.actor_id, "hanging-researcher", "researcher",
            _HangingResearcher())
        self.addCleanup(unregister)
        started = time.monotonic()
        run_id, run = self.run_to_end(
            claims=SUPPORT_ONLY_CLAIMS,
            limits={"task_timeout_seconds": 1, "max_attempts": 1},
        )
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 2.5,
                        "the run waited for the adapter instead of the timeout")
        self.assertEqual(run["status"], "failed")
        tasks = self.svc.list_orchestration_tasks(
            self.actor_id, run_id)["tasks"]
        by_role = {task["role"]: task for task in tasks}
        self.assertEqual(by_role["researcher"]["status"], "timeout")
        statements = [f["statement"] for f in
                      self.svc.get_orchestration_result(
                          self.actor_id, run_id)["result"]["findings"]]
        self.assertNotIn("late output that must be discarded", statements)
        events = self.svc.orchestration_events(
            self.actor_id, run_id)["events"]
        self.assertNotIn(
            "task.completed",
            [event["event"] for event in events
             if event.get("task_id") == by_role["researcher"]["id"]])


class ProviderReportingTests(Phase15Case):
    """The provider note quotes adapter identity and claims no verification."""

    def _note(self, claims=None):
        run_id, run = self.run_to_end(claims=claims or SUPPORT_ONLY_CLAIMS)
        self.assertEqual(run["status"], "completed")
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        return result, run_id

    def test_deterministic_only_run_keeps_the_honest_note(self):
        result, _ = self._note()
        self.assertEqual(
            result["provider_note"],
            "Only deterministic adapters ran in this environment. "
            "No language-model provider was called.")

    def test_custom_provider_is_named_and_not_called_deterministic(self):
        adapter = LLMAdapterInterface(
            transport=_fake_transport, provider="fake-provider",
            model_id="fake-model", adapter_id="test_fake_provider")
        self.addCleanup(unregister_agent_adapter, "test_fake_provider")
        register_agent_adapter(adapter, replace=True)
        self.svc.register_agent(
            self.actor_id, "fake-provider-researcher", "researcher",
            adapter_id="test_fake_provider")
        result, run_id = self._note()
        note = result["provider_note"]
        self.assertIn("fake-provider", note)
        self.assertIn("adapter reports non-determinism", note)
        self.assertNotIn("Only deterministic adapters ran", note)
        self.assertIn("No determinism claim is verified here", note)
        report = self.svc.orchestration_report(self.actor_id, run_id)
        self.assertIn("Determined by: " + note, report["markdown"])

    def test_custom_deterministic_adapter_is_reported_as_reported(self):
        unregister = _register(
            self.svc, self.actor_id, "declared-researcher", "researcher",
            _DeclaredDeterministicResearcher())
        self.addCleanup(unregister)
        result, _ = self._note()
        note = result["provider_note"]
        self.assertIn("test-declared", note)
        self.assertIn("adapter reports determinism", note)
        self.assertNotIn("Only deterministic adapters ran", note)
        contributors = {c["provider"]: c["deterministic"]
                        for c in result["contributions"]}
        self.assertTrue(contributors["test-declared"])
        self.assertTrue(contributors["deterministic"])


if __name__ == "__main__":
    unittest.main()
