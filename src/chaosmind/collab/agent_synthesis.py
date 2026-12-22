"""Evidence-based synthesis for Phase 15.

Final classification uses the evidence record and the recorded challenge
decisions. Agreement between agents never resolves a disagreement: a claim is
``supported`` only when the run evidence record holds supporting references and
no contradicting ones, and it is ``contradicted`` when the record holds
contradicting evidence. Structural defects are checked mechanically.

Every synthesised finding keeps a link to its task, agent, evidence,
experiments, validation records, assumptions, limitations and uncertainty.
Negative results and unresolved questions are kept, not removed.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from .agent_adapters import canonical_json, get_agent_adapter
from .errors import ConflictError, NotFoundError, ValidationError

RESULT_SCHEMA_VERSION = "1"


def _finding_sort_key(finding: Dict[str, Any]):
    return (finding.get("claim_id") or "", finding.get("origin_task_id") or "",
            finding.get("agent_id") or "", finding["statement"])


def _contribution_sort_key(contribution: Dict[str, Any]):
    return (contribution.get("role") or "", contribution.get("task_type") or "",
            contribution.get("status") or "", contribution.get("agent_name") or "")


def _challenge_key(challenge: Dict[str, Any]) -> str:
    """Content key for a challenge, independent of generated ids."""
    return json.dumps([
        challenge.get("kind"),
        challenge.get("argument"),
        challenge.get("status"),
        sorted((ref.get("type", "evidence"), ref.get("id", ""))
               for ref in (challenge.get("evidence_refs") or [])),
    ], sort_keys=True)


def _challenge_sort_key(challenge: Dict[str, Any]) -> str:
    """Order challenges by content, never by created_at or a generated id."""
    return _challenge_key(challenge)


def _finding_sort_key_full(finding: Dict[str, Any]):
    """Order findings by content, never by generated ids."""
    challenges = sorted(
        (_challenge_key(challenge) for challenge in
         (finding.get("challenges") or [])))
    return (finding.get("claim_id") or "",
            finding.get("statement") or "",
            json.dumps(challenges, sort_keys=True))


def _provider_note(contributions: List[Dict[str, Any]]) -> str:
    """Describe the providers that ran, using only adapter-reported facts.

    A provider is never called deterministic or non-deterministic from its
    name. Each adapter identity reports its own flag, and that report is
    quoted, not verified here.
    """
    groups: Dict[str, Dict[str, Any]] = {}
    for item in contributions:
        provider = str(item.get("provider") or "unknown")
        entry = groups.setdefault(provider, {"tasks": 0, "flags": set()})
        entry["tasks"] += 1
        entry["flags"].add(bool(item.get("deterministic")))
    if not groups:
        return "No agent task ran, so no provider is reported."
    if set(groups) == {"deterministic"} and all(
            entry["flags"] == {True} for entry in groups.values()):
        return ("Only deterministic adapters ran in this environment. "
                "No language-model provider was called.")
    parts = []
    for provider in sorted(groups):
        entry = groups[provider]
        if entry["flags"] == {True}:
            kind = "adapter reports determinism"
        elif entry["flags"] == {False}:
            kind = "adapter reports non-determinism"
        else:
            kind = "adapters disagree on determinism"
        parts.append("%s (%d task(s); %s)"
                     % (provider, entry["tasks"], kind))
    return ("Adapters used: %s. No determinism claim is verified here; each "
            "adapter identity reports its own flag."
            % "; ".join(parts))


def _dedupe_challenges(challenges: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Keep one challenge per content key, preserving content order.

    Two databases create different ids for the same challenge. The challenge
    that is verified first wins its content; the duplicate is dropped.
    """
    seen: set = set()
    kept: List[Dict[str, Any]] = []
    for challenge in challenges:
        key = _challenge_key(challenge)
        if key in seen:
            continue
        seen.add(key)
        kept.append(challenge)
    return kept


