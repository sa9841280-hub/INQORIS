"""Run the full benchmark, aggregate the results and write them to disk.

Primary metric
--------------
``BCCT`` — budget-censored cost to threshold. For each run:

* if the posterior mass on the true explanation reaches ``delta``, BCCT is the
  experiment cost spent up to that step;
* otherwise BCCT is the full budget, because the run spent its budget and still
  did not resolve the task.

Lower is better. The metric is deliberately conservative: failing to resolve is
charged as a total loss, so a policy cannot look good by stopping early with a
wrong answer. The resolved rate is also reported separately, because BCCT alone
hides whether a policy resolved most tasks cheaply or a few tasks very cheaply.

Secondary metrics are the number of experiments, the final diagnosis accuracy,
the solution (action) accuracy, the selection overhead, and the calibration of
predicted against realised information.
"""

from __future__ import annotations

import csv
import json
import math
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable, Sequence

from chaosmind.benchmark.generator import (
    BENCHMARK_SEED,
    DEFAULT_BUDGET_LEVELS,
    DEFAULT_DELTA,
    budget_for,
    build_benchmark,
    task_cost_summary,
)
from chaosmind.benchmark.task import Task
from chaosmind.evaluation.metrics import CSV_COLUMNS, RunRecord, failed_record, record_from_episode
from chaosmind.evaluation.stats import bootstrap_ci, mean, paired_bootstrap_diff
from chaosmind.experiments.runner import DEFAULT_MAX_STEPS, run_episode
from chaosmind.policies import (
    EXPLORATORY_POLICIES,
    PREREGISTERED_POLICIES,
    build_policy,
)
from chaosmind.reproducibility.seeding import (
    config_fingerprint,
    derive_seed,
    environment_fingerprint,
)

ALL_POLICIES = PREREGISTERED_POLICIES + EXPLORATORY_POLICIES
BASELINES = ("random", "scripted", "greedy_fix")


@dataclass(frozen=True, slots=True)
class BenchmarkSpec:
    splits: tuple[str, ...] = ("dev", "eval")
    policies: tuple[str, ...] = ALL_POLICIES
    budget_levels: tuple[str, ...] = ("low", "medium", "high")
    replicates: int = 20
    delta: float = DEFAULT_DELTA
    master_seed: int = BENCHMARK_SEED
    max_steps: int = DEFAULT_MAX_STEPS

    def as_dict(self) -> dict[str, Any]:
        return {
            "splits": list(self.splits),
            "policies": list(self.policies),
            "budget_levels": list(self.budget_levels),
            "replicates": self.replicates,
            "delta": self.delta,
            "master_seed": self.master_seed,
            "max_steps": self.max_steps,
            "budget_scales": dict(DEFAULT_BUDGET_LEVELS),
        }

    def validate(self) -> None:
        known_splits = {"dev", "eval"}
        unknown = set(self.splits) - known_splits
        if unknown:
            raise ValueError(f"unknown splits: {sorted(unknown)}")
        if not set(self.budget_levels) <= set(DEFAULT_BUDGET_LEVELS):
            raise ValueError(f"unknown budget levels: {sorted(set(self.budget_levels) - set(DEFAULT_BUDGET_LEVELS))}")
        if self.replicates < 1:
            raise ValueError("replicates must be at least 1")
        if not self.policies:
            raise ValueError("at least one policy is required")
        for name in self.policies:
            build_policy(name)


@dataclass(frozen=True, slots=True)
class BenchmarkResult:
    run_id: str
    spec: BenchmarkSpec
    started_utc: str
    duration_seconds: float
    records: tuple[RunRecord, ...]
    summary: dict[str, Any]


def _now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _bcct(record: RunRecord) -> float:
    if record.error:
        return record.budget
    if record.cost_to_true_delta is None:
        return record.budget
    return float(record.cost_to_true_delta)


def _group(records: Iterable[RunRecord], key: Sequence[str]) -> dict[tuple[Any, ...], list[RunRecord]]:
    grouped: dict[tuple[Any, ...], list[RunRecord]] = {}
    for record in records:
        bucket = tuple(getattr(record, field) for field in key)
        grouped.setdefault(bucket, []).append(record)
    return grouped


