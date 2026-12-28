"""Phase 15 orchestration, communication, synthesis and resilience tests."""

from __future__ import annotations

import time
import unittest

from chaosmind.collab.agent_adapters import (
    AgentAdapter,
    AgentAdapterError,
    LLMAdapterInterface,
    register_agent_adapter,
    unregister_agent_adapter,
    validate_agent_output,
)
from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from chaosmind.collab.agent_orchestration import DEFAULT_LIMITS, HARD_LIMITS
from tests.phase15_support import (
    CLAIMS,
    OBJECTIVE,
    SUPPORT_ONLY_CLAIMS,
    Phase15Case,
)


def _empty_output(role, summary="adapter output", **extra):
    output = {
        "role": role,
        "summary": summary,
        "findings": [],
        "evidence_refs": [],
        "questions": [],
        "challenges": [],
        "uncertainty": {"level": "low", "notes": "test adapter"},
    }
    output.update(extra)
    return validate_agent_output(output, role=role)


class _FlakyResearcher(AgentAdapter):
    adapter_id = "test_flaky_researcher"
    roles = ("researcher",)
    deterministic = True
    thread_safe = True

    def __init__(self):
        self.calls = 0

    def capabilities(self):
        return {"deterministic": True, "roles": list(self.roles)}

    def execute(self, brief):
        self.calls += 1
        if self.calls == 1:
            raise AgentAdapterError("simulated transient failure")
        return _empty_output(brief["role"], summary="recovered on retry")


class _SlowResearcher(AgentAdapter):
    adapter_id = "test_slow_researcher"
    roles = ("researcher",)
    deterministic = True
    thread_safe = True

    def capabilities(self):
        return {"deterministic": True, "roles": list(self.roles)}

    def execute(self, brief):
        time.sleep(1.1)
        return _empty_output(brief["role"], summary="too slow")


class _SkepticalCritic(AgentAdapter):
    adapter_id = "test_skeptical_critic"
    roles = ("critic",)
    deterministic = True
    thread_safe = True

    def capabilities(self):
        return {"deterministic": True, "roles": list(self.roles)}

    def execute(self, brief):
        target = None
        for finding in brief.get("prior_findings") or []:
            if finding.get("evidence_support"):
                target = finding
                break
        challenges = []
        if target is not None:
            challenges.append({
                "finding_ref": target["id"],
                "claim_id": target.get("claim_id"),
                "kind": "unsupported_claim",
                "argument": "test challenge against a cited finding",
                "evidence_refs": [],
            })
        return _empty_output(
            brief["role"], summary="skeptical critic output",
            challenges=challenges,
            evidence_refs=[{"type": "evidence", "id": "not-in-run"}],
        )


class DecompositionTests(Phase15Case):
    def test_create_builds_five_tasks_with_dependencies(self):
        created = self.create_run()
        run = created["run"]
        tasks = created["tasks"]
        self.assertEqual(run["status"], "created")
        self.assertEqual([t["role"] for t in tasks],
                         ["researcher", "analyst", "experimenter",
                          "critic", "synthesizer"])
        by_id = {t["id"]: t for t in tasks}
        by_role = {t["role"]: t for t in tasks}
        self.assertEqual(by_role["researcher"]["depends_on"], [])
        self.assertEqual(by_role["analyst"]["depends_on"], [])
        self.assertEqual(by_role["experimenter"]["depends_on"], [])
        critic_deps = set(by_role["critic"]["depends_on"])
        self.assertEqual(critic_deps, {
            by_role["researcher"]["id"], by_role["analyst"]["id"],
            by_role["experimenter"]["id"],
        })
        self.assertEqual(by_role["synthesizer"]["depends_on"],
                         [by_role["critic"]["id"]])
        for task in tasks:
            self.assertEqual(task["status"], "pending")
            self.assertEqual(task["depth"], 1)
            self.assertEqual(task["attempt"], 0)
            self.assertTrue(task["agent_id"])

    def test_invalid_limits_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.create_run(limits={"max_tasks": 0})
        with self.assertRaises(ValidationError):
            self.create_run(limits={"not_a_limit": 1})
        with self.assertRaises(ValidationError):
            self.create_run(limits={"max_tasks": HARD_LIMITS["max_tasks"] + 1})
        with self.assertRaises(ValidationError):
            self.create_run(limits={"max_tasks": "many"})

    def test_invalid_claims_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.create_run(claims=[{"id": "c1", "statement": "x",
                                     "evidence": [{"id": "e1",
                                                   "direction": "maybe"}]}])
        with self.assertRaises(ValidationError):
            self.create_run(claims=[{"statement": ""}])
        with self.assertRaises(ValidationError):
            self.create_run(claims=[
                {"id": "dup", "statement": "one"},
                {"id": "dup", "statement": "two"},
            ])

    def test_default_and_hard_limits_are_bounded(self):
        for key, value in DEFAULT_LIMITS.items():
            self.assertIn(key, HARD_LIMITS)
            self.assertLessEqual(value, HARD_LIMITS[key])


