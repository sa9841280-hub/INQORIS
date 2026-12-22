"""Evidence-centered diagnosis.

This module is domain-independent. It operates on abstract problems,
observations, evidence, hypotheses, experiments and outcomes. Domain-specific
details such as Python AST nodes or call graphs must stay outside this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Sequence


class OutcomeType(str, Enum):
    SUPPORTED = "supported"
    PLAUSIBLE = "plausible"
    INSUFFICIENT = "insufficient"
    MULTIPLE = "multiple"
    UNSUPPORTED = "unsupported"


@dataclass
class Observation:
    observation_id: str
    kind: str
    description: str
    source: str = ""
    location: Optional[str] = None
    value: Any = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "kind": self.kind,
            "description": self.description,
            "source": self.source,
            "location": self.location,
            "value": self.value,
        }


@dataclass
class Evidence:
    evidence_id: str
    kind: str
    source_type: str
    origin: str
    subject: str = ""
    target: Optional[str] = None
    location: Optional[str] = None
    strength: str = "inferred"  # direct | inferred | heuristic
    supports: List[str] = field(default_factory=list)
    contradicts: List[str] = field(default_factory=list)
    independence_key: Optional[str] = None
    provenance: Dict[str, Any] = field(default_factory=dict)
    unresolved: bool = False
    assumptions: List[str] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict)

    def weight(self) -> float:
        return {"direct": 3.0, "inferred": 2.0, "heuristic": 1.0}.get(
            self.strength, 1.0
        )

    def independence(self) -> str:
        if self.independence_key:
            return self.independence_key
        return f"{self.source_type}:{self.origin}:{self.subject}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "kind": self.kind,
            "source_type": self.source_type,
            "origin": self.origin,
            "subject": self.subject,
            "target": self.target,
            "location": self.location,
            "strength": self.strength,
            "supports": list(self.supports),
            "contradicts": list(self.contradicts),
            "independence_key": self.independence(),
            "provenance": dict(self.provenance),
            "unresolved": self.unresolved,
            "assumptions": list(self.assumptions),
        }


@dataclass
class Hypothesis:
    hypothesis_id: str
    explanation: str
    location: Optional[str] = None
    suspected_components: List[str] = field(default_factory=list)
    supporting_evidence: List[str] = field(default_factory=list)
    contradicting_evidence: List[str] = field(default_factory=list)
    missing_evidence: List[str] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    predicted_observations: List[str] = field(default_factory=list)
    observed_symptoms: List[str] = field(default_factory=list)
    tested_predictions: List[str] = field(default_factory=list)
    contradicted_predictions: List[str] = field(default_factory=list)
    supporting_predictions: List[str] = field(default_factory=list)
    contradicting_predictions: List[str] = field(default_factory=list)
    inconclusive_predictions: List[str] = field(default_factory=list)
    untested_predictions: List[str] = field(default_factory=list)
    failed_predictions: List[str] = field(default_factory=list)
    status: str = "active"  # active | rejected | supported | unresolved
    uncertainty: str = "plausible"
    score: float = 0.0
    unresolved: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "hypothesis_id": self.hypothesis_id,
            "explanation": self.explanation,
            "location": self.location,
            "suspected_components": list(self.suspected_components),
            "supporting_evidence": list(self.supporting_evidence),
            "contradicting_evidence": list(self.contradicting_evidence),
            "missing_evidence": list(self.missing_evidence),
            "assumptions": list(self.assumptions),
            "predicted_observations": list(self.predicted_observations),
            "observed_symptoms": list(self.observed_symptoms),
            "supporting_predictions": list(self.supporting_predictions),
            "contradicting_predictions": list(self.contradicting_predictions),
            "inconclusive_predictions": list(self.inconclusive_predictions),
            "untested_predictions": list(self.untested_predictions),
            "failed_predictions": list(self.failed_predictions),
            "status": self.status,
            "uncertainty": self.uncertainty,
            "score": round(self.score, 4),
            "unresolved": self.unresolved,
        }


@dataclass
class Experiment:
    experiment_id: str
    description: str
    question: str = ""
    target_hypotheses: List[str] = field(default_factory=list)
    distinguishes: List[str] = field(default_factory=list)
    possible_outcomes: List[str] = field(default_factory=list)
    outcome_likelihoods: Optional[List[List[float]]] = field(default_factory=list)
    required_input: str = ""
    preconditions: List[str] = field(default_factory=list)
    safety_constraints: List[str] = field(default_factory=list)
    cost: float = 1.0
    safety: float = 1.0
    expected_distinction: float = 1.0
    expected_information_gain: Optional[float] = None
    information_gain_uncertainty: str = ""
    information_gain_status: str = "unknown"
    rank_score: float = 0.0

    def __post_init__(self) -> None:
        if self.outcome_likelihoods is None:
            self.outcome_likelihoods = []
        validate_outcome_likelihoods(self.outcome_likelihoods)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "description": self.description,
            "question": self.question,
            "target_hypotheses": list(self.target_hypotheses),
            "distinguishes": list(self.distinguishes),
            "possible_outcomes": list(self.possible_outcomes),
            "outcome_likelihoods": [list(row) for row in self.outcome_likelihoods],
            "required_input": self.required_input,
            "preconditions": list(self.preconditions),
            "safety_constraints": list(self.safety_constraints),
            "cost": self.cost,
            "safety": self.safety,
            "expected_distinction": self.expected_distinction,
            "expected_information_gain": self.expected_information_gain,
            "information_gain_uncertainty": self.information_gain_uncertainty,
            "information_gain_status": self.information_gain_status,
            "rank_score": round(self.rank_score, 4),
        }


@dataclass
class DiagnosisProblem:
    name: str
    description: str
    structure: Dict[str, Any] = field(default_factory=dict)
    observations: List[Observation] = field(default_factory=list)
    constraints: List[str] = field(default_factory=list)
    uncertainties: List[str] = field(default_factory=list)
    missing_information: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "structure": dict(self.structure),
            "observations": [o.to_dict() for o in self.observations],
            "constraints": list(self.constraints),
            "uncertainties": list(self.uncertainties),
            "missing_information": list(self.missing_information),
        }


@dataclass
class DiagnosisResult:
    problem: DiagnosisProblem
    evidence: List[Evidence]
    hypotheses: List[Hypothesis]
    outcome: OutcomeType
    ranked_hypotheses: List[Hypothesis]
    experiments: List[Experiment]
    explanation: Dict[str, Any]
    contradictions: List[str] = field(default_factory=list)
    duplicate_evidence_groups: Dict[str, List[str]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "problem": self.problem.to_dict(),
            "evidence": [e.to_dict() for e in self.evidence],
            "hypotheses": [h.to_dict() for h in self.hypotheses],
            "outcome": self.outcome.value,
            "ranked_hypotheses": [h.to_dict() for h in self.ranked_hypotheses],
            "experiments": [e.to_dict() for e in self.experiments],
            "explanation": self.explanation,
            "contradictions": list(self.contradictions),
            "duplicate_evidence_groups": {
                k: list(v) for k, v in self.duplicate_evidence_groups.items()
            },
        }


@dataclass
class ScoringWeights:
    """Explicit, configurable heuristic scoring weights.

    These weights are heuristic. They are not calibrated probabilities.
    """

    direct_evidence: float = 3.0
    inferred_evidence: float = 2.0
    heuristic_evidence: float = 1.0
    coverage_bonus: float = 0.5
    assumption_penalty: float = 0.5
    unresolved_penalty: float = 1.0
    missing_evidence_penalty: float = 0.25
    prediction_support_bonus: float = 0.5
    prediction_contradiction_penalty: float = 1.0
    prediction_failure_penalty: float = 0.5

    def evidence_weight(self, strength: str) -> float:
        return {
            "direct": self.direct_evidence,
            "inferred": self.inferred_evidence,
            "heuristic": self.heuristic_evidence,
        }.get(strength, self.heuristic_evidence)


class ProbabilityValidationError(ValueError):
    """Raised when an outcome likelihood distribution is invalid."""


def validate_outcome_likelihoods(
    likelihoods: Optional[Sequence[Sequence[float]]],
    n_hypotheses: Optional[int] = None,
    tolerance: float = 1e-9,
) -> None:
    """Validate fully specified outcome likelihood distributions.

    ``None`` or an empty list represents an unknown distribution and is not
    an error. Every supplied row must be finite, non-negative, at most one,
    and sum to one within ``tolerance``.
    """
    if not likelihoods:
        return None
    if n_hypotheses is not None and len(likelihoods) != n_hypotheses:
        raise ProbabilityValidationError(
            f"outcome likelihoods describe {len(likelihoods)} hypotheses, "
            f"expected {n_hypotheses}"
        )
    for row_index, row in enumerate(likelihoods):
        if not isinstance(row, Sequence) or not row:
            raise ProbabilityValidationError(
                f"outcome likelihood row {row_index} is empty or not a sequence"
            )
        for value in row:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ProbabilityValidationError(
                    f"outcome likelihood row {row_index} contains non-numeric {value!r}"
                )
            if value != value or value in (float("inf"), float("-inf")):
                raise ProbabilityValidationError(
                    f"outcome likelihood row {row_index} contains non-finite {value!r}"
                )
            if value < 0.0 or value > 1.0:
                raise ProbabilityValidationError(
                    f"outcome likelihood row {row_index} contains out-of-range {value!r}"
                )
        total = sum(float(value) for value in row)
        if abs(total - 1.0) > tolerance:
            raise ProbabilityValidationError(
                f"outcome likelihood row {row_index} sums to {total!r}, not 1.0"
            )
    return None


class EvidenceCenteredPipeline:
    """Reusable, domain-independent diagnosis pipeline."""

    def __init__(
        self,
        problem: DiagnosisProblem,
        evidence: Optional[List[Evidence]] = None,
        hypotheses: Optional[List[Hypothesis]] = None,
        tie_epsilon: float = 0.5,
        supported_threshold: float = 3.0,
        scoring: Optional[ScoringWeights] = None,
    ) -> None:
        self.problem = problem
        self.raw_evidence = list(evidence or [])
        self.raw_hypotheses = list(hypotheses or [])
        self.tie_epsilon = tie_epsilon
        self.supported_threshold = supported_threshold
        self.scoring = scoring or ScoringWeights()
        self.evidence: List[Evidence] = []
        self.hypotheses: List[Hypothesis] = []
        self.duplicate_groups: Dict[str, List[str]] = {}
        self.contradictions: List[str] = []
        self.outcome: OutcomeType = OutcomeType.INSUFFICIENT
        self.experiments: List[Experiment] = []
        self.explanation: Dict[str, Any] = {}

    # Stage B: evidence collection and deduplication.
    def collect_evidence(self) -> List[Evidence]:
        groups: Dict[str, List[Evidence]] = {}
        for item in self.raw_evidence:
            groups.setdefault(item.independence(), []).append(item)
        self.duplicate_groups = {
            key: [e.evidence_id for e in vals] for key, vals in groups.items()
            if len(vals) > 1
        }
        # Keep all records for provenance, but mark duplicates.
        self.evidence = list(self.raw_evidence)
        self._detect_contradictions()
        return self.evidence

    def _detect_contradictions(self) -> None:
        contradictions: Set[str] = set()
        by_target: Dict[Optional[str], List[Evidence]] = {}
        for item in self.evidence:
            by_target.setdefault(item.target, []).append(item)
        for target, items in by_target.items():
            supports = {e.evidence_id for e in items if target in (e.supports or [])}
            # A contradiction exists if the same evidence item both supports
            # and contradicts the same target, or items disagree.
            for item in items:
                if item.target is not None and item.target in item.supports and item.target in item.contradicts:
                    contradictions.add(
                        f"{item.evidence_id}: supports and contradicts {item.target}"
                    )
            if len({e.strength for e in items}) > 1 and any(
                e.contradicts for e in items
            ):
                contradictions.add(f"conflicting evidence for {target}")
        # Explicit contradiction flags.
        for item in self.evidence:
            if item.unresolved:
                contradictions.add(f"{item.evidence_id}: unresolved relationship")
        self.contradictions = sorted(contradictions)

    # Stage C: hypothesis generation.
    def generate_hypotheses(self) -> List[Hypothesis]:
        if self.raw_hypotheses:
            self.hypotheses = list(self.raw_hypotheses)
            return self.hypotheses
        # Group evidence by target/location.
        grouped: Dict[str, List[Evidence]] = {}
        for item in self.evidence:
            key = item.target or item.location or item.subject or "unknown"
            grouped.setdefault(key, []).append(item)
        hypotheses: List[Hypothesis] = []
        for key, items in grouped.items():
            supporting = [e.evidence_id for e in items if key in (e.supports or [key])]
            if not supporting:
                supporting = [e.evidence_id for e in items]
            contradicting = []
            for e in items:
                contradicting.extend(e.contradicts)
            missing = []
            for e in items:
                # Preserve declared missing evidence from provenance if present.
                missing.extend(e.raw.get("missing_evidence", []))
            hypotheses.append(
                Hypothesis(
                    hypothesis_id=f"H-{key}",
                    explanation=f"Possible issue at {key}",
                    location=key if key != "unknown" else None,
                    suspected_components=[key] if key != "unknown" else [],
                    supporting_evidence=supporting,
                    contradicting_evidence=sorted(set(contradicting)),
                    missing_evidence=sorted(set(missing)),
                    assumptions=[],
                    observed_symptoms=[o.observation_id for o in self.problem.observations],
                )
            )
        if not hypotheses:
            hypotheses.append(
                Hypothesis(
                    hypothesis_id="H-insufficient",
                    explanation="No supported explanation available",
                    uncertainty="insufficient",
                    missing_evidence=list(self.problem.missing_information),
                )
            )
        self.hypotheses = hypotheses
        return self.hypotheses

    # Stage D: hypothesis comparison.
    def compare_hypotheses(self) -> List[Hypothesis]:
        evidence_by_id = {e.evidence_id: e for e in self.evidence}
        observed_ids = {o.observation_id for o in self.problem.observations}
        predicted_counts: Dict[str, int] = {}
        for hyp in self.hypotheses:
            for prediction in hyp.predicted_observations:
                predicted_counts[prediction] = predicted_counts.get(prediction, 0) + 1
        for hyp in self.hypotheses:
            # Deduplicate supporting evidence by independence key.
            groups: Dict[str, float] = {}
            for eid in hyp.supporting_evidence:
                ev = evidence_by_id.get(eid)
                if ev is None:
                    continue
                key = ev.independence()
                groups[key] = max(
                    groups.get(key, 0.0), self.scoring.evidence_weight(ev.strength)
                )
            support_score = sum(groups.values())
            # Contradicting evidence.
            contradict_score = 0.0
            for eid in hyp.contradicting_evidence:
                ev = evidence_by_id.get(eid)
                contradict_score += (
                    self.scoring.evidence_weight(ev.strength) if ev else 1.0
                )
            # Coverage of observed symptoms.
            coverage_bonus = self.scoring.coverage_bonus * len(
                set(hyp.observed_symptoms) & observed_ids
            )
            # Assumption penalty.
            assumption_penalty = self.scoring.assumption_penalty * len(
                hyp.assumptions
            )
            # Unresolved penalty.
            unresolved_penalty = (
                self.scoring.unresolved_penalty if hyp.unresolved else 0.0
            )
            # Missing evidence penalty.
            missing_penalty = self.scoring.missing_evidence_penalty * len(
                hyp.missing_evidence
            )
            # Predicted observations.
            hyp.supporting_predictions = []
            hyp.contradicting_predictions = []
            hyp.inconclusive_predictions = []
            hyp.untested_predictions = []
            hyp.failed_predictions = []
            tested = set(hyp.tested_predictions)
            contradicted = set(hyp.contradicted_predictions)
            for prediction in hyp.predicted_observations:
                if prediction in observed_ids:
                    if predicted_counts.get(prediction, 0) > 1:
                        hyp.inconclusive_predictions.append(prediction)
                    else:
                        hyp.supporting_predictions.append(prediction)
                elif prediction in contradicted:
                    hyp.contradicting_predictions.append(prediction)
                elif prediction in tested:
                    hyp.failed_predictions.append(prediction)
                else:
                    hyp.untested_predictions.append(prediction)
            prediction_bonus = (
                self.scoring.prediction_support_bonus
                * len(hyp.supporting_predictions)
            )
            prediction_penalty = (
                self.scoring.prediction_contradiction_penalty
                * len(hyp.contradicting_predictions)
                + self.scoring.prediction_failure_penalty
                * len(hyp.failed_predictions)
            )
            hyp.score = (
                support_score
                - contradict_score
                - assumption_penalty
                - unresolved_penalty
                - missing_penalty
                + coverage_bonus
                + prediction_bonus
                - prediction_penalty
            )
            # Uncertainty classification update.
            if hyp.contradicting_evidence or hyp.contradicting_predictions:
                hyp.uncertainty = "plausible"
            if (
                contradict_score > 0
                and contradict_score >= support_score
            ) or hyp.contradicting_predictions:
                hyp.status = "rejected"
            elif (
                hyp.score >= self.supported_threshold
                and support_score > 0
                and not hyp.failed_predictions
                and not hyp.untested_predictions
            ):
                hyp.status = "supported"
            else:
                hyp.status = "active"
        self.hypotheses.sort(key=lambda h: (-h.score, h.hypothesis_id))
        return self.hypotheses

    # Stage E: abstention/outcome.
    def decide_outcome(self) -> OutcomeType:
        if not self.evidence:
            self.outcome = OutcomeType.INSUFFICIENT
            return self.outcome
        if not self.hypotheses:
            self.outcome = OutcomeType.INSUFFICIENT
            return self.outcome
        top = self.hypotheses[0]
        # Unsupported construct if any hypothesis explicitly unsupported.
        if any(h.uncertainty == "unsupported" for h in self.hypotheses):
            # Only choose unsupported if it is the top or no supported alternative.
            if top.uncertainty == "unsupported":
                self.outcome = OutcomeType.UNSUPPORTED
                return self.outcome
        if top.score <= 0:
            self.outcome = OutcomeType.INSUFFICIENT
            return self.outcome
        # Multiple unresolved explanations.
        close = [
            h for h in self.hypotheses
            if abs(h.score - top.score) <= self.tie_epsilon and h.score > 0
        ]
        if len(close) > 1:
            self.outcome = OutcomeType.MULTIPLE
            return self.outcome
        # A hypothesis cannot be confirmed on score alone: it needs support and
        # no failed or untested predictions.
        if top.status != "supported":
            if top.score > 0:
                self.outcome = OutcomeType.PLAUSIBLE
                return self.outcome
            self.outcome = OutcomeType.INSUFFICIENT
            return self.outcome
        if top.contradicting_evidence or top.missing_evidence:
            self.outcome = OutcomeType.PLAUSIBLE
            return self.outcome
        if top.score >= self.supported_threshold:
            self.outcome = OutcomeType.SUPPORTED
            return self.outcome
        self.outcome = OutcomeType.PLAUSIBLE
        return self.outcome

    # Stage F: experiment recommendation.
    def recommend_experiments(self) -> List[Experiment]:
        experiments: List[Experiment] = []
        if self.outcome in (OutcomeType.SUPPORTED,):
            self.experiments = experiments
            return experiments
        top_ids = [h.hypothesis_id for h in self.hypotheses[:3]]
        n_h = len(self.hypotheses)
        # Experiment 1: inspect suspected location.
        for hyp in self.hypotheses[:3]:
            if hyp.location:
                likelihoods = []
                for h in self.hypotheses:
                    if h.hypothesis_id == hyp.hypothesis_id:
                        likelihoods.append([1.0, 0.0])
                    else:
                        likelihoods.append([0.0, 1.0])
                experiments.append(
                    Experiment(
                        experiment_id=f"inspect-{hyp.hypothesis_id}",
                        description=f"Inspect the call site and return value at {hyp.location}.",
                        question=f"Is the defect at {hyp.location}?",
                        target_hypotheses=[hyp.hypothesis_id],
                        distinguishes=[hyp.hypothesis_id],
                        possible_outcomes=["defect_confirmed", "defect_not_found"],
                        outcome_likelihoods=likelihoods,
                        required_input="source location and runtime value",
                        preconditions=["access to the suspected component"],
                        safety_constraints=["read-only inspection"],
                        cost=1.0,
                        safety=1.0,
                        expected_distinction=1.0,
                    )
                )
        # Experiment 2: boundary values.
        if self.problem.observations:
            likelihoods = [[0.5, 0.5] for _ in range(n_h)]
            experiments.append(
                Experiment(
                    experiment_id="boundary-values",
                    description="Add boundary-value tests for the observed failing inputs.",
                    question="Do boundary inputs reproduce the failure?",
                    target_hypotheses=top_ids,
                    distinguishes=top_ids,
                    possible_outcomes=["failure_reproduced", "no_failure"],
                    outcome_likelihoods=likelihoods,
                    required_input="boundary values",
                    preconditions=["test harness available"],
                    safety_constraints=["no production data"],
                    cost=2.0,
                    safety=1.0,
                    expected_distinction=float(len(top_ids)),
                    information_gain_uncertainty="outcome probabilities are estimates",
                )
            )
        # Experiment 3: trace transformation.
        if len(self.hypotheses) > 1:
            likelihoods = []
            for i, h in enumerate(self.hypotheses):
                if i == 0:
                    likelihoods.append([1.0, 0.0])
                elif i == 1:
                    likelihoods.append([0.0, 1.0])
                else:
                    likelihoods.append([0.5, 0.5])
            experiments.append(
                Experiment(
                    experiment_id="trace-transformation",
                    description="Trace the specific data transformation between competing locations.",
                    question="Which transformation introduces the defect?",
                    target_hypotheses=top_ids,
                    distinguishes=[h.hypothesis_id for h in self.hypotheses[:2]],
                    possible_outcomes=["transformation_fault", "no_fault"],
                    outcome_likelihoods=likelihoods,
                    required_input="intermediate values",
                    preconditions=["instrumentation available"],
                    safety_constraints=["read-only tracing"],
                    cost=2.0,
                    safety=1.0,
                    expected_distinction=2.0,
                )
            )
        # Compute expected information gain where possible. Hypothesis scores are
        # used as the prior when they contain positive evidence; otherwise a
        # uniform prior is used. Unknown gains remain unknown.
        scores = [max(h.score, 0.0) for h in self.hypotheses]
        total_score = sum(scores)
        if total_score > 0.0:
            post = [value / total_score for value in scores]
        else:
            post = [1.0 / n_h if n_h else 0.0 for _ in range(n_h)]
        for exp in experiments:
            gain, reason = _experiment_information_gain(exp, post)
            exp.expected_information_gain = gain
            if gain is None:
                exp.information_gain_status = "unknown"
                if reason:
                    exp.information_gain_uncertainty = reason
            else:
                exp.information_gain_status = "zero" if gain == 0.0 else "known"
                if reason:
                    exp.information_gain_uncertainty = reason
            denom = exp.cost if exp.cost > 0 else 1.0
            exp.rank_score = (exp.expected_distinction * exp.safety) / denom
        experiments.sort(key=lambda e: (-e.rank_score, e.experiment_id))
        self.experiments = experiments
        return self.experiments

    def explain(self) -> Dict[str, Any]:
        ranked = self.hypotheses
        best = ranked[0].to_dict() if ranked else None
        alternatives = [h.to_dict() for h in ranked[1:4]]
        if self.outcome == OutcomeType.SUPPORTED:
            reason = "Top hypothesis has strong independent support."
        elif self.outcome == OutcomeType.PLAUSIBLE:
            reason = "Top hypothesis is plausible but has gaps or contradictions."
        elif self.outcome == OutcomeType.MULTIPLE:
            reason = "Multiple hypotheses remain unresolved."
        elif self.outcome == OutcomeType.UNSUPPORTED:
            reason = "The available analysis construct is unsupported."
        else:
            reason = "Insufficient evidence to support a diagnosis."
        self.explanation = {
            "outcome": self.outcome.value,
            "best": best,
            "alternatives": alternatives,
            "reason": reason,
            "contradictions": list(self.contradictions),
            "duplicate_evidence_groups": {
                k: list(v) for k, v in self.duplicate_groups.items()
            },
            "experiments": [e.to_dict() for e in self.experiments],
            "uncertainty": {
                "hypothesis_count": len(self.hypotheses),
                "evidence_count": len(self.evidence),
                "duplicate_groups": len(self.duplicate_groups),
            },
        }
        return self.explanation

    def run(self) -> DiagnosisResult:
        self.collect_evidence()
        self.generate_hypotheses()
        self.compare_hypotheses()
        self.decide_outcome()
        self.recommend_experiments()
        self.explain()
        return DiagnosisResult(
            problem=self.problem,
            evidence=self.evidence,
            hypotheses=self.hypotheses,
            outcome=self.outcome,
            ranked_hypotheses=list(self.hypotheses),
            experiments=self.experiments,
            explanation=self.explanation,
            contradictions=self.contradictions,
            duplicate_evidence_groups=self.duplicate_groups,
        )


def _experiment_information_gain(experiment, posterior):
    """Local helper to avoid importing experiment_selection (circular)."""
    if not getattr(experiment, "outcome_likelihoods", None):
        return None, "unknown outcome model (ABSTAIN: no outcome likelihoods)"
    if len(experiment.outcome_likelihoods) != len(posterior):
        return None, "unknown outcome model (ABSTAIN: likelihood shape mismatch)"
    try:
        validate_outcome_likelihoods(
            experiment.outcome_likelihoods, len(posterior)
        )
        from chaosmind.inference.eig import expected_information_gain

        gain = expected_information_gain(posterior, experiment.outcome_likelihoods)
    except Exception as exc:
        return None, f"invalid outcome model (ABSTAIN: {exc})"
    return float(gain), ""