def _per_task_means(records: Sequence[RunRecord], metric) -> dict[str, float]:
    """Average a metric over replicates, one value per task."""
    buckets: dict[str, list[float]] = {}
    for record in records:
        if record.error:
            continue
        buckets.setdefault(record.task_id, []).append(metric(record))
    return {task_id: mean(values) for task_id, values in buckets.items()}


def _cell_summary(records: Sequence[RunRecord], key: Sequence[str]) -> list[dict[str, Any]]:
    rows = []
    grouped = _group(records, key)
    for bucket in sorted(grouped, key=lambda item: tuple(str(part) for part in item)):
        bucket_records = grouped[bucket]
        errors = sum(1 for record in bucket_records if record.error)
        valid = [record for record in bucket_records if not record.error]
        if not valid:
            rows.append(
                {
                    **{field: value for field, value in zip(key, bucket)},
                    "n_runs": len(bucket_records),
                    "n_errors": errors,
                }
            )
            continue
        bcc_means = _per_task_means(valid, _bcct)
        bcc_values = list(bcc_means.values())
        point, lower, upper = bootstrap_ci(bcc_values)
        n_exp_values = list(_per_task_means(valid, lambda r: float(r.n_experiments)).values())
        selection_values = [record.selection_seconds for record in valid]
        rows.append(
            {
                **{field: value for field, value in zip(key, bucket)},
                "n_runs": len(bucket_records),
                "n_errors": errors,
                "n_tasks": len(bcc_values),
                "accuracy": mean([1.0 if record.correct else 0.0 for record in valid]),
                "solution_accuracy": mean(
                    [1.0 if record.solution_correct else 0.0 for record in valid]
                ),
                "resolved_rate": mean(
                    [1.0 if record.n_to_true_delta is not None else 0.0 for record in valid]
                ),
                "bcct_mean": point,
                "bcct_ci_lower": lower,
                "bcct_ci_upper": upper,
                "bcct_stdev_tasks": _std(bcc_values),
                "n_experiments_mean": mean(n_exp_values),
                "cost_spent_mean": mean([record.total_experiment_cost for record in valid]),
                "resolution_cost_mean": _mean_of_resolved(valid),
                "selection_ms_mean": 1000.0 * mean(selection_values),
                "selection_ms_total": 1000.0 * math.fsum(selection_values),
                "posterior_on_truth_mean": mean([record.posterior_on_truth for record in valid]),
            }
        )
    return rows


def _mean_of_resolved(records: Sequence[RunRecord]) -> float:
    costs = [r.cost_to_true_delta for r in records if r.cost_to_true_delta is not None]
    return mean([float(cost) for cost in costs]) if costs else float("nan")