class DeterministicExecutionTests(Phase15Case):
    def test_run_completes_and_records_traceable_result(self):
        run_id, run = self.run_to_end(claims=SUPPORT_ONLY_CLAIMS)
        self.assertEqual(run["status"], "completed")
        self.assertTrue(run["result"]["complete"])
        self.assertTrue(run["result_digest"])
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        self.assertEqual(result["summary"]["findings"] > 0, True)
        self.assertEqual(result["schema_version"], "1")
        self.assertIn("deterministic adapters", result["provider_note"].lower())
        self.assertIn("No language-model provider was called",
                      result["provider_note"])
        report = self.svc.orchestration_report(self.actor_id, run_id)
        self.assertIn("multi-agent investigation report", report["markdown"])
        self.assertIn(
            "Determined by: " + result["provider_note"],
            report["markdown"],
        )
        self.assertIn("Run time:", report["markdown"])

    def test_same_inputs_on_the_same_database_give_the_same_digest(self):
        first_id, first = self.run_to_end(seed=3)
        second_id, second = self.run_to_end(seed=3)
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(first["result_digest"], second["result_digest"])

        def _strip_duration(value):
            if isinstance(value, dict):
                return {key: _strip_duration(item) for key, item in value.items()
                        if key != "duration_ms"}
            if isinstance(value, list):
                return [_strip_duration(item) for item in value]
            return value

        self.assertEqual(_strip_duration(first["result"]),
                         _strip_duration(second["result"]))

    def test_different_seed_is_recorded_in_the_fingerprint(self):
        _, first = self.run_to_end(seed=1)
        _, second = self.run_to_end(seed=2)
        self.assertNotEqual(first["config_fingerprint"],
                            second["config_fingerprint"])

    def test_synthesis_requires_a_stopped_run(self):
        created = self.create_run()
        with self.assertRaises(ConflictError):
            self.svc.synthesize_orchestration(
                self.actor_id, created["run"]["id"])

    def test_result_contains_traceable_fields(self):
        run_id, _ = self.run_to_end()
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        for key in ("findings", "supported_findings", "contradicted_findings",
                    "unresolved_disagreements", "insufficient_evidence",
                    "needs_human", "challenges", "evidence", "agents",
                    "contributions", "limitations", "uncertainty",
                    "provider_note", "decisions_requiring_human_input",
                    "unresolved_questions", "result_digest"):
            self.assertIn(key, result)
        for finding in result["findings"]:
            self.assertTrue(finding["traceable"])
   


