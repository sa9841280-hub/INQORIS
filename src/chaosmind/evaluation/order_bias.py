"""Phase 1.1 follow-up: does the declared experiment order help the scripted baseline?

This module is **exploratory**. It is not part of the pre-registered Phase 1
comparison and it cannot change that result. It reruns four policies on the
same tasks and budgets:

* ``scripted`` — the original declared order;
* ``scripted_shuffled`` — a reproducible random permutation of that order;
* ``eig_cost_aware`` — the information-guided selector;
* ``random`` — the floor.

The analysis answers three questions:

1. Does the declared order beat a random order?
2. Does the cost-aware selector still beat a *shuffled* scripted baseline?
3. Is the difference driven by a few tasks, or by one task family?

It also inspects the generator for a construction asymmetry: when the outcome
capacity is too small, the generator widens the *earliest* experiments first.
If early experiments are more informative, a fixed declared order gains an
advantage that has nothing to do with good selection.

No policy is tuned on these results. The settings are those of Phase 1.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from chaosmind.benchmark.generator import (
    BENCHMARK_SEED,
    DEFAULT_BUDGET_LEVELS,
    DEFAULT_DELTA,
    build_benchmark,
    task_cost_summary,
)
from chaosmind.benchmark.task import Task
from chaosmind.evaluation.benchmark_runner import (
    BenchmarkResult,
    BenchmarkSpec,
    run_benchmark,
    write_results,
)
from chaosmind.evaluation.metrics import RunRecord
from chaosmind.evaluation.stats import bootstrap_ci, mean, stdev
from chaosmind.inference.eig import expected_information_gain

POLICY_SET: tuple[str, ...] = ("scripted", "scripted_shuffled", "eig_cost_aware", "random")
"""The four policies of the follow-up. The other Phase 1 policies are not rerun."""

PAIR_SET: tuple[tuple[str, str], ...] = (
    ("scripted", "scripted_shuffled"),
    ("eig_cost_aware", "scripted_shuffled"),
    ("eig_cost_aware", "scripted"),
    ("scripted_shuffled", "random"),
)

METRIC_FUNCS: dict[str, tuple[Callable[[RunRecord], float], bool]] = {
    "bcct": (lambda record: bcct(record), False),
    "accuracy": (lambda record: 1.0 if record.correct else 0.0, True),
    "solution_accuracy": (lambda record: 1.0 if record.solution_correct else 0.0, True),
    "resolved": (lambda record: 1.0 if record.n_to_true_delta is not None else 0.0, True),
    "n_experiments": (lambda record: float(record.n_experiments), False),
}
"""Metric name to (per-run value, higher_is_better)."""


def bcct(record: RunRecord) -> float:
    """Budget-censored cost to threshold, the Phase 1 primary metric.

    A run that never reached the threshold on the truth is charged the full
    budget. Errors are charged the budget too, as in Phase 1.
    """
    if record.error:
        return record.budget
    if record.cost_to_true_delta is None:
        return record.budget
    return float(record.cost_to_true_delta)


def _per_task(records: Sequence[RunRecord], metric: Callable[[RunRecord], float]) -> dict[str, float]:
    buckets: dict[str, list[float]] = {}
    for record in records:
        if record.error:
            continue
        buckets.setdefault(record.task_id, []).append(metric(record))
    return {task_id: mean(values) for task_id, values in buckets.items()}


def _subset(
    records: Iterable[RunRecord], split: str, level: str, policy: str
) -> list[RunRecord]:
    return [
        record
        for record in records
        if record.split == split
        and record.budget_level == level
        and record.policy == policy
        and not record.error
    ]


def _cell(records: Sequence[RunRecord], split: str, level: str, policy: str) -> dict[str, Any] | None:
    rows = [r for r in records if r.split == split and r.budget_level == level and r.policy == policy]
    if not rows:
        return None
    valid = [r for r in rows if not r.error]
    if not valid:
        return {"split": split, "budget_level": level, "policy": policy, "n_runs": len(rows), "n_errors": len(rows)}
    bcct_values = list(_per_task(valid, bcct).values())
    point, lower, upper = bootstrap_ci(bcct_values)
    resolved = mean([1.0 if r.n_to_true_delta is not None else 0.0 for r in valid])
    return {
        "split": split,
        "budget_level": level,
        "policy": policy,
        "n_runs": len(rows),
        "n_errors": len(rows) - len(valid),
        "n_tasks": len(bcct_values),
        "bcct_mean": point,
        "bcct_ci_lower": lower,
        "bcct_ci_upper": upper,
        "bcct_stdev_tasks": stdev(bcct_values),
        "accuracy": mean([1.0 if r.correct else 0.0 for r in valid]),
        "solution_accuracy": mean([1.0 if r.solution_correct else 0.0 for r in valid]),
        "resolved_rate": resolved,
        "n_experiments_mean": mean([float(r.n_experiments) for r in valid]),
        "cost_spent_mean": mean([r.total_experiment_cost for r in valid]),
        "selection_ms_mean": 1000.0 * mean([r.selection_seconds for r in valid]),
        "selection_ms_total": 1000.0 * math.fsum(r.selection_seconds for r in valid),
    }


def _compare(
    records: Sequence[RunRecord],
    split: str,
    level: str,
    first: str,
    second: str,
    metric_name: str,
) -> dict[str, Any] | None:
    """Paired task-level comparison. Positive ``mean_diff`` means ``first`` is better."""
    metric, higher_is_better = METRIC_FUNCS[metric_name]
    a = _per_task(_subset(records, split, level, first), metric)
    b = _per_task(_subset(records, split, level, second), metric)
    shared = sorted(set(a) & set(b))
    if len(shared) < 2:
        return None
    diffs = [a[t] - b[t] if higher_is_better else b[t] - a[t] for t in shared]
    point, lower, upper = bootstrap_ci(diffs)
    wins = sum(1 for value in diffs if value > 0.0)
    losses = sum(1 for value in diffs if value < 0.0)
    return {
        "split": split,
        "budget_level": level,
        "policy": first,
        "comparison": second,
        "metric": metric_name,
        "higher_is_better": higher_is_better,
        "mean_diff": point,
        "ci_lower": lower,
        "ci_upper": upper,
        "n_tasks": len(shared),
        "wins": wins,
        "losses": losses,
        "ties": len(shared) - wins - losses,
        "win_rate": wins / len(shared),
        "ci_excludes_zero": bool(lower > 0.0 or upper < 0.0),
        "per_task_diff": {task: diff for task, diff in zip(shared, diffs)},
    }


def _family_table(records: Sequence[RunRecord], splits: Sequence[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    families = sorted({record.family for record in records})
    for split in splits:
        for family in families:
            for policy in POLICY_SET:
                values = [
                    bcct(record)
                    for record in records
                    if record.split == split
                    and record.family == family
                    and record.policy == policy
                    and not record.error
                ]
                if not values:
                    continue
                accuracy = mean(
                    [
                        1.0 if record.correct else 0.0
                        for record in records
                        if record.split == split
                        and record.family == family
                        and record.policy == policy
                        and not record.error
                    ]
                )
                rows.append(
                    {
                        "split": split,
                        "family": family,
                        "policy": policy,
                        "n_runs": len(values),
                        "bcct_mean": mean(values),
                        "accuracy": accuracy,
                    }
                )
    return rows


def _family_differences(records: Sequence[RunRecord], split: str, level: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    families = sorted({record.family for record in records})
    for family in families:
        scoped = [
            record
            for record in records
            if record.family == family and record.budget_level == level and record.split == split
        ]
        scripted = _per_task([r for r in scoped if r.policy == "scripted"], bcct)
        shuffled = _per_task([r for r in scoped if r.policy == "scripted_shuffled"], bcct)
        aware = _per_task([r for r in scoped if r.policy == "eig_cost_aware"], bcct)
        shared = sorted(set(scripted) & set(shuffled) & set(aware))
        if not shared:
            continue
        rows.append(
            {
                "split": split,
                "budget_level": level,
                "family": family,
                "n_tasks": len(shared),
                "scripted_bcct": mean([scripted[t] for t in shared]),
                "scripted_shuffled_bcct": mean([shuffled[t] for t in shared]),
                "eig_cost_aware_bcct": mean([aware[t] for t in shared]),
                "declared_order_advantage": mean([shuffled[t] - scripted[t] for t in shared]),
                "eig_over_shuffled_advantage": mean([shuffled[t] - aware[t] for t in shared]),
            }
        )
    return rows


def _influence(comparison: dict[str, Any]) -> dict[str, Any]:
    """How much does one task move the paired mean difference?"""
    diffs = comparison["per_task_diff"]
    tasks = sorted(diffs)
    n = len(tasks)
    full = mean([diffs[t] for t in tasks])
    leave_one_out = {}
    for task in tasks:
        rest = [diffs[t] for t in tasks if t != task]
        leave_one_out[task] = mean(rest)
    values = list(leave_one_out.values())
    top = max(tasks, key=lambda task: abs(full - leave_one_out[task]))
    return {
        "n_tasks": n,
        "full_mean_diff": full,
        "leave_one_out_min": min(values),
        "leave_one_out_max": max(values),
        "most_influential_task": top,
        "most_influential_shift": full - leave_one_out[top],
        "tasks_with_positive_diff": sum(1 for d in diffs.values() if d > 0.0),
        "largest_task_diff": max(diffs.values()),
        "smallest_task_diff": min(diffs.values()),
    }


def _construction_check(tasks: Sequence[Task]) -> dict[str, Any]:
    """Measure whether earlier declared positions are more informative.

    The generator widens outcome capacity starting at experiment 0, and the
    truth's signature is the mixed-radix code of the hypothesis index. Both can
    make low-numbered experiments more discriminating. This check measures the
    effect instead of assuming it away.
    """
    by_position: dict[int, dict[str, list[float]]] = {}
    first_vs_rest: list[float] = []
    first_vs_second: list[float] = []
    for task in tasks:
        view = task.view
        gains = []
        for e_index, experiment in enumerate(view.experiments):
            columns = [view.likelihood.row(h_index, e_index) for h_index in range(len(view.hypotheses))]
            gain = expected_information_gain(tuple(view.prior), columns)
            gains.append(gain)
            bucket = by_position.setdefault(
                e_index, {"outcomes": [], "eig": [], "cost": [], "fix_success": []}
            )
            bucket["outcomes"].append(float(len(experiment.outcomes)))
            bucket["eig"].append(gain)
            bucket["cost"].append(experiment.cost)
            bucket["fix_success"].append(mean(list(experiment.fix_success)))
        if len(gains) >= 2:
            first_vs_second.append(gains[0] - gains[1])
        if len(gains) > 1:
            first_vs_rest.append(gains[0] - mean(gains[1:]))

    positions = []
    for position in sorted(by_position):
        bucket = by_position[position]
        positions.append(
            {
                "position": position,
                "n_tasks": len(bucket["eig"]),
                "mean_outcomes": mean(bucket["outcomes"]),
                "mean_prior_eig": mean(bucket["eig"]),
                "mean_cost": mean(bucket["cost"]),
                "mean_fix_success": mean(bucket["fix_success"]),
            }
        )

    return {
        "n_tasks": len(tasks),
        "by_position": positions,
        "tasks_with_first_more_informative_than_second": sum(1 for d in first_vs_second if d > 1e-12),
        "tasks_with_first_more_informative_than_rest": sum(1 for d in first_vs_rest if d > 1e-12),
        "n_tasks_compared": len(first_vs_rest),
        "mean_first_minus_rest_eig": mean(first_vs_rest) if first_vs_rest else None,
        "mean_first_minus_second_eig": mean(first_vs_second) if first_vs_second else None,
        "cost_vs_position_note": (
            "Costs are log-normal and independent of position; the fixed order is "
            "therefore not cheap-first."
        ),
    }


def build_analysis(
    result: BenchmarkResult,
    tasks: Sequence[Task],
    splits: Sequence[str],
    levels: Sequence[str],
) -> dict[str, Any]:
    records = result.records
    cells = [
        cell
        for split in splits
        for level in levels
        for policy in POLICY_SET
        if (cell := _cell(records, split, level, policy)) is not None
    ]
    comparisons = [
        comparison
        for split in splits
        for level in levels
        for first, second in PAIR_SET
        for metric_name in METRIC_FUNCS
        if (comparison := _compare(records, split, level, first, second, metric_name)) is not None
    ]
    primary = {
        "scripted_vs_shuffled": [
            comparison
            for comparison in comparisons
            if comparison["policy"] == "scripted"
            and comparison["comparison"] == "scripted_shuffled"
            and comparison["metric"] == "bcct"
        ],
        "eig_vs_shuffled": [
            comparison
            for comparison in comparisons
            if comparison["policy"] == "eig_cost_aware"
            and comparison["comparison"] == "scripted_shuffled"
            and comparison["metric"] == "bcct"
        ],
    }
    influence = {
        f"{comparison['split']}/{comparison['budget_level']}/{comparison['policy']}_vs_{comparison['comparison']}": _influence(
            comparison
        )
        for comparison in comparisons
        if comparison["metric"] == "bcct"
    }
    return {
        "meta": {
            "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "run_id": result.run_id,
            "duration_seconds": round(result.duration_seconds, 3),
            "policies": list(POLICY_SET),
            "splits": list(splits),
            "budget_levels": list(levels),
            "replicates": result.spec.replicates,
            "delta": result.spec.delta,
            "master_seed": result.spec.master_seed,
            "n_runs": len(records),
            "n_errors": sum(1 for record in records if record.error),
            "status": "exploratory follow-up, not a confirmatory result",
            "statistics": (
                "percentile bootstrap over tasks, 10000 resamples, paired by task, 95%; "
                "positive mean_diff means the first policy is better"
            ),
        },
        "cells": cells,
        "comparisons": comparisons,
        "primary": primary,
        "family_differences": [
            row for split in splits for row in _family_differences(records, split, "medium")
        ],
        "family_cells": _family_table(records, splits),
        "influence": influence,
        "construction": _construction_check(tasks),
        "task_costs": {
            task.task_id: task_cost_summary(task) for task in tasks
        },
    }


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        if value != value:
            return "—"
        return f"{value:.{digits}f}"
    return str(value)


def _interval(row: dict[str, Any]) -> str:
    return f"[{_fmt(row.get('ci_lower'))}, {_fmt(row.get('ci_upper'))}]"


def render_study_report(analysis: dict[str, Any]) -> str:
    meta = analysis["meta"]
    lines = [
        "# Phase 1.1 — order-bias follow-up",
        "",
        "**Exploratory. Not a confirmatory result.** Generated from `analysis.json`; do not edit by hand.",
        "",
        f"- Run id: `{meta['run_id']}`",
        f"- Runs: {meta['n_runs']}, errors: {meta['n_errors']}, replicates: {meta['replicates']}",
        f"- Policies: {', '.join(meta['policies'])}",
        f"- Statistic: {meta['statistics']}",
        "",
        "## BCCT by policy",
        "",
        "| split | budget | policy | tasks | BCCT | 95% CI | accuracy | resolved | experiments | selection ms |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for cell in analysis["cells"]:
        lines.append(
            "| {split} | {budget_level} | {policy} | {n_tasks} | {bcct} | {ci} | {acc} | {res} | {exp} | {ms} |".format(
                split=cell["split"],
                budget_level=cell["budget_level"],
                policy=cell["policy"],
                n_tasks=cell["n_tasks"],
                bcct=_fmt(cell["bcct_mean"]),
                ci=f"[{_fmt(cell['bcct_ci_lower'])}, {_fmt(cell['bcct_ci_upper'])}]",
                acc=_fmt(cell["accuracy"]),
                res=_fmt(cell["resolved_rate"]),
                exp=_fmt(cell["n_experiments_mean"]),
                ms=_fmt(cell["selection_ms_mean"]),
            )
        )

    lines.extend(
        [
            "",
            "## Paired BCCT differences",
            "",
            "Positive means the first policy spent less. Task-level paired bootstrap, 95%.",
            "",
            "| split | budget | comparison | mean diff | 95% CI | task wins | excludes 0 |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for comparison in analysis["comparisons"]:
        if comparison["metric"] != "bcct":
            continue
        lines.append(
            f"| {comparison['split']} | {comparison['budget_level']} | "
            f"{comparison['policy']} vs {comparison['comparison']} | "
            f"{_fmt(comparison['mean_diff'])} | {_interval(comparison)} | "
            f"{comparison['wins']}/{comparison['n_tasks']} | {_fmt(comparison['ci_excludes_zero'])} |"
        )

    lines.extend(
        [
            "",
            "## Per-family differences at the medium budget",
            "",
            "| split | family | tasks | scripted | shuffled | cost-aware | declared-order advantage | cost-aware over shuffled |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    for row in analysis["family_differences"]:
        lines.append(
            "| {split} | {family} | {n} | {s} | {sh} | {a} | {d1} | {d2} |".format(
                split=row["split"],
                family=row["family"],
                n=row["n_tasks"],
                s=_fmt(row["scripted_bcct"]),
                sh=_fmt(row["scripted_shuffled_bcct"]),
                a=_fmt(row["eig_cost_aware_bcct"]),
                d1=_fmt(row["declared_order_advantage"]),
                d2=_fmt(row["eig_over_shuffled_advantage"]),
            )
        )

    construction = analysis["construction"]
    lines.extend(
        [
            "",
            "## Generator construction check",
            "",
            f"- Tasks inspected: {construction['n_tasks']}",
            f"- Tasks where experiment 0 is more informative than experiment 1: "
            f"{construction['tasks_with_first_more_informative_than_second']}",
            f"- Tasks where experiment 0 is more informative than the rest: "
            f"{construction['tasks_with_first_more_informative_than_rest']} "
            f"of {construction['n_tasks_compared']}",
            f"- Mean prior EIG, experiment 0 minus the rest: "
            f"{_fmt(construction['mean_first_minus_rest_eig'])} nats",
            "",
            "| position | tasks | mean outcomes | mean prior EIG (nats) | mean cost | mean fix success |",
            "|---|---|---|---|---|---|",
        ]
    )
    for row in construction["by_position"]:
        lines.append(
            f"| {row['position']} | {row['n_tasks']} | {_fmt(row['mean_outcomes'])} | "
            f"{_fmt(row['mean_prior_eig'])} | {_fmt(row['mean_cost'])} | {_fmt(row['mean_fix_success'])} |"
        )
    lines.extend(
        [
            "",
            "## Influence of single tasks",
            "",
            "Leave-one-task-out mean of the paired BCCT difference.",
            "",
            "| comparison | tasks | full mean | leave-one-out range | most influential task | shift |",
            "|---|---|---|---|---|---|",
        ]
    )
    for name, row in analysis["influence"].items():
        lines.append(
            f"| {name} | {row['n_tasks']} | {_fmt(row['full_mean_diff'])} | "
            f"[{_fmt(row['leave_one_out_min'])}, {_fmt(row['leave_one_out_max'])}] | "
            f"{row['most_influential_task']} | {_fmt(row['most_influential_shift'])} |"
        )
    return "\n".join(lines)


def run_order_bias_study(
    outdir: Path | None = None,
    run_id: str | None = None,
    splits: Sequence[str] = ("dev", "eval"),
    budget_levels: Sequence[str] = ("low", "medium", "high"),
    replicates: int = 30,
    delta: float = DEFAULT_DELTA,
    master_seed: int = BENCHMARK_SEED,
    progress: Any = None,
) -> tuple[BenchmarkResult, dict[str, Any]]:
    """Run the four-policy follow-up study and optionally write it to disk."""
    spec = BenchmarkSpec(
        splits=tuple(splits),
        policies=POLICY_SET,
        budget_levels=tuple(budget_levels),
        replicates=replicates,
        delta=delta,
        master_seed=master_seed,
    )
    identifier = run_id or time.strftime("order-bias-%Y%m%dT%H%M%SZ", time.gmtime())
    result = run_benchmark(spec, outdir=None, run_id=identifier, progress=progress)
    benchmark = build_benchmark(master_seed)
    tasks = [task for split in spec.splits for task in benchmark[split]]
    analysis = build_analysis(result, tasks, spec.splits, spec.budget_levels)
    if outdir is not None:
        destination = Path(outdir)
        destination.mkdir(parents=True, exist_ok=True)
        write_results(result, destination)
        (destination / "analysis.json").write_text(
            json.dumps(_json_safe(analysis), indent=2, sort_keys=True), encoding="utf-8"
        )
        (destination / "order_bias.md").write_text(
            render_study_report(analysis), encoding="utf-8"
        )
        manifest_path = destination / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"] = ["runs.csv", "summary.json", "manifest.json", "analysis.json", "order_bias.md"]
        manifest["status"] = "exploratory follow-up to Phase 1; not a confirmatory result"
        manifest["rerun_command"] = (
            "python -m inqoris order-bias "
            f"--splits {','.join(spec.splits)} --budgets {','.join(spec.budget_levels)} "
            f"--replicates {spec.replicates}"
        )
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return result, analysis


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        return value
    return value


def budget_scale_note() -> dict[str, float]:
    """Expose the Phase 1 budget fractions so the follow-up cannot drift from them."""
    return dict(DEFAULT_BUDGET_LEVELS)
