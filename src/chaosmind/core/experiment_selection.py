"""Generic experiment selection for competing hypotheses.

The core algorithm is domain-independent. It operates on abstract experiments
and hypothesis weights. Domain adapters supply experiment costs, possible
outcomes and outcome likelihoods.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .diagnosis import Experiment, validate_outcome_likelihoods
from chaosmind.inference.eig import expected_information_gain


@dataclass
class SelectionPolicy:
    """Shared stopping policy for all selection strategies."""

    budget: float
    max_experiments: Optional[int] = None
    min_gain: float = 0.0


def _posterior(hypothesis_ids: List[str], posterior: Optional[List[float]]) -> List[float]:
    if posterior is not None and len(posterior) == len(hypothesis_ids):
        total = sum(posterior)
        if total > 0:
            return [p / total for p in posterior]
    n = len(hypothesis_ids)
    return [1.0 / n if n else 0.0 for _ in range(n)]


def _max_experiments(
    max_experiments: Optional[int], max_count: Optional[int]
) -> Optional[int]:
    if max_count is not None:
        return max_count
    return max_experiments


def experiment_information_gain(
    experiment: Experiment, posterior: List[float]
) -> Tuple[Optional[float], str]:
    """Return (gain, uncertainty_reason).

    ``None`` means the gain is unknown and must not be treated as zero.
    """
    if not experiment.outcome_likelihoods:
        return None, "unknown outcome model (ABSTAIN: no outcome likelihoods)"
    if len(experiment.outcome_likelihoods) != len(posterior):
        return None, "unknown outcome model (ABSTAIN: likelihood shape mismatch)"
    try:
        validate_outcome_likelihoods(experiment.outcome_likelihoods, len(posterior))
        gain = expected_information_gain(posterior, experiment.outcome_likelihoods)
    except Exception as exc:
        return None, f"invalid outcome model (ABSTAIN: {exc})"
    return float(gain), ""


def _affordable(experiments: List[Experiment], budget: float) -> List[Experiment]:
    return [e for e in experiments if e.cost <= budget + 1e-12]


def _result_base(strategy: str, selected, total_cost, remaining, stopped_reason):
    return {
        "strategy": strategy,
        "selected": selected,
        "total_cost": round(total_cost, 6),
        "remaining_budget": round(remaining, 6),
        "stopped_reason": stopped_reason,
    }


def random_selection(
    experiments: List[Experiment],
    budget: float,
    hypothesis_ids: List[str],
    seed: int = 0,
    posterior: Optional[List[float]] = None,
    max_experiments: Optional[int] = None,
    max_count: Optional[int] = None,
    policy: Optional[SelectionPolicy] = None,
) -> Dict[str, Any]:
    if policy is not None:
        budget = policy.budget
        max_experiments = policy.max_experiments
    max_experiments = _max_experiments(max_experiments, max_count)
    rng = random.Random(seed)
    pool = list(experiments)
    rng.shuffle(pool)
    selected: List[str] = []
    total_cost = 0.0
    remaining = budget
    stopped_reason = "no_eligible_experiments"
    progress = True
    while progress:
        progress = False
        if max_experiments is not None and len(selected) >= max_experiments:
            stopped_reason = "maximum_experiment_count"
            break
        chosen = None
        for exp in pool:
            if exp.experiment_id in selected:
                continue
            if exp.cost <= remaining + 1e-12:
                chosen = exp
                break
        if chosen is not None:
            selected.append(chosen.experiment_id)
            total_cost += chosen.cost
            remaining -= chosen.cost
            progress = True
            continue
        # No affordable experiment in this pass.
        unselected = [e for e in experiments if e.experiment_id not in selected]
        if unselected and any(e.cost <= budget + 1e-12 for e in unselected):
            stopped_reason = "budget_exhausted"
        else:
            stopped_reason = "no_eligible_experiments"
        break
    if max_experiments is not None and len(selected) >= max_experiments:
        stopped_reason = "maximum_experiment_count"
    return _result_base("random", selected, total_cost, remaining, stopped_reason)


def fixed_order_selection(
    experiments: List[Experiment],
    budget: float,
    hypothesis_ids: List[str],
    posterior: Optional[List[float]] = None,
    max_experiments: Optional[int] = None,
    max_count: Optional[int] = None,
    policy: Optional[SelectionPolicy] = None,
) -> Dict[str, Any]:
    if policy is not None:
        budget = policy.budget
        max_experiments = policy.max_experiments
    max_experiments = _max_experiments(max_experiments, max_count)
    selected: List[str] = []
    total_cost = 0.0
    remaining = budget
    stopped_reason = "no_eligible_experiments"
    for exp in experiments:
        if max_experiments is not None and len(selected) >= max_experiments:
            stopped_reason = "maximum_experiment_count"
            break
        if exp.cost <= remaining + 1e-12:
            selected.append(exp.experiment_id)
            total_cost += exp.cost
            remaining -= exp.cost
        else:
            unselected = [e for e in experiments if e.experiment_id not in selected and e.experiment_id != exp.experiment_id]
            if any(e.cost <= remaining + 1e-12 for e in [exp] + unselected):
                # A later, cheaper experiment may still fit; continue scanning.
                continue
            stopped_reason = "budget_exhausted"
            break
    if max_experiments is not None and len(selected) >= max_experiments:
        stopped_reason = "maximum_experiment_count"
    unselected = [e for e in experiments if e.experiment_id not in selected]
    if unselected and not any(e.cost <= remaining + 1e-12 for e in unselected) and any(
        e.cost <= budget + 1e-12 for e in unselected
    ):
        stopped_reason = "budget_exhausted"
    if not unselected:
        stopped_reason = "no_eligible_experiments"
    return _result_base("fixed_order", selected, total_cost, remaining, stopped_reason)


def greedy_information_gain_selection(
    experiments: List[Experiment],
    budget: float,
    hypothesis_ids: List[str],
    posterior: Optional[List[float]] = None,
    seed: int = 0,
    max_experiments: Optional[int] = None,
    max_count: Optional[int] = None,
    policy: Optional[SelectionPolicy] = None,
) -> Dict[str, Any]:
    if policy is not None:
        budget = policy.budget
        max_experiments = policy.max_experiments
    max_experiments = _max_experiments(max_experiments, max_count)
    post = _posterior(hypothesis_ids, posterior)
    selected: List[str] = []
    total_cost = 0.0
    remaining = budget
    remaining_exps = [e for e in experiments]
    stopped_reason = "no_eligible_experiments"
    known_gain_seen = False
    while True:
        if max_experiments is not None and len(selected) >= max_experiments:
            stopped_reason = "maximum_experiment_count"
            break
        affordable = [e for e in remaining_exps if e.cost <= remaining + 1e-12]
        if not affordable:
            if remaining_exps and any(e.cost > remaining + 1e-12 for e in remaining_exps):
                stopped_reason = "budget_exhausted"
            else:
                stopped_reason = "no_eligible_experiments"
            break
        best = None
        best_gain: Optional[float] = None
        unknown_present = False
        for exp in affordable:
            gain, _ = experiment_information_gain(exp, post)
            if gain is None:
                unknown_present = True
                continue
            known_gain_seen = True
            if best_gain is None or gain > best_gain + 1e-12:
                best_gain = gain
                best = exp
        if best is None:
            if unknown_present:
                stopped_reason = "insufficient_probability_information"
            else:
                stopped_reason = "no_eligible_experiments"
            break
        if best_gain is not None and best_gain <= 0.0:
            stopped_reason = "zero_expected_information_gain"
            break
        selected.append(best.experiment_id)
        total_cost += best.cost
        remaining -= best.cost
        remaining_exps = [e for e in remaining_exps if e.experiment_id != best.experiment_id]
    result = _result_base(
        "greedy_information_gain", selected, total_cost, remaining, stopped_reason
    )
    gains = []
    for sid in selected:
        gain, _ = experiment_information_gain(
            next(e for e in experiments if e.experiment_id == sid), post
        )
        if gain is not None:
            gains.append(gain)
    result["information_gain"] = round(sum(gains), 6) if gains else 0.0
    result["unknown_gain_count"] = sum(
        1
        for e in experiments
        if experiment_information_gain(e, post)[0] is None
    )
    return result


def cost_aware_information_gain_selection(
    experiments: List[Experiment],
    budget: float,
    hypothesis_ids: List[str],
    posterior: Optional[List[float]] = None,
    seed: int = 0,
    max_experiments: Optional[int] = None,
    max_count: Optional[int] = None,
    policy: Optional[SelectionPolicy] = None,
) -> Dict[str, Any]:
    if policy is not None:
        budget = policy.budget
        max_experiments = policy.max_experiments
    max_experiments = _max_experiments(max_experiments, max_count)
    post = _posterior(hypothesis_ids, posterior)
    selected: List[str] = []
    total_cost = 0.0
    remaining = budget
    remaining_exps = [e for e in experiments]
    stopped_reason = "no_eligible_experiments"
    while True:
        if max_experiments is not None and len(selected) >= max_experiments:
            stopped_reason = "maximum_experiment_count"
            break
        affordable = [e for e in remaining_exps if e.cost <= remaining + 1e-12]
        if not affordable:
            if remaining_exps and any(e.cost > remaining + 1e-12 for e in remaining_exps):
                stopped_reason = "budget_exhausted"
            else:
                stopped_reason = "no_eligible_experiments"
            break
        best = None
        best_score = None
        unknown_present = False
        for exp in affordable:
            gain, _ = experiment_information_gain(exp, post)
            if gain is None:
                unknown_present = True
                continue
            cost = max(exp.cost, 1e-6)
            score = gain / cost
            if best_score is None or score > best_score + 1e-12:
                best_score = score
                best = exp
        if best is None:
            if unknown_present:
                stopped_reason = "insufficient_probability_information"
            else:
                stopped_reason = "no_eligible_experiments"
            break
        gain, _ = experiment_information_gain(best, post)
        if gain is not None and gain <= 0.0:
            stopped_reason = "zero_expected_information_gain"
            break
        selected.append(best.experiment_id)
        total_cost += best.cost
        remaining -= best.cost
        remaining_exps = [e for e in remaining_exps if e.experiment_id != best.experiment_id]
    gains = []
    for sid in selected:
        gain, _ = experiment_information_gain(
            next(e for e in experiments if e.experiment_id == sid), post
        )
        if gain is not None:
            gains.append(gain)
    result = _result_base(
        "cost_aware_information_gain", selected, total_cost, remaining, stopped_reason
    )
    result["information_gain"] = round(sum(gains), 6) if gains else 0.0
    result["unknown_gain_count"] = sum(
        1 for e in experiments if experiment_information_gain(e, post)[0] is None
    )
    return result


def compare_selection_strategies(
    experiments: List[Experiment],
    budget: float,
    hypothesis_ids: List[str],
    posterior: Optional[List[float]] = None,
    seed: int = 0,
    max_experiments: Optional[int] = None,
    max_count: Optional[int] = None,
    policy: Optional[SelectionPolicy] = None,
) -> Dict[str, Any]:
    if policy is not None:
        budget = policy.budget
        max_experiments = policy.max_experiments
    max_experiments = _max_experiments(max_experiments, max_count)
    return {
        "random": random_selection(
            experiments, budget, hypothesis_ids, seed=seed, posterior=posterior,
            max_experiments=max_experiments, policy=policy,
        ),
        "fixed_order": fixed_order_selection(
            experiments, budget, hypothesis_ids, posterior=posterior,
            max_experiments=max_experiments, policy=policy,
        ),
        "greedy_information_gain": greedy_information_gain_selection(
            experiments, budget, hypothesis_ids, posterior=posterior, seed=seed,
            max_experiments=max_experiments, policy=policy,
        ),
        "cost_aware_information_gain": cost_aware_information_gain_selection(
            experiments, budget, hypothesis_ids, posterior=posterior, seed=seed,
            max_experiments=max_experiments, policy=policy,
        ),
    }