class CapabilitySelectionTests(Phase15Case):
    def test_custom_agent_with_its_own_adapter_is_preferred(self):
        transport_calls = {"n": 0}

        def transport(prompt, timeout):
            transport_calls["n"] += 1
            return {
                "role": "researcher",
                "summary": "fake provider output for tests",
                "findings": [{
                    "claim_id": None,
                    "statement": "test provider finding",
                    "confidence": 0.5,
                    "evidence_support": [],
                    "evidence_contradict": [],
                    "assumptions": [],
                    "limitations": ["fake transport used for tests"],
                }],
                "evidence_refs": [],
                "questions": [],
                "challenges": [],
                "uncertainty": {"level": "medium", "notes": "fake"},
            }

        adapter = LLMAdapterInterface(
            transport=transport, provider="fake-provider",
            model_id="fake-model", adapter_id="test_fake_provider")
        register_agent_adapter(adapter, replace=True)
        self.addCleanup(unregister_agent_adapter, "test_fake_provider")
        self.svc.register_agent(
            self.actor_id, "fake-provider-researcher", "researcher",
            adapter_id="test_fake_provider",
        )
        run_id, run = self.run_to_end(claims=SUPPORT_ONLY_CLAIMS)
        self.assertEqual(run["status"], "completed")
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        researcher = [c for c in result["contributions"]
                      if c["role"] == "researcher"][0]
        self.assertEqual(researcher["agent_name"],
                         "fake-provider-researcher")
        self.assertEqual(researcher["provider"], "fake-provider")
        self.assertFalse(researcher["deterministic"])
        self.assertGreaterEqual(transport_calls["n"], 1)
        statements = [f["statement"] for f in result["findings"]]
        self.assertIn("test provider finding", statements)

    def test_builtin_agents_are_used_without_custom_agents(self):
        run_id, _ = self.run_to_end(claims=SUPPORT_ONLY_CLAIMS)
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        names = {c["role"]: c["agent_name"]
                 for c in result["contributions"]}
        self.assertEqual(names["researcher"], "inqoris-researcher")
        self.assertTrue(all(c["deterministic"]
                            for c in result["contributions"]))


class CommunicationTests(Phase15Case):
    def test_orchestrator_assigns_tasks_and_records_result_messages(self):
        run_id = self.create_run()["run"]["id"]
        messages = self.svc.list_agent_messages(
            self.actor_id, run_id)["messages"]
        self.assertEqual(len(messages), 5)
        self.assertTrue(all(m["kind"] == "task_assigned"
                            and m["sender_type"] == "orchestrator"
                            for m in messages))
        self.svc.run_orchestration(self.actor_id, run_id)
        kinds = {m["kind"] for m in self.svc.list_agent_messages(
            self.actor_id, run_id)["messages"]}
        self.assertIn("task_result", kinds)
        self.assertIn("finding", kinds)
        self.assertIn("status", kinds)
        self.assertIn("review_decision", kinds)

    def test_user_message_is_attributed_and_append_only(self):
        run_id = self.create_run()["run"]["id"]
        posted = self.svc.post_agent_message(
            self.actor_id, run_id, "question",
            payload={"question": "which evidence is strongest?"})["message"]
        self.assertEqual(posted["sender_type"], "user")
        self.assertEqual(posted["sender_id"], self.actor_id)
        with self.assertRaises(Exception):
            with self.svc.db.transaction() as conn:
                conn.execute(
                    "UPDATE agent_messages SET payload_json = '{}' WHERE id = ?",
                    (posted["id"],))

    def test_agent_cannot_post_unless_assigned_to_the_run(self):
        run_id = self.create_run()["run"]["id"]
        outsider = self.svc.register_agent(
            self.actor_id, "unassigned-agent", "analyst")["agent"]
        with self.assertRaises(ForbiddenError):
            self.svc.post_agent_message(
                self.actor_id, run_id, "status",
                sender_type="agent", sender_id=outsider["id"])

    def test_agent_cannot_record_review_decisions(self):
        created = self.create_run()
        run_id = created["run"]["id"]
        agent_id = created["tasks"][0]["agent_id"]
        with self.assertRaises(ForbiddenError):
            self.svc.post_agent_message(
                self.actor_id, run_id, "review_decision",
                sender_type="agent", sender_id=agent_id)

    def test_message_citing_unknown_evidence_is_rejected(self):
        run_id = self.create_run()["run"]["id"]
        with self.assertRaises(ValidationError):
            self.svc.post_agent_message(
                self.actor_id, run_id, "evidence_ref",
                evidence_refs=[{"type": "evidence", "id": "not-in-run"}])
        known = self.svc.post_agent_message(
            self.actor_id, run_id, "evidence_ref",
            evidence_refs=[{"type": "evidence", "id": "ev-1"}])
        self.assertEqual(known["message"]["evidence_refs"][0]["id"], "ev-1")

    def test_agent_output_cannot_add_evidence_to_the_run(self):
        register_agent_adapter(_SkepticalCritic(), replace=True)
        self.addCleanup(unregister_agent_adapter, "test_skeptical_critic")
        self.svc.register_agent(
            self.actor_id, "skeptical-critic", "critic",
            adapter_id="test_skeptical_critic",
        )
        created = self.create_run(claims=SUPPORT_ONLY_CLAIMS)
        run_id = created["run"]["id"]
        before = self.count_evidence(run_id)
        self.svc.run_orchestration(self.actor_id, run_id)
        after = self.count_evidence(run_id)
        self.assertEqual(before, after)
        events = self.svc.orchestration_events(
            self.actor_id, run_id)["events"]
        names = {e["event"] for e in events}
        self.assertIn("agent.unverified_evidence_ref", names)

    def test_evidence_refs_from_another_project_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.create_run(
                evidence=[{"type": "experiment", "id": "missing-experiment"}])
        with self.assertRaises(ValidationError):
            self.create_run(evidence=[{"type": "artifact", "id": "missing"}])