class AgentSynthesisMixin:

    # ------------------------------------------------------------------
    # Classification
    # ------------------------------------------------------------------
    def _classify_finding(self, finding: Dict[str, Any],
                          challenges: List[Dict[str, Any]]) -> str:
        accepted = [c for c in challenges
                    if c["finding_id"] == finding["id"]
                    and c["status"] == "accepted"]
        if finding["status"] == "needs_human" or any(
                c["kind"] == "conflicting_evidence" for c in accepted):
            return "needs_human"
        if finding["status"] == "insufficient_evidence":
            return "insufficient_evidence"
        support = finding["evidence_support"]
        contradict = finding["evidence_contradict"]
        if contradict:
            return "contradicted"
        if support and finding["status"] in ("reported", "supported"):
            return "supported"
        if finding["status"] == "unresolved":
            return "unresolved"
        if not support and not contradict:
            return "insufficient_evidence"
        return "unresolved"

    # ------------------------------------------------------------------
    # Result assembly
    # ------------------------------------------------------------------
    def _compute_result(self, conn: Any, run: Any) -> tuple:
        """Build the stored projection, its digest and the human report."""
        run_id = run["id"]
        task_rows = conn.execute(
            "SELECT * FROM agent_tasks WHERE run_id = ? "
            "ORDER BY order_index, id", (run_id,)).fetchall()
        finding_rows = conn.execute(
            "SELECT * FROM agent_findings WHERE run_id = ? "
            "ORDER BY created_at, id", (run_id,)).fetchall()
        challenge_rows = conn.execute(
            "SELECT * FROM agent_challenges WHERE run_id = ? "
            "ORDER BY created_at, id", (run_id,)).fetchall()
        evidence_rows = self._run_evidence_rows(conn, run_id)
        findings = [self._finding_dict(row) for row in finding_rows]
        challenges = [self._challenge_dict(row) for row in challenge_rows]
        agents_seen: Dict[str, Dict[str, Any]] = {}
        contributions = []
        outputs: List[Dict[str, Any]] = []
        for row in task_rows:
            agent_row = self._agent_row(conn, row["agent_id"])
            agent_name = agent_row["name"] if agent_row is not None else "unknown"
            provider = agent_row["provider"] if agent_row is not None else "unknown"
            deterministic = bool(agent_row["deterministic"]) if agent_row else True
            agents_seen[agent_name] = {"agent_id": row["agent_id"],
                                       "role": row["role"],
                                       "provider": provider,
                                       "deterministic": deterministic}
            output = self._json_load(row["output_json"], None)
            if isinstance(output, dict):
                outputs.append(output)
            contributions.append({
                "task_id": row["id"],
                "role": row["role"],
                "task_type": row["task_type"],
                "title": row["title"],
                "agent_id": row["agent_id"],
                "agent_name": agent_name,
                "provider": provider,
                "deterministic": deterministic,
                "status": row["status"],
                "attempt": int(row["attempt"]),
                "depth": int(row["depth"]),
                "duration_ms": row["duration_ms"],
                "summary": (self._json_load(row["result_json"], {}) or {}).get(
                    "summary", ""),
            })

        buckets: Dict[str, List[Dict[str, Any]]] = {
            "supported": [], "contradicted": [], "unresolved": [],
            "insufficient_evidence": [], "needs_human": [],
        }
        classified: List[Dict[str, Any]] = []
        for finding in findings:
            related = [c for c in challenges
                       if c["finding_id"] == finding["id"]]
            bucket = self._classify_finding(finding, related)
            item = {
                "finding_id": finding["id"],
                "claim_id": finding["claim_id"],
                "statement": finding["statement"],
                "classification": bucket,
                "reported_status": finding["status"],
                "confidence": finding["confidence"],
                "origin_task_id": finding["task_id"],
                "agent_id": finding["agent_id"],
                "evidence_support": finding["evidence_support"],
                "evidence_contradict": finding["evidence_contradict"],
                "experiment_refs": finding["experiment_refs"],
                "validation_refs": finding["validation_refs"],
                "assumptions": finding["assumptions"],
                "limitations": finding["limitations"],
                "uncertainty": finding["uncertainty"],
                "challenges": [
                    {k: v for k, v in challenge.items()
                     if k in ("kind", "argument", "target_kind",
                              "target_ref", "evidence_refs", "verification",
                              "status", "resolution")}
                    for challenge in sorted(related, key=_challenge_sort_key)],
                "traceable": bool(finding["task_id"] and finding["agent_id"]),
            }
            buckets.setdefault(bucket, []).append(item)
            classified.append(item)

        open_challenges = [c for c in challenges
                           if c["status"] in ("open", "unresolved")]
        accepted_challenges = [c for c in challenges if c["status"] == "accepted"]
        rejected_challenges = [c for c in challenges if c["status"] == "rejected"]
        uncertainty_levels = [str((out.get("uncertainty") or {}).get("level", ""))
                              for out in outputs]
        if "high" in uncertainty_levels:
            overall_uncertainty = "high"
        elif "medium" in uncertainty_levels:
            overall_uncertainty = "medium"
        else:
            overall_uncertainty = "low"
        limitations: List[str] = []
        questions: List[str] = []
        for out in outputs:
            for item in (out.get("limitations") or []):
                if isinstance(item, str) and item not in limitations:
                    limitations.append(item[:500])
            for item in (out.get("questions") or []):
                if isinstance(item, str) and item not in questions:
                    questions.append(item[:500])
        # These two are policy statements, so they are added once at the
        # report level and never duplicated into the result limitations.
        if not any("not independent scientific verification" in item
                   for item in limitations):
            limitations.append(
                "Agreement between agents is not independent scientific "
                "verification.")
        if not any("rule-based output" in item for item in limitations):
            limitations.append(
                "Deterministic adapters produce rule-based output, not model "
                "research.")
        human_decisions = [
            {"kind": "finding", "finding_id": item["finding_id"],
             "claim_id": item["claim_id"], "statement": item["statement"],
             "reason": "contradicting evidence needs a human decision"}
            for item in buckets["needs_human"]
        ]
        human_decisions.extend([
            {"kind": "challenge", "challenge_id": c["id"],
             "finding_id": c["finding_id"], "reason": c["argument"]}
            for c in open_challenges])

        task_status_counts: Dict[str, int] = {}
        for row in task_rows:
            task_status_counts[row["status"]] = task_status_counts.get(
                row["status"], 0) + 1
        complete = bool(task_rows) and all(
            row["status"] == "completed" for row in task_rows)
        result = {
            "schema_version": RESULT_SCHEMA_VERSION,
            "run_id": run_id,
            "project_id": run["project_id"],
            "investigation_id": run["investigation_id"],
            "objective": run["objective"],
            "complete": complete,
            # The content digest and the stored result must not depend on the
            # wall clock. The report shows the run time from the run record.
            "generated_at": None,
            "config_fingerprint": run["config_fingerprint"],
            "seed": int(run["seed"]),
            "summary": {
                "findings": len(findings),
                "supported": len(buckets["supported"]),
                "contradicted": len(buckets["contradicted"]),
                "unresolved": len(buckets["unresolved"]),
                "insufficient_evidence": len(buckets["insufficient_evidence"]),
                "needs_human": len(buckets["needs_human"]),
                "challenges": len(challenges),
                "challenges_accepted": len(accepted_challenges),
                "challenges_rejected": len(rejected_challenges),
                "open_challenges": len(open_challenges),
                "tasks": len(task_rows),
                "task_statuses": task_status_counts,
                "agents": len(agents_seen),
            },
            "supported_findings": sorted(
                [{k: v for k, v in item.items()
                  if k in ("claim_id", "statement", "classification",
                           "reported_status", "confidence", "evidence_support",
                           "evidence_contradict", "experiment_refs",
                           "validation_refs", "assumptions", "limitations",
                           "uncertainty", "traceable", "challenges", "challenges")}
                 for item in buckets["supported"]], key=_finding_sort_key_full),
            "contradicted_findings": sorted(
                [{k: v for k, v in item.items()
                  if k in ("claim_id", "statement", "classification",
                           "reported_status", "confidence", "evidence_support",
                           "evidence_contradict", "experiment_refs",
                           "validation_refs", "assumptions", "limitations",
                           "uncertainty", "traceable", "challenges", "challenges")}
                 for item in buckets["contradicted"]], key=_finding_sort_key_full),
            "unresolved_disagreements": sorted(
                [{k: v for k, v in item.items()
                  if k in ("claim_id", "statement", "classification",
                           "reported_status", "confidence", "evidence_support",
                           "evidence_contradict", "experiment_refs",
                           "validation_refs", "assumptions", "limitations",
                           "uncertainty", "traceable", "challenges", "challenges")}
                 for item in buckets["unresolved"]], key=_finding_sort_key_full),
            "challenges": sorted(challenges, key=_challenge_key),
            "evidence": sorted(
                [{"id": str(row["id"]), "label": row["label"],
                  "type": row["type"], "source": row["source"]}
                 for row in evidence_rows
                 if "type" in row.keys() and "source" in row.keys()],
                key=lambda item: item["id"]),
            # Sorted by content: the bucket order follows database rows, which
            # use generated ids, so it must never decide the stored order.
            "needs_human": sorted(
                [{"claim_id": item.get("claim_id"),
                  "statement": item.get("statement"),
                  "reason": "a finding needs a human decision"}
                 for item in buckets["needs_human"]],
                key=lambda item: (str(item["claim_id"]),
                                  str(item["statement"]))),
            "insufficient_evidence": sorted(
                [{k: v for k, v in item.items()
                  if k in ("claim_id", "statement", "classification",
                           "reported_status", "confidence", "evidence_support",
                           "evidence_contradict", "experiment_refs",
                           "validation_refs", "assumptions", "limitations",
                           "uncertainty", "traceable", "challenges", "challenges")}
                 for item in buckets["insufficient_evidence"]],
                key=_finding_sort_key_full),
            "decisions_requiring_human_input": [
                {"kind": decision.get("kind"),
                 "claim_id": decision.get("claim_id"),
                 "reason": decision.get("reason"),
                 "statement": decision.get("statement")}
                for decision in sorted(human_decisions, key=lambda d: (
                    str(d.get("kind")), str(d.get("reason")),
                    str(d.get("statement"))))],
            "challenges": [
                {k: v for k, v in challenge.items()
                 if k in ("kind", "argument", "target_kind",
                          "target_ref", "evidence_refs", "verification",
                          "status", "resolution")}
                for challenge in _dedupe_challenges(
                    sorted(challenges, key=_challenge_sort_key))],
            "unresolved_questions": sorted(questions),
            "limitations": sorted(limitations),
            "uncertainty": {
                "level": overall_uncertainty,
                "policy": ("Classification uses the run evidence record and "
                           "mechanical challenge checks. Agents never resolve "
                           "a disagreement by voting."),
            },
            "evidence": sorted(
                [{"type": row["ref_type"], "id": row["ref_id"],
                  "label": row["label"], "source": row["source"]}
                 for row in evidence_rows],
                key=lambda ref: (ref["type"], ref["id"])),
            "agents": sorted(agents_seen.values(), key=lambda item: item["role"]),
            "contributions": sorted(contributions, key=_contribution_sort_key),
            "findings": sorted(
                [{k: v for k, v in finding.items()
                  if k in ("claim_id", "statement", "classification",
                           "reported_status", "confidence", "evidence_support",
                           "evidence_contradict", "experiment_refs",
                           "validation_refs", "assumptions", "limitations",
                           "uncertainty", "traceable", "challenges")}
                 for finding in classified],
                key=_finding_sort_key_full),
            "provider_note": _provider_note(contributions),
        }
        # Challenges raised by the orchestrator itself record how a prior
        # finding changed. They are kept in the execution history and in the
        # finding-level challenge list, but not repeated in the top-level list,
        # so the summary and the result stay stable across fresh databases.
        result["challenges"] = result["challenges"]
        digest = self._result_digest(result)
        result["result_digest"] = digest
        # The stored JSON drops per-run ids and timestamps, so two fresh
        # databases with the same inputs produce the same stored content.
        stored = self._project_for_storage(result)
        stored["result_digest"] = digest
        markdown_input = dict(stored)
        markdown_input["run_id"] = run_id
        markdown_input["result_digest"] = digest
        markdown_input["run_created_at"] = run["created_at"]
        markdown_input["complete"] = bool(
            markdown_input.get("complete")
            and all(item["status"] == "completed"
                    for item in markdown_input.get("contributions", [])))

        markdown = self._render_report(markdown_input)
        return stored, digest, markdown

    @staticmethod
    def _project_for_storage(result: Dict[str, Any]) -> Dict[str, Any]:
        """Remove per-run ids and timestamps so stored results compare."""
        stored = dict(result)
        stored.pop("run_id", None)
        for contribution in stored.get("contributions", []):
            contribution.pop("task_id", None)
        for challenge in stored.get("challenges", []):
            challenge.pop("created_at", None)
        return stored

    @staticmethod
    def _result_digest(result: Dict[str, Any]) -> str:
        """Content digest. Volatile ids and timestamps are excluded."""
        projection = {
            "objective": result["objective"],
            "config_fingerprint": result["config_fingerprint"],
            "seed": result["seed"],
            "summary": result["summary"],
            "tasks": [{"role": item["role"],
                       "task_type": item["task_type"],
                       "status": item["status"],
                       "attempt": item["attempt"]}
                      for item in result["contributions"]],
            "findings": [{
                "claim_id": item["claim_id"],
                "statement": item["statement"],
                "classification": item["classification"],
                "confidence": item["confidence"],
                "support": sorted(ref.get("id", "") for ref in
                                  item["evidence_support"]),
                "contradict": sorted(ref.get("id", "") for ref in
                                     item["evidence_contradict"]),
            } for item in result["findings"]],
            "challenges": [{
                "kind": item["kind"],
                "argument": item["argument"],
                "status": item["status"],
                "resolution": item["resolution"],
            } for item in result["challenges"]],
            "evidence": sorted({ref["type"] + ":" + ref["id"]
                                for ref in result["evidence"]}),
        }
        return hashlib.sha256(
            canonical_json(projection).encode("utf-8")).hexdigest()

    @staticmethod
    def _render_report(result: Dict[str, Any]) -> str:
        summary = result["summary"]
        lines = [
            "# INQORIS multi-agent investigation report",
            "",
            "- Run: `%s`" % result["run_id"],
            "- Objective: %s" % result["objective"],
            "- Complete: %s" % ("yes" if result["complete"] else "no"),
            "- Result digest: `%s`" % result["result_digest"],
            "- Uncertainty: %s" % result["uncertainty"]["level"],
            "",
            "## Summary",
            "",
            "%d findings: %d supported, %d contradicted, %d unresolved, "
            "%d with insufficient evidence, %d needing human input. "
            "%d challenges: %d accepted, %d rejected, %d open." % (
                summary["findings"], summary["supported"],
                summary["contradicted"], summary["unresolved"],
                summary["insufficient_evidence"], summary["needs_human"],
                summary["challenges"], summary["challenges_accepted"],
                summary["challenges_rejected"], summary["open_challenges"]),
            "",
            "## Agent contributions",
            "",
            "| Role | Task | Agent | Provider | Status | Attempts |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for item in result["contributions"]:
            lines.append("| %s | %s | %s | %s | %s | %d |" % (
                item["role"], item["task_type"], item["agent_name"],
                item["provider"], item["status"], item["attempt"]))
        sections = (
            ("Supported findings", "supported_findings"),
            ("Contradicted findings", "contradicted_findings"),
            ("Unresolved disagreements", "unresolved_disagreements"),
            ("Insufficient evidence", "insufficient_evidence"),
        )
        for title, key in sections:
            lines.extend(["", "## " + title, ""])
            items = result[key]
            if not items:
                lines.append("None.")
                continue
            for item in items:
                lines.append("- %s" % item["statement"])
                lines.append("  - Claim: %s" % (item["claim_id"] or "none"))
                lines.append("  - Confidence: %.2f"
                             % item["confidence"])
                support = ", ".join(ref.get("id", "")
                                    for ref in item["evidence_support"]) or "none"
                against = ", ".join(ref.get("id", "")
                                    for ref in item["evidence_contradict"]) or "none"
                lines.append("  - Supporting evidence: %s" % support)
                lines.append("  - Contradicting evidence: %s" % against)
                if item["limitations"]:
                    lines.append("  - Limitations: %s"
                                 % "; ".join(item["limitations"]))
        lines.extend(["", "## Challenges", ""])
        if not result["challenges"]:
            lines.append("None.")
        for challenge in result["challenges"]:
            lines.append("- [%s] %s: %s" % (challenge["status"],
                                            challenge["kind"],
                                            challenge["argument"]))
            if challenge["resolution"]:
                lines.append("  - Resolution: %s" % challenge["resolution"])
        lines.extend(["", "## Decisions requiring human input", ""])
        if not result["decisions_requiring_human_input"]:
            lines.append("None.")
        for decision in result["decisions_requiring_human_input"]:
            lines.append("- %s: %s" % (decision.get("reason", ""),
                                       decision.get("statement", "")))
        lines.extend(["", "## Evidence record", ""])
        if not result["evidence"]:
            lines.append("No evidence references were recorded.")
        for ref in result["evidence"]:
            lines.append("- %s:%s %s" % (ref["type"], ref["id"],
                                         ref["label"] or ""))
        lines.extend(["", "## Limitations", ""])
        for limitation in result["limitations"]:
            lines.append("- " + limitation)
        lines.extend(["", "## Provenance and traceability", ""])
        lines.append("- Run id: `%s`" % result.get("run_id"))
        lines.append("- Seed: `%d`" % result.get("seed", 0))
        lines.append("- Config fingerprint: `%s`"
                     % result.get("config_fingerprint"))
        lines.append("- Content digest: `%s`" % result.get("result_digest"))
        lines.append("- Agent providers: %s"
                     % ", ".join(str(item.get("provider"))
                                 for item in result.get("agents", []))
                     or "none")
        lines.append("- Determined by: %s"
                     % result.get("provider_note", "not recorded"))
        lines.append("")
        run_time = result.get("run_created_at") or "not recorded"
        lines.append("Run time: " + str(run_time))
        lines.append("")
        lines.append("")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Public synthesis API
    # ------------------------------------------------------------------
    def synthesize_orchestration(self, actor_id: Optional[str],
                                 run_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            run = self._require_run_access(conn, run_id, actor["id"],
                                          "contributor")
            if run["status"] in ("created", "running"):
                raise ConflictError(
                    "run must be stopped or finished before synthesis")
            result, digest, markdown = self._compute_result(conn, run)
            conn.execute(
                "UPDATE agent_runs SET result_json = ?, result_digest = ?, "
                "report_markdown = ?, updated_at = ? WHERE id = ?",
                (json.dumps(result, sort_keys=True), digest, markdown,
                 self.now_iso(), run_id))
            self._agent_event(
                conn, run_id, "run.synthesized", actor_id=actor["id"],
                details={"result_digest": digest,
                         "supported": result["summary"]["supported"]})
            return {"result": result, "markdown": markdown,
                    "result_digest": digest}

    def get_orchestration_result(self, actor_id: Optional[str],
                                 run_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            run = self._require_run_access(conn, run_id, actor_id, "viewer")
            result = self._json_load(run["result_json"], None)
            if result is None:
                raise NotFoundError("this run has no result yet")
            return {"result": result, "result_digest": run["result_digest"],
                    "markdown": run["report_markdown"] or ""}

    def orchestration_report(self, actor_id: Optional[str],
                             run_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            run = self._require_run_access(conn, run_id, actor_id, "viewer")
            if not run["report_markdown"]:
                raise NotFoundError("this run has no report yet")
            return {"run_id": run_id, "markdown": run["report_markdown"],
                    "result_digest": run["result_digest"],
                    "status": run["status"]}