def _std(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    centre = mean(values)
    return math.sqrt(math.fsum((value - centre) ** 2 for value in values) / (len(values) - 1))


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    if len(xs) < 2:
        return float("nan")
    mx, my = mean(xs), mean(ys)
    num = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(math.fsum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(math.fsum((y - my) ** 2 for y in ys))
    if dx == 0.0 or dy == 0.0:
        return float("nan")
    return num / (dx * dy)


def _comparisons(records: Sequence[RunRecord], spec: BenchmarkSpec) -> list[dict[str, Any]]:
    """Paired comparisons of every informative policy against each baseline."""
    rows: list[dict[str, Any]] = []
    for split in spec.splits:
        for level in spec.budget_levels:
            subset = [
                record
                for record in records
                if record.split == split and record.budget_level == level and not record.error
            ]
            for policy in spec.policies:
                if policy in BASELINES:
                    continue
                policy_records = [record for record in subset if record.policy == policy]
                if not policy_records:
                    continue
                for baseline in BASELINES:
                    if baseline not in spec.policies:
                        continue
                    baseline_records = [record for record in subset if record.policy == baseline]
                    if not baseline_records:
                        continue
                    for metric_name, metric in (("bcct", _bcct), ("n_experiments", lambda r: float(r.n_experiments))):
                        a = _per_task_means(policy_records, metric)
                        b = _per_task_means(baseline_records, metric)
                        shared = sorted(set(a) & set(b))
                        if len(shared) < 2:
                            continue
                        result = paired_bootstrap_diff([a[t] for t in shared], [b[t] for t in shared])
                        # For a cost metric, lower is better, so the sign is flipped.
                        if metric_name in ("bcct", "n_experiments"):
                            result["mean_diff"] = -result["mean_diff"]
                            result["ci_lower"], result["ci_upper"] = -result["ci_upper"], -result["ci_lower"]
                            result["wins"], result["losses"] = result["losses"], result["wins"]
                            result["win_rate"] = result["wins"] / result["n_tasks"]
                            lower, upper = result["ci_lower"], result["ci_upper"]
                            result["excludes_zero"] = float(lower > 0.0 or upper < 0.0)
                        rows.append(
                            {
                                "split": split,
                                "budget_level": level,
                                "policy": policy,
                                "baseline": baseline,
                                "metric": metric_name,
                                "positive_means_better": 1.0,
                                **result,
                            }
                        )
    return rows


def _calibration(
    calibration: dict[str, list[tuple[float, float]]], spec: BenchmarkSpec
) -> list[dict[str, Any]]:
    rows = []
    for policy in spec.policies:
        pairs = calibration.get(policy, [])
        if not pairs:
            continue
        predicted = [pair[0] for pair in pairs]
        realised = [pair[1] for pair in pairs]
        errors = [p - r for p, r in pairs]
        rows.append(
            {
                "policy": policy,
                "n_steps": len(pairs),
                "predicted_mean": mean(predicted),
                "realised_mean": mean(realised),
                "mean_error": mean(errors),
                "mae": mean([abs(error) for error in errors]),
                "pearson_r": _pearson(predicted, realised),
                "over_prediction_rate": mean([1.0 if e > 0 else 0.0 for e in errors]),
            }
        )
    return rows


def _family_stress(records: Sequence[RunRecord], spec: BenchmarkSpec) -> list[dict[str, Any]]:
    rows = _cell_summary([r for r in records if not r.error], ("split", "family", "policy"))
    return rows


def _task_catalogue(tasks: Sequence[Task]) -> list[dict[str, Any]]:
    catalogue = []
    for task in tasks:
        summary = task_cost_summary(task)
        catalogue.append(
            {
                "task_id": task.task_id,
                "split": task.split,
                "family": task.family,
                "seed": task.seed,
                "config": task.config.as_dict(),
                "n_hypotheses": len(task.view.hypotheses),
                "n_experiments": len(task.view.experiments),
                "prior": list(task.view.prior),
                "costs": [experiment.cost for experiment in task.view.experiments],
                "actions": [hypothesis.action for hypothesis in task.view.hypotheses],
                "truth_hypothesis": task.truth.hypothesis_id,
                "truth_action": task.truth.action,
                "cost_summary": summary,
                "budgets": {
                    level: budget_for(task, level) for level in DEFAULT_BUDGET_LEVELS
                },
            }
        )
    return catalogue


def _trace(task: Task, records: Sequence[RunRecord], episodes: dict[tuple[str, str, str, int], Any]) -> list[dict[str, Any]]:
    """One full trace per (policy, budget level) for a representative task."""
    traces = []
    for (task_id, policy, level, _seed), episode in episodes.items():
        if task_id != task.task_id:
            continue
        traces.append(
            {
                "task_id": task.task_id,
                "policy": policy,
                "budget_level": level,
                "seed": episode.seed,
                "budget": episode.budget,
                "stop_reason": episode.stop_reason,
                "declared_order": list(episode.policy_order or ()),
                "final_diagnosis": episode.final_diagnosis,
                "correct": episode.correct,
                "steps": [
                    {
                        "step": step.step,
                        "experiment": step.experiment_id,
                        "cost": step.cost,
                        "outcome": step.outcome,
                        "entropy_before": step.entropy_before,
                        "entropy_after": step.entropy_after,
                        "predicted_eig": step.predicted_eig,
                        "realised_reduction": step.realised_reduction,
                        "posterior": list(step.posterior_after),
                        "selection_seconds": step.selection_seconds,
                    }
                    for step in episode.steps
                ],
            }
        )
    return traces


def run_benchmark(
    spec: BenchmarkSpec,
    outdir: Path | None = None,
    run_id: str | None = None,
    progress: Any = None,
) -> BenchmarkResult:
    """Execute the whole benchmark. Deterministic for a fixed spec."""
    spec.validate()
    started_at = _now_utc()
    started = time.perf_counter()

    benchmark = build_benchmark(spec.master_seed)
    tasks = [task for split in spec.splits for task in benchmark[split]]
    identifier = run_id or time.strftime("run-%Y%m%dT%H%M%SZ", time.gmtime())

    records: list[RunRecord] = []
    calibration: dict[str, list[tuple[float, float]]] = {}
    episode_index: dict[tuple[str, str, str, int], Any] = {}
    trace_task = tasks[0]

    for task_index, task in enumerate(tasks):
        for level in spec.budget_levels:
            budget = budget_for(task, level)
            for policy_name in spec.policies:
                for replicate in range(spec.replicates):
                    seed = derive_seed(task.seed, task.task_id, policy_name, level, replicate)
                    try:
                        episode = run_episode(
                            task,
                            build_policy(policy_name),
                            budget=budget,
                            delta=spec.delta,
                            seed=seed,
                            budget_level=level,
                            max_steps=spec.max_steps,
                        )
                    except Exception as error:  # noqa: BLE001 - failures are data
                        records.append(
                            failed_record(
                                identifier, task, policy_name, level, budget, seed, repr(error)
                            )
                        )
                        continue
                    records.append(record_from_episode(identifier, task, episode))
                    pairs = calibration.setdefault(policy_name, [])
                    for step in episode.steps:
                        pairs.append((step.predicted_eig, step.realised_reduction))
                    if task.task_id == trace_task.task_id and replicate == 0:
                        episode_index[(task.task_id, policy_name, level, seed)] = episode
        if progress is not None:
            progress(
                f"[{task_index + 1}/{len(tasks)}] {task.task_id} "
                f"({task.split}/{task.family})"
            )

    duration = time.perf_counter() - started
    summary = _build_summary(
        identifier, spec, tasks, records, calibration, duration, started_at
    )
    result = BenchmarkResult(
        run_id=identifier,
        spec=spec,
        started_utc=started_at,
        duration_seconds=duration,
        records=tuple(records),
        summary=summary,
    )
    if outdir is not None:
        write_results(result, Path(outdir), trace_task)
    return result


def _build_summary(
    run_id: str,
    spec: BenchmarkSpec,
    tasks: Sequence[Task],
    records: Sequence[RunRecord],
    calibration: dict[str, list[tuple[float, float]]],
    duration: float,
    started_at: str,
) -> dict[str, Any]:
    errors = [record for record in records if record.error]
    return {
        "meta": {
            "run_id": run_id,
            "started_utc": started_at,
            "duration_seconds": round(duration, 3),
            "spec": spec.as_dict(),
            "config_fingerprint": config_fingerprint(spec.as_dict()),
            "environment": environment_fingerprint(),
            "n_tasks": len(tasks),
            "n_runs": len(records),
            "n_errors": len(errors),
            "error_examples": [record.error for record in errors[:5]],
            "primary_metric": "bcct (budget-censored cost to threshold; lower is better)",
            "statistics": (
                "percentile bootstrap over tasks, 10000 resamples, paired by task, "
                "95% intervals"
            ),
        },
        "cells": _cell_summary(records, ("split", "budget_level", "policy")),
        "comparisons": _comparisons(records, spec),
        "calibration": _calibration(calibration, spec),
        "by_family": _family_stress(records, spec),
        "tasks": _task_catalogue(tasks),
    }


def write_results(result: BenchmarkResult, outdir: Path, trace_task: Task | None = None) -> Path:
    """Write CSV rows, a JSON summary and a manifest into ``outdir``."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    csv_path = outdir / "runs.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CSV_COLUMNS))
        writer.writeheader()
        for record in result.records:
            writer.writerow({key: _csv_value(value) for key, value in record.to_row().items()})

    summary_path = outdir / "summary.json"
    summary_path.write_text(json.dumps(result.summary, indent=2, sort_keys=True), encoding="utf-8")

    manifest = {
        "run_id": result.run_id,
        "spec": result.spec.as_dict(),
        "started_utc": result.started_utc,
        "duration_seconds": round(result.duration_seconds, 3),
        "n_runs": len(result.records),
        "n_errors": sum(1 for record in result.records if record.error),
        "environment": environment_fingerprint(),
        "files": ["runs.csv", "summary.json", "manifest.json"],
        "rerun_command": (
            "python -m inqoris run "
            f"--splits {','.join(result.spec.splits)} "
            f"--budgets {','.join(result.spec.budget_levels)} "
            f"--replicates {result.spec.replicates} "
            f"--policies {','.join(result.spec.policies)}"
        ),
    }
    (outdir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return outdir


def _csv_value(value: Any) -> Any:
    if isinstance(value, bool):
        return int(value)
    if value is None:
        return ""
    return value