class DisagreementResolutionTests(Phase15Case):
    def test_conflicting_evidence_needs_human_input(self):
        run_id, run = self.run_to_end()
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        needs_human_claims = {item["claim_id"]
                              for item in result["needs_human"]}
        self.assertIn("claim-3-both", needs_human_claims)
        accepted = [c for c in result["challenges"]
                    if c["status"] == "accepted"]
        self.assertTrue(any(c["kind"] == "conflicting_evidence"
                            for c in accepted))
        decisions = result["decisions_requiring_human_input"]
        self.assertTrue(any(d.get("kind") == "finding"
                            for d in decisions))
        tasks = self.svc.list_orchestration_tasks(
            self.actor_id, run_id)["tasks"]
        followups = [t for t in tasks if t["depth"] > 1]
        self.assertTrue(followups)
        self.assertTrue(any(t["trigger_challenge_id"] for t in followups))

    def test_supported_contradicted_and_insufficient_buckets(self):
        run_id, _ = self.run_to_end()
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        supported = {item["claim_id"]
                     for item in result["supported_findings"]}
        contradicted = {item["claim_id"]
                        for item in result["contradicted_findings"]}
        insufficient = {item["claim_id"]
                        for item in result["insufficient_evidence"]}
        self.assertIn("claim-1-support", supported)
        self.assertIn("claim-2-against", contradicted)
        self.assertIn("claim-4-none", insufficient)

    def test_unverifiable_challenge_is_rejected(self):
        register_agent_adapter(_SkepticalCritic(), replace=True)
        self.addCleanup(unregister_agent_adapter, "test_skeptical_critic")
        self.svc.register_agent(
            self.actor_id, "skeptical-critic", "critic",
            adapter_id="test_skeptical_critic",
        )
        run_id, run = self.run_to_end(claims=SUPPORT_ONLY_CLAIMS)
        self.assertEqual(run["status"], "completed")
        challenges = self.svc.list_run_challenges(
            self.actor_id, run_id)["challenges"]
        self.assertEqual(len(challenges), 1)
        challenge = challenges[0]
        self.assertEqual(challenge["status"], "rejected")
        self.assertIn("Rejected by structural evidence check",
                      challenge["resolution"])
        self.assertFalse(challenge["verification"]["verified"])

    def test_user_resolves_an_open_disagreement(self):
        run_id, _ = self.run_to_end()
        challenges = self.svc.list_run_challenges(
            self.actor_id, run_id)["challenges"]
        closed = challenges[0]
        with self.assertRaises(ConflictError):
            self.svc.resolve_challenge(
                self.actor_id, closed["id"], "accepted",
                "trying to resolve twice")
        findings = self.svc.list_run_findings(
            self.actor_id, run_id)["findings"]
        finding = findings[0]
        import uuid
        challenge_id = "open-" + uuid.uuid4().hex
        with self.svc.db.transaction() as conn:
            conn.execute(
                "INSERT INTO agent_challenges (id, run_id, finding_id, "
                "raised_by_task, raised_by_agent, kind, argument, target_kind, "
                "target_ref, evidence_refs_json, verification_json, status, "
                "resolution, resolved_by, resolved_at, created_at) VALUES "
                "(?, ?, ?, ?, NULL, 'unsupported_claim', "
                "'human review seeded open challenge', 'finding', NULL, '[]', "
                "'{}', 'open', NULL, NULL, NULL, ?)",
                (challenge_id, run_id, finding["id"], finding["task_id"],
                 self.svc.now_iso()),
            )
        resolved = self.svc.resolve_challenge(
            self.actor_id, challenge_id, "accepted",
            "human review accepts the challenge")["challenge"]
        self.assertEqual(resolved["status"], "accepted")
        updated = [f for f in self.svc.list_run_findings(
            self.actor_id, run_id)["findings"] if f["id"] == finding["id"]][0]
        self.assertEqual(updated["status"], "insufficient_evidence")
        messages = self.svc.list_agent_messages(
            self.actor_id, run_id, kind="review_decision")["messages"]
        self.assertTrue(any(m["sender_type"] == "user"
                            and m["payload"].get("challenge_id")
                            == challenge_id for m in messages))
        with self.assertRaises(Exception) as ctx:
            self.svc.resolve_challenge(
                self.other_id, challenge_id, "rejected",
                "outsider cannot resolve")
        self.assertIn(getattr(ctx.exception, "status", None), (403, 404))

    def test_finding_statement_is_immutable(self):
        run_id, _ = self.run_to_end()
        finding = self.svc.list_run_findings(
            self.actor_id, run_id)["findings"][0]
        with self.assertRaises(Exception):
            with self.svc.db.transaction() as conn:
                conn.execute(
                    "UPDATE agent_findings SET statement = 'changed' "
                    "WHERE id = ?", (finding["id"],))


