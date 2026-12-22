"""Experiment planning.

Selects which candidates to evaluate, accounting for evaluation cost and a
budget. Supports baseline strategies: random, grid, all.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class ExperimentPlan:
    candidate_ids: List[str]
    strategy: str = "all"
    cost_budget: float = float("inf")
    estimated_cost: float = 0.0
    notes: List[str] = field(default_factory=list)


def plan_experiments(candidate_ids: List[str],
                     cost_per_eval: float = 1.0,
                     budget: float = float("inf"),
                     strategy: str = "all",
                     baseline: str | None = None) -> ExperimentPlan:
    """Plan which candidates to evaluate.

    ``strategy``: ``all`` evaluates every candidate; ``random_k`` evaluates a
    random subset; ``first_k`` evaluates the first k within budget.
    """
    notes: List[str] = []
    if baseline:
        notes.append(f"baseline strategy: {baseline}")
    if strategy == "all":
        selected = list(candidate_ids)
    elif strategy.startswith("first_k:"):
        k = int(strategy.split(":", 1)[1])
        selected = list(candidate_ids[:k])
    elif strategy.startswith("random_k:"):
        import random
        k = int(strategy.split(":", 1)[1])
        rng = random.Random(0)
        pool = list(candidate_ids)
        rng.shuffle(pool)
        selected = pool[:k]
    else:
        selected = list(candidate_ids)

    # Apply budget cap
    max_n = int(budget // cost_per_eval) if cost_per_eval > 0 else len(selected)
    if len(selected) > max_n:
        selected = selected[:max_n]
        notes.append(f"trimmed to {max_n} by budget")

    return ExperimentPlan(
        candidate_ids=selected,
        strategy=strategy,
        cost_budget=budget,
        estimated_cost=len(selected) * cost_per_eval,
        notes=notes,
    )