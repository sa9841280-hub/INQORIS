"""Adaptive problem-solving loop.

The loop selects one experiment, executes it through a safe adapter, observes
the outcome, creates an evidence record, updates the posterior over
hypotheses, and then re-selects. Selection can change after every observed
outcome.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .diagnosis import Experiment, Hypothesis, Evidence
from .experiment_selection import (
    compare_selection_strategies,
    experiment_information_gain,
)
from chaosmind.hypotheses.posterior import posterior_update


@dataclass
class HypothesisUpdate:
    hypothesis_id: str
    posterior_before: float
    posterior_after: float
    status_before: str
    status_after: str


@dataclass
class ExperimentEvidenceRecord:
    """Provenance record for one executed experiment."""

    evidence_id: str
    experiment_id: str
    sequence: int
    problem: str
    hypotheses_before: List[Dict[str, Any]]
    predicted_observations: Dict[str, List[str]]
    observed_outcome: str
    outcome_index: int
    classification: str
    supported_hypotheses: List[str] = field(default_factory=list)
    contradicted_hypotheses: List[str] = field(default_factory=list)
    inconclusive_hypotheses: List[str] = field(default_factory=list)
    hypothesis_updates: List[HypothesisUpdate] = field(default_factory=list)
    posterior_before: List[float] = field(default_factory=list)
    posterior_after: List[float] = field(default_factory=list)
    source: str = "adaptive_loop"
    executor: str = "unknown"
    safe: bool = True
    reason: str = ""
    provenance: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "experiment_id": self.experiment_id,
            "sequence": self.sequence,
            "problem": self.problem,
            "hypotheses_before": [dict(item) for item in self.hypotheses_before],
            "predicted_observations": {
                key: list(value) for key, value in self.predicted_observations.items()
            },
            "observed_outcome": self.observed_outcome,
            "outcome_index": self.outcome_index,
            "classification": self.classification,
            "supported_hypotheses": list(self.supported_hypotheses),
            "contradicted_hypotheses": list(self.contradicted_hypotheses),
            "inconclusive_hypotheses": list(self.inconclusive_hypotheses),
            "hypothesis_updates": [
                {
                    "hypothesis_id": update.hypothesis_id,
                    "posterior_before": update.posterior_before,
                    "posterior_after": update.posterior_after,
                    "status_before": update.status_before,
                    "status_after": update.status_after,
                }
                for update in self.hypothesis_updates
            ],
            "posterior_before": list(self.posterior_before),
            "posterior_after": list(self.posterior_after),
            "source": self.source,
            "executor": self.executor,
            "safe": self.safe,
            "reason": self.reason,
            "provenance": dict(self.provenance),
        }


@dataclass
class AdaptiveStep:
    step: int
    experiment_id: str
    outcome: str
    outcome_index: int
    posterior_before: List[float]
    posterior_after: List[float]
    information_gain: Optional[float]
    cost: float
    stopped_reason: str = ""
    evidence_id: str = ""


@dataclass
class AdaptiveResult:
    strategy: str
    seed: int = 0
    config: Dict[str, Any] = field(default_factory=dict)
    steps: List[AdaptiveStep] = field(default_factory=list)
    selected: List[str] = field(default_factory=list)
    total_cost: float = 0.0
    remaining_budget: float = 0.0
    posterior: List[float] = field(default_factory=list)
    abstained: bool = False
    stopped_reason: str = ""
    history: List[Dict[str, Any]] = field(default_factory=list)
    evidence_records: List[ExperimentEvidenceRecord] = field(default_factory=list)
    evidence_trace: List[str] = field(default_factory=list)
    failed_experiments: List[str] = field(default_factory=list)


class AdaptiveLoop:
    """Run a genuinely adaptive experiment loop."""

    def __init__(
        self,
        hypotheses: Sequence[Hypothesis],
        experiments: Sequence[Experiment],
        budget: float,
        executor: Optional[Callable[[Experiment], Any]] = None,
        execute: Optional[Callable[[Experiment], Any]] = None,
        safe_executor: Optional[Callable[[Experiment], Any]] = None,
        problem: Optional[Any] = None,
        seed: int = 0,
        max_steps: Optional[int] = None,
        posterior: Optional[Sequence[float]] = None,
        confidence_threshold: float = 0.95,
        min_gain: float = 0.0,
        source: str = "adaptive_loop",
        config: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.hypotheses = [h for h in hypotheses]
        self.experiments = [e for e in experiments]
        self.budget = float(budget)
        self.executor = executor or execute or safe_executor
        if self.executor is None:
            raise ValueError("an experiment executor is required")
        self.executor_name = getattr(self.executor, "__name__", type(self.executor).__name__)
        self.problem = problem
        self.seed = seed
        self.max_steps = max_steps
        self.confidence_threshold = confidence_threshold
        self.min_gain = min_gain
        self.source = source
        self.config = dict(config or {})
        self.config.setdefault("budget", self.budget)
        self.config.setdefault("max_steps", self.max_steps)
        self.config.setdefault("confidence_threshold", self.confidence_threshold)
        self.config.setdefault("min_gain", self.min_gain)
        self.config.setdefault("seed", self.seed)
        if posterior is None:
            scores = [max(h.score, 0.0) for h in self.hypotheses]
            total = sum(scores)
            if total > 0.0:
                self.posterior = [s / total for s in scores]
            else:
                n = len(self.hypotheses)
                self.posterior = [1.0 / n if n else 0.0 for _ in range(n)]
        else:
            self.posterior = [float(p) for p in posterior]
        self._sequence = 0

    def _problem_name(self) -> str:
        if self.problem is not None:
            return str(getattr(self.problem, "name", self.problem))
        return "adaptive-problem"

    def _remaining(self) -> List[Experiment]:
        result = getattr(self, "_result", AdaptiveResult(strategy="adaptive"))
        selected = {s.experiment_id for s in result.steps}
        failed = set(result.failed_experiments)
        return [e for e in self.experiments
                if e.experiment_id not in selected and e.experiment_id not in failed]

    def _outcome_index(self, experiment: Experiment, outcome: Any) -> int:
        if isinstance(outcome, bool):
            outcome = int(outcome)
        if isinstance(outcome, int):
            if 0 <= outcome < len(experiment.possible_outcomes):
                return outcome
            raise ValueError(f"outcome index {outcome} out of range")
        if isinstance(outcome, str):
            if outcome in experiment.possible_outcomes:
                return experiment.possible_outcomes.index(outcome)
            if len(experiment.possible_outcomes) == 1:
                return 0
            raise ValueError(
                f"unknown outcome {outcome!r}; expected one of "
                f"{experiment.possible_outcomes!r}"
            )
        raise ValueError(f"unsupported outcome value {outcome!r}")

    def _classify(self, experiment: Experiment, outcome_index: int) -> Tuple[str, List[str], List[str], List[str]]:
        observed = experiment.possible_outcomes[outcome_index] if outcome_index < len(experiment.possible_outcomes) else str(outcome_index)
        predictors = [
            h.hypothesis_id
            for h in self.hypotheses
            if observed in (h.predicted_observations or [])
        ]
        supported: List[str] = []
        inconclusive: List[str] = []
        contradicted: List[str] = []
        if not predictors:
            contradicted = [h.hypothesis_id for h in self.hypotheses]
            return "contradiction", supported, contradicted, inconclusive
        if len(predictors) == 1:
            supported = predictors
            contradicted = [h.hypothesis_id for h in self.hypotheses if h.hypothesis_id not in predictors]
            return "support", supported, contradicted, inconclusive
        inconclusive = predictors
        contradicted = [h.hypothesis_id for h in self.hypotheses if h.hypothesis_id not in predictors]
        return "inconclusive", supported, contradicted, inconclusive

    def _update_hypotheses(self, experiment: Experiment, outcome_index: int, posterior_before: List[float], posterior_after: List[float]) -> List[HypothesisUpdate]:
        observed = experiment.possible_outcomes[outcome_index] if outcome_index < len(experiment.possible_outcomes) else str(outcome_index)
        updates: List[HypothesisUpdate] = []
        for index, hypothesis in enumerate(self.hypotheses):
            status_before = hypothesis.status
            if observed in (hypothesis.predicted_observations or []):
                if observed not in hypothesis.observed_symptoms:
                    hypothesis.observed_symptoms = list(hypothesis.observed_symptoms) + [observed]
            if index < len(posterior_before) and index < len(posterior_after):
                p_before = posterior_before[index]
                p_after = posterior_after[index]
            else:
                p_before = 0.0
                p_after = 0.0
            if p_after < 1e-9:
                hypothesis.status = "rejected"
            elif p_after >= self.confidence_threshold:
                hypothesis.status = "supported"
            else:
                hypothesis.status = "active"
            updates.append(
                HypothesisUpdate(
                    hypothesis_id=hypothesis.hypothesis_id,
                    posterior_before=p_before,
                    posterior_after=p_after,
                    status_before=status_before,
                    status_after=hypothesis.status,
                )
            )
        return updates

    def _select_next(self, remaining_budget: float) -> Tuple[Optional[Experiment], str]:
        remaining = [
            e for e in self._remaining()
            if e.cost <= remaining_budget + 1e-12
        ]
        if not remaining:
            return None, "no_eligible_experiments"
        known = []
        unknown_present = False
        for experiment in remaining:
            gain, _ = experiment_information_gain(experiment, self.posterior)
            if gain is None:
                unknown_present = True
            else:
                known.append((experiment, gain))
        if not known:
            return None, "insufficient_probability_information"
        best_experiment = None
        best_score = None
        for experiment, gain in known:
            cost = max(experiment.cost, 1e-6)
            score = gain / cost
            if best_score is None or score > best_score + 1e-12:
                best_score = score
                best_experiment = experiment
            elif (
                abs(score - best_score) <= 1e-12
                and experiment.cost < getattr(best_experiment, "cost", float("inf"))
            ):
                best_experiment = experiment
        gain, _ = experiment_information_gain(best_experiment, self.posterior)
        if gain is not None and gain <= self.min_gain:
            if gain == 0.0:
                return None, "zero_expected_information_gain"
        return best_experiment, ""

    def _sufficient(self) -> bool:
        if not self.posterior:
            return False
        top = max(self.posterior)
        if top >= self.confidence_threshold:
            return True
        active = [p for p in self.posterior if p > 1e-9]
        return len(active) <= 1

    def run(self, strategy: str = "adaptive") -> AdaptiveResult:
        result = AdaptiveResult(
            strategy=strategy,
            seed=self.seed,
            config=dict(self.config),
            remaining_budget=self.budget,
        )
        self._result = result
        remaining_budget = self.budget
        stopped_reason = ""
        while True:
            if self._sufficient():
                stopped_reason = "sufficient_evidence"
                break
            if self.max_steps is not None and len(result.steps) >= self.max_steps:
                stopped_reason = "maximum_experiment_count"
                break
            if remaining_budget <= 1e-12:
                stopped_reason = "budget_exhausted"
                break
            experiment, reason = self._select_next(remaining_budget)
            if experiment is None:
                stopped_reason = reason
                break
            posterior_before = list(self.posterior)
            try:
                outcome = self.executor(experiment)
            except Exception as exc:
                stopped_reason = "execution_error"
                result.failed_experiments.append(experiment.experiment_id)
                result.history.append({"error": str(exc), "experiment_id": experiment.experiment_id,
                                       "status": "failed"})
                break
            try:
                outcome_index = self._outcome_index(experiment, outcome)
            except ValueError as exc:
                stopped_reason = "invalid_observation"
                result.failed_experiments.append(experiment.experiment_id)
                result.history.append({"error": str(exc), "experiment_id": experiment.experiment_id,
                                       "status": "failed"})
                break
            observed = (
                experiment.possible_outcomes[outcome_index]
                if outcome_index < len(experiment.possible_outcomes)
                else str(outcome)
            )
            if experiment.outcome_likelihoods:
                try:
                    column = [row[outcome_index] for row in experiment.outcome_likelihoods]
                    posterior_after = list(posterior_update(self.posterior, column))
                except Exception:
                    stopped_reason = "invalid_likelihood_model"
                    break
            else:
                posterior_after = list(self.posterior)
            gain, _ = experiment_information_gain(experiment, posterior_before)
            self._sequence += 1
            classification, supported, contradicted, inconclusive = self._classify(experiment, outcome_index)
            status_before = {h.hypothesis_id: h.status for h in self.hypotheses}
            updates = self._update_hypotheses(experiment, outcome_index, posterior_before, posterior_after)
            self.posterior = posterior_after
            evidence_id = f"E-{self._sequence:04d}"
            predicted = {
                h.hypothesis_id: list(h.predicted_observations or [])
                for h in self.hypotheses
            }
            if classification == "support":
                reason_text = "Observed outcome was predicted by exactly one hypothesis."
            elif classification == "contradiction":
                reason_text = "Observed outcome was not predicted by any hypothesis."
            else:
                reason_text = "Observed outcome was predicted by multiple hypotheses."
            record = ExperimentEvidenceRecord(
                evidence_id=evidence_id,
                experiment_id=experiment.experiment_id,
                sequence=self._sequence,
                problem=self._problem_name(),
                hypotheses_before=[
                    {
                        "hypothesis_id": h.hypothesis_id,
                        "status": status_before.get(h.hypothesis_id, h.status),
                        "score": h.score,
                        "posterior": posterior_before[i] if i < len(posterior_before) else 0.0,
                    }
                    for i, h in enumerate(self.hypotheses)
                ],
                predicted_observations=predicted,
                observed_outcome=observed,
                outcome_index=outcome_index,
                classification=classification,
                supported_hypotheses=supported,
                contradicted_hypotheses=contradicted,
                inconclusive_hypotheses=inconclusive,
                hypothesis_updates=updates,
                posterior_before=posterior_before,
                posterior_after=posterior_after,
                source=self.source,
                executor=self.executor_name,
                safe=True,
                reason=reason_text,
                provenance={
                    "sequence": self._sequence,
                    "seed": self.seed,
                    "budget_before": remaining_budget,
                    "cost": experiment.cost,
                },
            )
            # Link evidence to hypotheses.
            for hypothesis in self.hypotheses:
                if hypothesis.hypothesis_id in supported:
                    if evidence_id not in hypothesis.supporting_evidence:
                        hypothesis.supporting_evidence = list(hypothesis.supporting_evidence) + [evidence_id]
                elif hypothesis.hypothesis_id in contradicted:
                    if evidence_id not in hypothesis.contradicting_evidence:
                        hypothesis.contradicting_evidence = list(hypothesis.contradicting_evidence) + [evidence_id]
            result.evidence_records.append(record)
            result.evidence_trace.append(evidence_id)
            step = AdaptiveStep(
                step=len(result.steps) + 1,
                experiment_id=experiment.experiment_id,
                outcome=observed,
                outcome_index=outcome_index,
                posterior_before=posterior_before,
                posterior_after=posterior_after,
                information_gain=gain,
                cost=experiment.cost,
                evidence_id=evidence_id,
            )
            result.steps.append(step)
            result.selected.append(experiment.experiment_id)
            result.total_cost += experiment.cost
            remaining_budget -= experiment.cost
            result.history.append(
                {
                    "step": step.step,
                    "experiment_id": step.experiment_id,
                    "outcome": step.outcome,
                    "classification": classification,
                    "evidence_id": evidence_id,
                    "posterior_before": step.posterior_before,
                    "posterior_after": step.posterior_after,
                    "information_gain": step.information_gain,
                }
            )
        result.remaining_budget = round(remaining_budget, 6)
        result.posterior = list(self.posterior)
        result.stopped_reason = stopped_reason
        result.abstained = stopped_reason in (
            "no_eligible_experiments",
            "insufficient_probability_information",
            "invalid_likelihood_model",
            "invalid_observation",
            "execution_error",
        ) and not result.steps
        for index, hypothesis in enumerate(self.hypotheses):
            p = self.posterior[index] if index < len(self.posterior) else 0.0
            if p < 1e-9:
                hypothesis.status = "rejected"
            elif p >= self.confidence_threshold:
                hypothesis.status = "supported"
            else:
                hypothesis.status = "active"
        return result


def run_adaptive_loop(*args, **kwargs) -> AdaptiveResult:
    return AdaptiveLoop(*args, **kwargs).run()


def _normalize_strategy(strategy: str) -> str:
    value = strategy.lower().replace("-", "_").replace(" ", "_")
    if value in ("random",):
        return "random"
    if value in ("fixed", "fixed_order", "scripted", "sequential"):
        return "fixed_order"
    if value in ("greedy", "greedy_information_gain", "greedy_gain"):
        return "greedy_information_gain"
    if value in ("cost_aware", "cost_aware_information_gain", "costaware"):
        return "cost_aware_information_gain"
    if value in ("adaptive", "adaptive_loop"):
        return "adaptive"
    return value


def run_non_adaptive_loop(
    strategy: str,
    hypotheses: Sequence[Hypothesis],
    experiments: Sequence[Experiment],
    budget: float,
    executor: Callable[[Experiment], Any],
    seed: int = 0,
    max_steps: Optional[int] = None,
    posterior: Optional[Sequence[float]] = None,
    problem: Optional[Any] = None,
    source: str = "non_adaptive_baseline",
    **kwargs,
) -> AdaptiveResult:
    """Run a fixed selection, then execute in that order."""
    strategy = _normalize_strategy(strategy)
    if strategy == "adaptive":
        return AdaptiveLoop(
            hypotheses, experiments, budget, executor=executor, seed=seed,
            max_steps=max_steps, posterior=posterior, problem=problem, source=source,
        ).run(strategy="adaptive")
    hypotheses = [h for h in hypotheses]
    experiments = [e for e in experiments]
    if posterior is None:
        scores = [max(h.score, 0.0) for h in hypotheses]
        total = sum(scores)
        posterior = [s / total if total > 0 else 1.0 / len(hypotheses) for s in scores] if total > 0 else [1.0 / len(hypotheses)] * len(hypotheses)
    posterior = [float(p) for p in posterior]
    selection = compare_selection_strategies(
        experiments,
        budget,
        [h.hypothesis_id for h in hypotheses],
        posterior=posterior,
        seed=seed,
        max_experiments=max_steps,
    )
    if strategy not in selection:
        raise ValueError(f"unknown strategy {strategy!r}")
    selected_ids = selection[strategy].get("selected", [])
    result = AdaptiveResult(strategy=strategy, seed=seed, config={"budget": budget, "max_steps": max_steps, "seed": seed})
    remaining_budget = budget
    loop = AdaptiveLoop(
        hypotheses, experiments, budget, executor=executor, seed=seed,
        max_steps=max_steps, posterior=posterior, problem=problem, source=source,
    )
    loop.posterior = list(posterior)
    loop._result = result
    for eid in selected_ids:
        if max_steps is not None and len(result.steps) >= max_steps:
            result.stopped_reason = "maximum_experiment_count"
            break
        experiment = next(e for e in experiments if e.experiment_id == eid)
        if experiment.cost > remaining_budget + 1e-12:
            result.stopped_reason = "budget_exhausted"
            break
        posterior_before = list(loop.posterior)
        outcome = executor(experiment)
        try:
            outcome_index = loop._outcome_index(experiment, outcome)
        except ValueError:
            result.stopped_reason = "invalid_observation"
            break
        observed = (
            experiment.possible_outcomes[outcome_index]
            if outcome_index < len(experiment.possible_outcomes)
            else str(outcome)
        )
        if experiment.outcome_likelihoods:
            try:
                column = [row[outcome_index] for row in experiment.outcome_likelihoods]
                posterior_after = list(posterior_update(loop.posterior, column))
            except Exception:
                result.stopped_reason = "invalid_likelihood_model"
                break
        else:
            posterior_after = list(loop.posterior)
        gain, _ = experiment_information_gain(experiment, posterior_before)
        loop._sequence += 1
        classification, supported, contradicted, inconclusive = loop._classify(experiment, outcome_index)
        status_before = {h.hypothesis_id: h.status for h in loop.hypotheses}
        updates = loop._update_hypotheses(experiment, outcome_index, posterior_before, posterior_after)
        loop.posterior = posterior_after
        evidence_id = f"E-{loop._sequence:04d}"
        predicted = {h.hypothesis_id: list(h.predicted_observations or []) for h in loop.hypotheses}
        if classification == "support":
            reason_text = "Observed outcome was predicted by exactly one hypothesis."
        elif classification == "contradiction":
            reason_text = "Observed outcome was not predicted by any hypothesis."
        else:
            reason_text = "Observed outcome was predicted by multiple hypotheses."
        record = ExperimentEvidenceRecord(
            evidence_id=evidence_id,
            experiment_id=experiment.experiment_id,
            sequence=loop._sequence,
            problem=loop._problem_name(),
            hypotheses_before=[
                {
                    "hypothesis_id": h.hypothesis_id,
                    "status": status_before.get(h.hypothesis_id, h.status),
                    "score": h.score,
                    "posterior": posterior_before[i] if i < len(posterior_before) else 0.0,
                }
                for i, h in enumerate(loop.hypotheses)
            ],
            predicted_observations=predicted,
            observed_outcome=observed,
            outcome_index=outcome_index,
            classification=classification,
            supported_hypotheses=supported,
            contradicted_hypotheses=contradicted,
            inconclusive_hypotheses=inconclusive,
            hypothesis_updates=updates,
            posterior_before=posterior_before,
            posterior_after=posterior_after,
            source=source,
            executor=getattr(executor, "__name__", type(executor).__name__),
            safe=True,
            reason=reason_text,
            provenance={
                "sequence": loop._sequence,
                "seed": seed,
                "budget_before": remaining_budget,
                "cost": experiment.cost,
                "strategy": strategy,
            },
        )
        for hypothesis in loop.hypotheses:
            if hypothesis.hypothesis_id in supported and evidence_id not in hypothesis.supporting_evidence:
                hypothesis.supporting_evidence = list(hypothesis.supporting_evidence) + [evidence_id]
            elif hypothesis.hypothesis_id in contradicted and evidence_id not in hypothesis.contradicting_evidence:
                hypothesis.contradicting_evidence = list(hypothesis.contradicting_evidence) + [evidence_id]
        result.evidence_records.append(record)
        result.evidence_trace.append(evidence_id)
        result.steps.append(
            AdaptiveStep(
                step=len(result.steps) + 1,
                experiment_id=experiment.experiment_id,
                outcome=observed,
                outcome_index=outcome_index,
                posterior_before=posterior_before,
                posterior_after=posterior_after,
                information_gain=gain,
                cost=experiment.cost,
                evidence_id=evidence_id,
            )
        )
        result.selected.append(experiment.experiment_id)
        result.total_cost += experiment.cost
        remaining_budget -= experiment.cost
        result.history.append(
            {
                "step": len(result.steps),
                "experiment_id": experiment.experiment_id,
                "outcome": observed,
                "classification": classification,
                "evidence_id": evidence_id,
            }
        )
    if not result.stopped_reason:
        unselected = [e for e in experiments if e.experiment_id not in result.selected]
        if unselected and any(e.cost <= remaining_budget + 1e-12 for e in unselected):
            result.stopped_reason = "no_eligible_experiments"
        else:
            result.stopped_reason = selection[strategy].get("stopped_reason", "completed_baseline")
    result.remaining_budget = round(remaining_budget, 6)
    result.posterior = list(loop.posterior)
    result.abstained = result.stopped_reason in (
        "no_eligible_experiments",
        "insufficient_probability_information",
        "invalid_likelihood_model",
        "invalid_observation",
    ) and not result.steps
    for index, hypothesis in enumerate(loop.hypotheses):
        p = loop.posterior[index] if index < len(loop.posterior) else 0.0
        if p < 1e-9:
            hypothesis.status = "rejected"
        elif p >= result.config.get("confidence_threshold", 0.95):
            hypothesis.status = "supported"
        else:
            hypothesis.status = "active"
    return result


# Compatibility aliases.
AdaptiveProblemSolver = AdaptiveLoop
adaptive_loop = run_adaptive_loop
EvidenceRecord = ExperimentEvidenceRecord