class SynthesisUncertaintyTests(Phase15Case):
    def test_uncertainty_and_limitations_are_reported(self):
        run_id, _ = self.run_to_end()
        result = self.svc.get_orchestration_result(
            self.actor_id, run_id)["result"]
        self.assertIn(result["uncertainty"]["level"],
                      ("low", "medium", "high"))
        self.assertIn("voting", result["uncertainty"]["policy"])
        self.assertIn(
            "Agreement between agents is not independent scientific "
            "verification.", result["limitations"])
        self.assertIn(
            "Deterministic adapters produce rule-based output, not model "
            "research.", result["limitations"])
        self.assertTrue(result["unresolved_questions"])

    def test_explicit_synthesis_matches_the_run_digest(self):
        run_id, run = self.run_to_end()
        synthesized = self.svc.synthesize_orchestration(
            self.actor_id, run_id)
        self.assertEqual(synthesized["result_digest"], run["result_digest"])
        self.assertIn("markdown", synthesized)

    def test_report_is_unavailable_before_a_result_exists(self):
        created = self.create_run()
        with self.assertRaises(NotFoundError):
            self.svc.orchestration_report(
                self.actor_id, created["run"]["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_orchestration_result(
                self.actor_id, created["run"]["id"])


class ResilienceTests(Phase15Case):
    def test_failed_task_is_retried_then_completes(self):
        adapter = _FlakyResearcher()
        register_agent_adapter(adapter, replace=True)
        self.addCleanup(unregister_agent_adapter, "test_flaky_researcher")
        self.svc.register_agent(
            self.actor_id, "flaky-researcher", "researcher",
            adapter_id="test_flaky_researcher",
        )
        run_id, run = self.run_to_end(claims=SUPPORT_ONLY_CLAIMS)
        self.assertEqual(run["status"], "completed")
        tasks = self.svc.list_orchestration_tasks(
            self.actor_id, run_id)["tasks"]
        researcher = [t for t in tasks
                      if t["role"] == "researcher"][0]
        self.assertEqual(researcher["status"], "completed")
        self.assertEqual(researcher["attempt"], 2)
        events = self.svc.orchestration_events(
            self.actor_id, run_id)["events"]
        self.assertIn("task.retry", {e["event"] for e in events})
        failures = self.svc.list_agent_messages(
            self.actor_id, run_id, kind="failure")["messages"]
        self.assertTrue(any(m["payload"].get("will_retry") is True
                            for m in failures))

    def test_task_timeout_fails_the_run_and_blocks_dependants(self):
        register_agent_adapter(_SlowResearcher(), replace=True)
        self.addCleanup(unregister_agent_adapter, "test_slow_researcher")
        self.svc.register_agent(
            self.actor_id, "slow-researcher", "researcher",
            adapter_id="test_slow_researcher",
        )
        run_id, run = self.run_to_end(
            claims=SUPPORT_ONLY_CLAIMS,
            limits={"task_timeout_seconds": 1, "max_attempts": 1},
        )
        self.assertEqual(run["status"], "failed")
        tasks = self.svc.list_orchestration_tasks(
            self.actor_id, run_id)["tasks"]
        by_role = {t["role"]: t for t in tasks}
        self.assertEqual(by_role["researcher"]["status"], "timeout")
        self.assertEqual(by_role["critic"]["status"], "blocked")
        self.assertEqual(by_role["synthesizer"]["status"], "blocked")
        self.assertIn("task_failures",
                      (run["error"] or {}).get("code", ""))

    def test_task_limit_blocks_follow_up_tasks(self):
        run_id, run = self.run_to_end(limits={"max_tasks": 5})
        self.assertEqual(run["status"], "completed")
        tasks = self.svc.list_orchestration_tasks(
            self.actor_id, run_id)["tasks"]
        self.assertEqual(len(tasks), 5)
        events = self.svc.orchestration_events(
            self.actor_id, run_id)["events"]
        rejected = [e for e in events if e["event"] == "delegation.rejected"]
        self.assertTrue(rejected)
        reasons = {e["details"].get("reason") for e in rejected}
        self.assertIn("maximum task count reached", reasons)

    def test_step_pauses_and_resume_recovers(self):
        run_id = self.create_run()["run"]["id"]
        stepped = self.svc.step_orchestration(
            self.actor_id, run_id)["run"]
        self.assertEqual(stepped["status"], "paused")
        remaining = [t for t in self.svc.list_orchestration_tasks(
            self.actor_id, run_id)["tasks"]
            if t["status"] == "pending"]
        self.assertTrue(remaining)
        resumed = self.svc.resume_orchestration(
            self.actor_id, run_id, "test resume")["run"]
        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(resumed["resume_count"], 1)
        events = self.svc.orchestration_events(
            self.actor_id, run_id)["events"]
        self.assertIn("run.resumed", {e["event"] for e in events})
        with self.assertRaises(ConflictError):
            self.svc.step_orchestration(self.actor_id, run_id)

    def test_cancel_stops_the_run_and_blocks_resume(self):
        run_id = self.create_run()["run"]["id"]
        self.svc.run_orchestration(self.actor_id, run_id, max_steps=1)
        cancelled = self.svc.cancel_orchestration(
            self.actor_id, run_id, "test cancel")["run"]
        self.assertEqual(cancelled["status"], "cancelled")
        tasks = self.svc.list_orchestration_tasks(
            self.actor_id, run_id)["tasks"]
        self.assertFalse(any(t["status"] in ("pending", "running")
                             for t in tasks))
        with self.assertRaises(ConflictError):
            self.svc.resume_orchestration(self.actor_id, run_id)
        with self.assertRaises(ConflictError):
            self.svc.run_orchestration(self.actor_id, run_id)

    def test_cancel_needs_a_real_reason(self):
        run_id = self.create_run()["run"]["id"]
        with self.assertRaises(ValidationError):
            self.svc.cancel_orchestration(self.actor_id, run_id, "x")

    def test_cross_tenant_cannot_read_or_control_the_run(self):
        run_id = self.create_run()["run"]["id"]
        for call in (
            lambda: self.svc.get_orchestration(self.other_id, run_id),
            lambda: self.svc.list_orchestration_tasks(self.other_id, run_id),
            lambda: self.svc.list_agent_messages(self.other_id, run_id),
            lambda: self.svc.run_orchestration(self.other_id, run_id),
            lambda: self.svc.cancel_orchestration(self.other_id, run_id),
            lambda: self.svc.get_orchestration_result(self.other_id, run_id),
        ):
            with self.assertRaises((NotFoundError, ForbiddenError)):
                call()
        listing = self.svc.list_orchestrations(self.other_id)
        self.assertEqual(listing["count"], 0)


if __name__ == "__main__":
    unittest.main()
