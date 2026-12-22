"""Provider-independent agent execution adapters for Phase 15.

Two adapters are available by default:

* ``deterministic_specialist`` — a deterministic, rule-based adapter for the
  five specialist roles. It is a test and development adapter. Its output is
  not language-model research and must never be presented as such.
* ``llm_interface`` — an interface for a future provider integration. It is
  registered but unavailable, because no provider transport is configured and
  no paid or network call is made. Nothing claims provider integration.

Adapters receive an immutable brief and return a structured outcome. They get
no database handle, no filesystem path and no network permission.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from chaosmind.reproducibility.seeding import derive_seed

from .errors import PlatformError, ValidationError

AGENT_ROLES: Tuple[str, ...] = (
    "researcher", "analyst", "experimenter", "critic", "synthesizer",
)

ALLOWED_PERMISSIONS: Tuple[str, ...] = (
    "read_evidence",
    "read_context",
    "create_findings",
    "raise_challenges",
    "run_experiments",
    "propose_tasks",
)

MAX_OUTPUT_BYTES = 64 * 1024
MAX_STATEMENT_CHARS = 2000


class AgentAdapterError(PlatformError):
    status = 500
    code = "agent_adapter_error"


class ProviderUnavailableError(PlatformError):
    status = 503
    code = "provider_unavailable"


class AgentContractError(PlatformError):
    status = 422
    code = "agent_contract_error"


def canonical_json(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "agent data must be finite, JSON-serialisable data") from exc


class AgentAdapter:
    adapter_id = "base"
    adapter_version = "1"
    provider = "deterministic"
    model_id: Optional[str] = None
    deterministic = True
    thread_safe = True
    roles: Tuple[str, ...] = ()

    def capabilities(self) -> Dict[str, Any]:
        raise NotImplementedError

    def available(self) -> bool:
        return True

    def execute(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    def identity(self) -> Dict[str, Any]:
        return {
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "provider": self.provider,
            "model_id": self.model_id,
            "deterministic": bool(self.deterministic),
            "available": bool(self.available()),
            "roles": list(self.roles),
        }


# ----------------------------------------------------------------------
# Deterministic specialist adapter
# ----------------------------------------------------------------------
def _as_list(value: Any) -> List[Any]:
    return list(value) if isinstance(value, list) else []


def _text(value: Any, limit: int = MAX_STATEMENT_CHARS) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _ref_list(value: Any) -> List[Dict[str, str]]:
    """Normalise evidence references to {type, id} with a label."""
    refs: List[Dict[str, str]] = []
    for item in _as_list(value):
        if isinstance(item, str) and item:
            refs.append({"type": "evidence", "id": item, "label": ""})
            continue
        if isinstance(item, dict):
            ref_id = item.get("id") or item.get("ref_id")
            if not isinstance(ref_id, str) or not ref_id:
                continue
            refs.append({
                "type": _text(item.get("type"), 32) or "evidence",
                "id": ref_id[:200],
                "label": _text(item.get("label") or item.get("summary"), 200),
            })
    return refs


class DeterministicSpecialistAdapter(AgentAdapter):
    """Rule-based specialist behaviour with a fixed, inspectable contract."""

    adapter_id = "deterministic_specialist"
    adapter_version = "1"
    provider = "deterministic"
    model_id = None
    deterministic = True
    thread_safe = True
    roles = AGENT_ROLES

    def capabilities(self) -> Dict[str, Any]:
        return {
            "deterministic": True,
            "provider": "deterministic",
            "roles": list(self.roles),
            "real_world_validation": False,
            "llm": False,
            "notes": ("Rule-based test adapter. Output is not model research "
                      "and is not independent scientific verification."),
        }

    # -- helpers -------------------------------------------------------
    @staticmethod
    def _claims(brief: Dict[str, Any]) -> List[Dict[str, Any]]:
        context = brief.get("context") if isinstance(brief.get("context"), dict) else {}
        claims = _as_list(context.get("claims"))
        cleaned: List[Dict[str, Any]] = []
        for index, claim in enumerate(claims):
            if not isinstance(claim, dict):
                continue
            statement = _text(claim.get("statement"))
            if not statement:
                continue
            evidence = []
            for item in _as_list(claim.get("evidence")):
                if not isinstance(item, dict):
                    continue
                direction = item.get("direction")
                if direction not in ("supports", "contradicts"):
                    direction = "supports"
                evidence.append({
                    "id": _text(item.get("id"), 200),
                    "summary": _text(item.get("summary"), 300),
                    "direction": direction,
                })
            cleaned.append({
                "id": _text(claim.get("id"), 64) or "claim-%d" % (index + 1),
                "statement": statement,
                "evidence": evidence,
            })
        context = brief.get("context") if isinstance(brief.get("context"), dict) else {}
        focus = context.get("focus_claim_ids")
        if isinstance(focus, list) and focus:
            wanted = {str(item) for item in focus}
            focused = [claim for claim in cleaned if claim["id"] in wanted]
            if focused:
                return focused
        return cleaned

    @staticmethod
    def _split(claim: Dict[str, Any]) -> Tuple[List[Dict], List[Dict]]:
        support = [e for e in claim["evidence"] if e["direction"] == "supports"]
        against = [e for e in claim["evidence"] if e["direction"] == "contradicts"]
        return support, against

    def _base(self, brief: Dict[str, Any], role: str) -> Dict[str, Any]:
        seed = brief.get("seed")
        if isinstance(seed, bool) or not isinstance(seed, int):
            seed = 0
        digest = hashlib.sha256(
            canonical_json({"role": role, "brief": brief}).encode("utf-8")
        ).hexdigest()
        return {
            "role": role,
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "deterministic": True,
            "seed": derive_seed(self.adapter_id, seed, brief.get("task_id", "")),
            "input_digest": digest,
            "findings": [],
            "evidence_refs": [],
            "hypotheses": [],
            "questions": [],
            "challenges": [],
            "experiments": [],
            "delegations": [],
            "assumptions": [],
            "limitations": [],
            "summary": "",
            "uncertainty": {"level": "medium", "notes": ""},
        }

    # -- roles ---------------------------------------------------------
    def _researcher(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        out = self._base(brief, "researcher")
        registry = {
            (ref["type"], ref["id"]) for ref in _ref_list(brief.get("evidence_refs"))
        }
        if not registry:
            registry = {("evidence", ref["id"])
                        for claim in self._claims(brief)
                        for ref in claim["evidence"] if ref["id"]}
        for claim in self._claims(brief):
            support, against = self._split(claim)
            support_refs = [
                {"type": "evidence", "id": e["id"],
                 "label": e["summary"] or e["id"]}
                for e in support if e["id"]
            ]
            against_refs = [
                {"type": "evidence", "id": e["id"],
                 "label": e["summary"] or e["id"]}
                for e in against if e["id"]
            ]
            if support and against:
                out["findings"].append({
                    "claim_id": claim["id"],
                    "statement": (
                        "Claim %s is consistent with the available supporting "
                        "evidence: %s" % (claim["id"], claim["statement"])),
                    "confidence": 0.62,
                    "evidence_support": support_refs,
                    "evidence_contradict": against_refs,
                    "assumptions": ["evidence items are independent observations"],
                    "limitations": ["contradicting evidence was also recorded"],
                })
                out["questions"].append(
                    "Which recorded evidence resolves the conflict for claim %s?"
                    % claim["id"])
            elif support:
                out["findings"].append({
                    "claim_id": claim["id"],
                    "statement": (
                        "Claim %s is supported by the recorded evidence: %s"
                        % (claim["id"], claim["statement"])),
                    "confidence": 0.74,
                    "evidence_support": support_refs,
                    "evidence_contradict": [],
                    "assumptions": ["evidence items are independent observations"],
                    "limitations": [],
                })
            elif against:
                out["findings"].append({
                    "claim_id": claim["id"],
                    "statement": (
                        "Claim %s is contradicted by the recorded evidence: %s"
                        % (claim["id"], claim["statement"])),
                    "confidence": 0.7,
                    "evidence_support": [],
                    "evidence_contradict": against_refs,
                    "assumptions": [],
                    "limitations": ["no supporting evidence was recorded"],
                })
            else:
                out["findings"].append({
                    "claim_id": claim["id"],
                    "statement": (
                        "No recorded evidence addresses claim %s: %s"
                        % (claim["id"], claim["statement"])),
                    "confidence": 0.2,
                    "evidence_support": [],
                    "evidence_contradict": [],
                    "assumptions": [],
                    "limitations": ["no evidence was recorded for this claim"],
                })
                out["questions"].append(
                    "What evidence would test claim %s?" % claim["id"])
            for ref in support_refs + against_refs:
                if ("evidence", ref["id"]) not in registry:
                    continue
                if ref not in out["evidence_refs"]:
                    out["evidence_refs"].append(ref)
        out["summary"] = (
            "Researcher reviewed %d claims and recorded %d findings from the "
            "investigation evidence." % (len(self._claims(brief)),
                                         len(out["findings"])))
        out["uncertainty"] = {
            "level": "medium",
            "notes": "Evidence coverage is limited to the supplied record.",
        }
        return out

    def _analyst(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        out = self._base(brief, "analyst")
        claims = self._claims(brief)
        evidence_ids: Dict[str, List[str]] = {}
        # Direction of each evidence item, so a shared item is never reported
        # as supporting a claim that the record says it contradicts.
        directions: Dict[str, set] = {}
        for claim in claims:
            for item in claim["evidence"]:
                if item["id"]:
                    evidence_ids.setdefault(item["id"], []).append(claim["id"])
                    directions.setdefault(item["id"], set()).add(
                        item["direction"])
        for claim in claims:
            support, against = self._split(claim)
            if support and against:
                out["findings"].append({
                    "claim_id": claim["id"],
                    "statement": (
                        "Claim %s mixes supporting and contradicting evidence, "
                        "so a discriminating comparison is needed before it can "
                        "be accepted." % claim["id"]),
                    "confidence": 0.55,
                    "evidence_support": [
                        {"type": "evidence", "id": e["id"], "label": e["summary"]}
                        for e in support if e["id"]],
                    "evidence_contradict": [
                        {"type": "evidence", "id": e["id"], "label": e["summary"]}
                        for e in against if e["id"]],
                    "assumptions": ["the evidence items measure the same outcome"],
                    "limitations": ["causal ordering is not established"],
                })
            if len(claim["evidence"]) == 1:
                # One observation is not automatically support. The direction
                # recorded for the item decides which side it is filed under.
                single = claim["evidence"][0]
                single_ref = ([{"type": "evidence", "id": single["id"],
                                "label": single["summary"]}]
                              if single["id"] else [])
                if single["direction"] == "contradicts":
                    out["findings"].append({
                        "claim_id": claim["id"],
                        "statement": (
                            "Claim %s rests on a single contradicting "
                            "observation, so it cannot be accepted and a "
                            "replicate is needed." % claim["id"]),
                        "confidence": 0.45,
                        "evidence_support": [],
                        "evidence_contradict": single_ref,
                        "assumptions": [],
                        "limitations": [
                            "single observation, no replicate",
                            "no supporting evidence was recorded",
                        ],
                    })
                else:
                    out["findings"].append({
                        "claim_id": claim["id"],
                        "statement": (
                            "The conclusion for claim %s rests on a single "
                            "supporting observation, so a replicate is needed."
                            % claim["id"]),
                        "confidence": 0.4,
                        "evidence_support": single_ref,
                        "evidence_contradict": [],
                        "assumptions": [],
                        "limitations": ["single observation, no replicate"],
                    })
        shared = sorted({eid for eid, cids in evidence_ids.items()
                         if len(cids) > 1})
        if shared:
            chosen = shared[:5]
            # Only an item recorded as support may sit in the support list.
            out["findings"].append({
                "claim_id": None,
                "statement": (
                    "Evidence %s is used by more than one claim, so the claims "
                    "are not independent comparisons." % ", ".join(chosen)),
                "confidence": 0.6,
                "evidence_support": [
                    {"type": "evidence", "id": eid, "label": ""}
                    for eid in chosen if directions.get(eid) == {"supports"}],
                "evidence_contradict": [
                    {"type": "evidence", "id": eid, "label": ""}
                    for eid in chosen if directions.get(eid) == {"contradicts"}],
                "assumptions": ["evidence can be reused across claims"],
                "limitations": ["shared evidence weakens independence"],
            })
            out["limitations"].append(
                "Some evidence items are shared between claims.")
        out["summary"] = (
            "Analyst examined %d claims for causal structure, shared evidence "
            "and assumption gaps." % len(claims))
        out["assumptions"].append(
            "The supplied evidence record is complete for the question.")
        out["uncertainty"] = {
            "level": "high" if shared else "medium",
            "notes": "No external data was consulted.",
        }
        return out

    def _experimenter(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        out = self._base(brief, "experimenter")
        context = brief.get("context") if isinstance(brief.get("context"), dict) else {}
        run_plan = context.get("simulate") if isinstance(
            context.get("simulate"), dict) else None
        for claim in self._claims(brief):
            support, against = self._split(claim)
            if not (support and against) and len(claim["evidence"]) != 1:
                continue
            design = {
                "claim_id": claim["id"],
                "title": "Discriminating experiment for claim %s" % claim["id"],
                "design": ("Run a controlled comparison that varies only the "
                           "factor named in the claim and repeats the "
                           "measurement at least three times."),
                "success_criteria": [
                    "the measured outcome moves in the claimed direction",
                    "the replicate spread is reported",
                ],
                "metrics": ["outcome", "replicate_spread"],
                "limitations": [
                    "dry design only; the deterministic adapter reports "
                    "simulated outcomes",
                ],
            }
            if run_plan:
                design["simulation"] = dict(run_plan)
            out["experiments"].append(design)
            out["findings"].append({
                "claim_id": claim["id"],
                "statement": (
                    "A controlled comparison is the smallest experiment that "
                    "can separate the evidence for claim %s." % claim["id"]),
                "confidence": 0.5,
                # File each evidence item under its recorded direction only.
                "evidence_support": [
                    {"type": "evidence", "id": e["id"], "label": e["summary"]}
                    for e in support if e["id"]],
                "evidence_contradict": [
                    {"type": "evidence", "id": e["id"], "label": e["summary"]}
                    for e in against if e["id"]],
                "assumptions": ["the factor can be varied independently"],
                "limitations": ["experiment not executed in this environment"],
            })
        if not out["experiments"]:
            out["limitations"].append(
                "No claim required a new experiment under the current rules.")
        out["summary"] = (
            "Experimenter produced %d experiment designs from the recorded "
            "evidence." % len(out["experiments"]))
        out["uncertainty"] = {
            "level": "medium",
            "notes": "Designs are unexecuted unless a simulation plan is provided.",
        }
        return out

    def _critic(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        out = self._base(brief, "critic")
        prior = _as_list(brief.get("prior_findings"))
        registry = {
            (ref["type"], ref["id"]) for ref in _ref_list(brief.get("evidence_refs"))
        }
        designs = _as_list(brief.get("prior_experiments"))
        for finding in prior:
            if not isinstance(finding, dict):
                continue
            support = _ref_list(finding.get("evidence_support"))
            against = _ref_list(finding.get("evidence_contradict"))
            statement = _text(finding.get("statement"))
            if not statement:
                continue
            known_support = [r for r in support if (r["type"], r["id"]) in registry]
            unknown = [r for r in support + against
                       if (r["type"], r["id"]) not in registry]
            if not support and not against:
                out["challenges"].append({
                    "finding_ref": finding.get("id"),
                    "claim_id": finding.get("claim_id"),
                    "kind": "unsupported_claim",
                    "argument": (
                        "The finding states a conclusion with no evidence "
                        "reference at all."),
                    "evidence_refs": [],
                })
            elif unknown:
                out["challenges"].append({
                    "finding_ref": finding.get("id"),
                    "claim_id": finding.get("claim_id"),
                    "kind": "unsupported_claim",
                    "argument": (
                        "The finding cites evidence that is not in the run "
                        "evidence record: %s"
                        % ", ".join(sorted({r["id"] for r in unknown})[:5])),
                    "evidence_refs": unknown,
                })
            if support and against and not _mentions_conflict(statement):
                out["challenges"].append({
                    "finding_ref": finding.get("id"),
                    "claim_id": finding.get("claim_id"),
                    "kind": "conflicting_evidence",
                    "argument": (
                        "The finding reports support while the same record holds "
                        "contradicting evidence, and the statement does not "
                        "acknowledge the conflict."),
                    "evidence_refs": against or support,
                })
            if known_support and not _as_list(finding.get("limitations")):
                out["challenges"].append({
                    "finding_ref": finding.get("id"),
                    "claim_id": finding.get("claim_id"),
                    "kind": "missing_assumption",
                    "argument": (
                        "The finding lists no limitation or assumption, so its "
                        "scope cannot be judged."),
                    "evidence_refs": known_support[:1],
                })
        for design in designs:
            if not isinstance(design, dict):
                continue
            if not _as_list(design.get("success_criteria")):
                out["challenges"].append({
                    "finding_ref": None,
                    "claim_id": design.get("claim_id"),
                    "kind": "weak_methodology",
                    "argument": "The experiment design has no success criteria.",
                    "evidence_refs": [],
                    "target_kind": "experiment",
                    "target_ref": _text(design.get("title"), 200),
                })
            if not _as_list(design.get("limitations")):
                out["challenges"].append({
                    "finding_ref": None,
                    "claim_id": design.get("claim_id"),
                    "kind": "incomplete_comparison",
                    "argument": (
                        "The experiment design names no baseline comparison."),
                    "evidence_refs": [],
                    "target_kind": "experiment",
                    "target_ref": _text(design.get("title"), 200),
                })
        out["summary"] = (
            "Critic reviewed %d prior findings and raised %d challenges."
            % (len(prior), len(out["challenges"])))
        out["uncertainty"] = {
            "level": "low",
            "notes": "Challenges are structural checks against the evidence record.",
        }
        return out

    def _synthesizer(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        out = self._base(brief, "synthesizer")
        prior = _as_list(brief.get("prior_findings"))
        challenges = _as_list(brief.get("prior_challenges"))
        accepted = [c for c in challenges
                    if isinstance(c, dict) and c.get("status") == "accepted"]
        out["summary"] = (
            "Synthesizer combined %d findings and %d challenges (%d accepted) "
            "into one structured result."
            % (len(prior), len(challenges), len(accepted)))
        out["limitations"].append(
            "Agreement between agents is not independent scientific "
            "verification.")
        out["uncertainty"] = {
            "level": "medium" if accepted else "low",
            "notes": "Final classification is computed by the orchestrator.",
        }
        return out

    def execute(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(brief, dict):
            raise ValidationError("agent brief must be a JSON object")
        role = brief.get("role")
        if role not in self.roles:
            raise ValidationError("unsupported agent role: " + str(role))
        handler = getattr(self, "_" + role)
        started = time.perf_counter()
        output = handler(brief)
        output["duration_ms"] = int((time.perf_counter() - started) * 1000)
        output["generated_at_epoch_ms"] = 0  # deterministic placeholder
        return validate_agent_output(output, role=role)


def _mentions_conflict(statement: str) -> bool:
    lowered = statement.lower()
    return any(word in lowered for word in
               ("contradict", "conflict", "mixed", "conflicting", "however"))


def build_agent_brief(agent: Any, brief: Dict[str, Any]) -> Dict[str, Any]:
    """Project a caller brief onto one agent's declared capability contract.

    Fields the agent did not declare are dropped, so an agent cannot be handed
    input its own contract does not accept.
    """
    output = dict(brief)
    contract = agent.input_contract if hasattr(agent, "input_contract") else {}
    declared = set(contract.get("supported_fields") or [])
    if declared:
        output = {key: value for key, value in brief.items()
                  if key in declared or key in (
                      "task_id", "run_id", "role", "agent_name",
                      "timeout_seconds", "evidence_refs")}
    return output


def validate_agent_output(output: Any, role: str) -> Dict[str, Any]:
    """Reject untrusted adapter output that does not meet the contract."""
    if not isinstance(output, dict):
        raise AgentContractError("agent output must be a JSON object")
    required = ("role", "summary", "findings", "evidence_refs", "questions",
                "challenges", "uncertainty")
    missing = [key for key in required if key not in output]
    if missing:
        raise AgentContractError(
            "agent output is missing required fields: " + ", ".join(missing))
    if output.get("role") != role:
        raise AgentContractError("agent output role does not match the task")
    if not isinstance(output.get("findings"), list):
        raise AgentContractError("agent findings must be a list")
    if not isinstance(output.get("challenges"), list):
        raise AgentContractError("agent challenges must be a list")
    if not isinstance(output.get("evidence_refs"), list):
        raise AgentContractError("agent evidence_refs must be a list")
    if not isinstance(output.get("uncertainty"), dict):
        raise AgentContractError("agent uncertainty must be an object")
    for finding in output["findings"]:
        if not isinstance(finding, dict):
            raise AgentContractError("each finding must be an object")
        statement = finding.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            raise AgentContractError("each finding needs a statement")
        confidence = finding.get("confidence", 0.0)
        if isinstance(confidence, bool) or not isinstance(
                confidence, (int, float)):
            raise AgentContractError("finding confidence must be a number")
        if not 0.0 <= float(confidence) <= 1.0:
            raise AgentContractError(
                "finding confidence must be between 0.0 and 1.0")
        finding["statement"] = statement.strip()[:MAX_STATEMENT_CHARS]
    for challenge in output["challenges"]:
        if not isinstance(challenge, dict):
            raise AgentContractError("each challenge must be an object")
        kind = challenge.get("kind")
        if kind not in ("unsupported_claim", "conflicting_evidence",
                        "missing_assumption", "weak_methodology",
                        "incomplete_comparison"):
            raise AgentContractError("unknown challenge kind: " + str(kind))
        argument = challenge.get("argument")
        if not isinstance(argument, str) or not argument.strip():
            raise AgentContractError("each challenge needs an argument")
        challenge["argument"] = argument.strip()[:MAX_STATEMENT_CHARS]
    if len(canonical_json(output).encode("utf-8")) > MAX_OUTPUT_BYTES:
        raise AgentContractError("agent output exceeds the size limit")
    output["contract_version"] = "1"
    return output


# ----------------------------------------------------------------------
# Provider-independent LLM interface
# ----------------------------------------------------------------------
class LLMAdapterInterface(AgentAdapter):
    """Interface for a future model provider.

    A transport callable is required. The transport receives the prompt and
    the timeout and must return a JSON object that satisfies the agent output
    contract. No transport is configured by default, so ``available()`` is
    false and every call raises ``ProviderUnavailableError``. That is the
    honest state: no provider integration exists in this release.
    """

    adapter_id = "llm_interface"
    adapter_version = "1"
    provider = "unconfigured"
    model_id = None
    deterministic = False
    thread_safe = True
    roles = AGENT_ROLES

    def __init__(self, transport: Optional[Callable[[str, float], Any]] = None,
                 provider: str = "unconfigured",
                 model_id: Optional[str] = None,
                 adapter_id: Optional[str] = None):
        self._transport = transport
        self.provider = provider
        self.model_id = model_id
        if adapter_id:
            self.adapter_id = adapter_id

    def capabilities(self) -> Dict[str, Any]:
        return {
            "deterministic": False,
            "provider": self.provider,
            "model_id": self.model_id,
            "roles": list(self.roles),
            "available": self.available(),
            "real_world_validation": False,
            "notes": ("Provider interface only. No provider is configured and "
                      "no network call is made."),
        }

    def available(self) -> bool:
        return self._transport is not None

    def execute(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        if self._transport is None:
            raise ProviderUnavailableError(
                "no model provider transport is configured for the LLM agent "
                "interface")
        role = brief.get("role")
        if role not in self.roles:
            raise ValidationError("unsupported agent role: " + str(role))
        timeout = brief.get("timeout_seconds", 30)
        prompt = canonical_json({"role": role, "brief":
            build_agent_brief(self, brief)})
        started = time.perf_counter()
        raw = self._transport(prompt, float(timeout))
        elapsed = int((time.perf_counter() - started) * 1000)
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError as exc:
                raise AgentContractError(
                    "provider returned invalid JSON") from exc
        output = validate_agent_output(raw, role=role)
        output.setdefault("duration_ms", elapsed)
        return output


# ----------------------------------------------------------------------
# Registry
# ----------------------------------------------------------------------
AGENT_ADAPTERS: Dict[str, AgentAdapter] = {}


def register_agent_adapter(adapter: AgentAdapter,
                           replace: bool = False) -> AgentAdapter:
    if not isinstance(adapter, AgentAdapter):
        raise ValidationError("adapter must be an AgentAdapter")
    adapter_id = getattr(adapter, "adapter_id", None)
    if not isinstance(adapter_id, str) or not adapter_id.strip():
        raise ValidationError("adapter_id is required")
    if not getattr(adapter, "roles", None):
        raise ValidationError("adapter must declare at least one role")
    for role in adapter.roles:
        if role not in AGENT_ROLES:
            raise ValidationError("unsupported agent role: " + str(role))
    if adapter_id in AGENT_ADAPTERS and not replace:
        raise ValidationError(
            "agent adapter is already registered: " + adapter_id)
    AGENT_ADAPTERS[adapter_id] = adapter
    return adapter


def unregister_agent_adapter(adapter_id: str) -> None:
    """Remove an adapter. Intended for tests and tooling, not the public API."""
    AGENT_ADAPTERS.pop(adapter_id, None)


def get_agent_adapter(adapter_id: str) -> AgentAdapter:
    adapter = AGENT_ADAPTERS.get(adapter_id)
    if adapter is None:
        raise ValidationError("agent adapter is not registered: " + str(adapter_id))
    return adapter


def list_agent_adapters() -> List[Dict[str, Any]]:
    return [AGENT_ADAPTERS[key].identity()
            for key in sorted(AGENT_ADAPTERS)]


register_agent_adapter(DeterministicSpecialistAdapter())
register_agent_adapter(LLMAdapterInterface())
