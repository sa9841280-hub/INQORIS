"""Command-line interface.

Five commands, each with a small number of options:

    python -m chaosmind list-tasks
    python -m chaosmind run-task --task dev-easy-00 --budget-level medium
    python -m chaosmind run --splits dev,eval --replicates 20
    python -m chaosmind report --results experiments/phase1/run-XXXX
    python -m chaosmind order-bias --splits dev,eval --replicates 30

Nothing here needs a network connection, a GPU, an API key or a language model.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from chaosmind.benchmark.generator import (
    DEFAULT_DELTA,
    budget_for,
    build_benchmark,
    task_cost_summary,
)
from chaosmind.evaluation.benchmark_runner import (
    ALL_POLICIES,
    BenchmarkSpec,
    run_benchmark,
)
from chaosmind.evaluation.metrics import record_from_episode
from chaosmind.evaluation.order_bias import run_order_bias_study
from chaosmind.experiments.runner import run_episode
from chaosmind.policies import PREREGISTERED_POLICIES, build_policy
from chaosmind.reporting.report import write_report
from chaosmind.reproducibility.seeding import derive_seed
from chaosmind.unified.registry import domain_capabilities, list_domains
from chaosmind.core.workflow import WorkflowError, run_domain_workflow
from chaosmind.unified.runner import run_domain
from chaosmind.unified.collaboration import run_calibrated_setpoint_workflow
from chaosmind.unified.report import write_reports
from chaosmind.ingestion.project import ingest_project
from chaosmind.sandbox.registry import get_sandbox


def _split_list(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _load_tasks(splits: Sequence[str]):
    benchmark = build_benchmark()
    tasks = {}
    for split in splits:
        if split not in benchmark:
            raise ValueError(f"unknown split {split!r}; known splits: {sorted(benchmark)}")
        for task in benchmark[split]:
            tasks[task.task_id] = task
    return tasks


def cmd_list_tasks(args: argparse.Namespace) -> int:
    tasks = _load_tasks(_split_list(args.splits))
    rows = []
    for task in sorted(tasks.values(), key=lambda item: item.task_id):
        costs = task_cost_summary(task)
        rows.append(
            {
                "task_id": task.task_id,
                "split": task.split,
                "family": task.family,
                "hypotheses": len(task.view.hypotheses),
                "experiments": len(task.view.experiments),
                "noise": task.config.noise,
                "cost_spread": round(costs["max_cost"] / max(costs["min_cost"], 1e-9), 2),
                "budget_medium": budget_for(task, "medium"),
            }
        )
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    header = f"{'task_id':28} {'split':6} {'family':18} {'H':>3} {'E':>3} {'noise':>6} {'spread':>7} {'B_med':>7}"
    print(header)
    print("-" * len(header))
    for row in rows:
        print(
            f"{row['task_id']:28} {row['split']:6} {row['family']:18} "
            f"{row['hypotheses']:3d} {row['experiments']:3d} {row['noise']:6.2f} "
            f"{row['cost_spread']:7.2f} {row['budget_medium']:7.2f}"
        )
    print(f"\n{len(rows)} tasks.")
    return 0


def cmd_run_task(args: argparse.Namespace) -> int:
    tasks = _load_tasks(_split_list(args.splits))
    if args.task not in tasks:
        print(f"unknown task {args.task!r}; try `python -m chaosmind list-tasks`", file=sys.stderr)
        return 2
    task = tasks[args.task]
    budget = budget_for(task, args.budget_level)
    policies = (args.policy,) if args.policy else PREREGISTERED_POLICIES
    results = []
    for policy_name in policies:
        seed = derive_seed(task.seed, task.task_id, policy_name, args.budget_level, args.seed)
        episode = run_episode(
            task,
            build_policy(policy_name),
            budget=budget,
            delta=args.delta,
            seed=seed,
            budget_level=args.budget_level,
        )
        print(
            f"{policy_name:22} experiments={episode.n_experiments:2d} "
            f"cost={episode.total_experiment_cost:6.2f}/{budget:.2f} "
            f"stop={episode.stop_reason:14} "
            f"diagnosis={episode.final_diagnosis} correct={episode.correct} "
            f"posterior_on_truth={episode.posterior_on_truth:.3f} "
            f"selection_ms={1000.0 * episode.total_selection_seconds:.2f}"
        )
        print(f"    sequence: {' -> '.join(episode.experiment_ids) or '(none)'}")
        print(f"    outcomes: {' -> '.join(episode.outcomes) or '(none)'}")
        results.append(record_from_episode("single-task", task, episode))
    if args.json:
        payload = [record.to_row() for record in results]
        print(json.dumps(payload, indent=2, default=str))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    spec = BenchmarkSpec(
        splits=_split_list(args.splits),
        policies=_split_list(args.policies) or ALL_POLICIES,
        budget_levels=_split_list(args.budgets),
        replicates=args.replicates,
        delta=args.delta,
        max_steps=args.max_steps,
    )
    outdir = Path(args.out)
    if args.run_id:
        outdir = outdir / args.run_id
    print(f"Running benchmark: {spec.replicates} replicates, splits {spec.splits}")
    result = run_benchmark(spec, outdir=outdir, run_id=args.run_id, progress=print)
    print(f"\nWrote results to {outdir}")
    print(
        f"{len(result.records)} runs, "
        f"{sum(1 for record in result.records if record.error)} errors, "
        f"{result.duration_seconds:.1f} s wall clock"
    )
    print(
        "Next: python -m chaosmind report --results "
        f"{outdir.as_posix()} --out {outdir.as_posix()}/report.md"
    )
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    results = Path(args.results)
    summary_path = results / "summary.json"
    if not summary_path.exists():
        print(f"no summary.json in {results}", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else results / "report.md"
    path = write_report(summary_path, out)
    print(f"Wrote {path}")
    return 0


def cmd_order_bias(args: argparse.Namespace) -> int:
    outdir = Path(args.out)
    if args.run_id:
        outdir = outdir / args.run_id
    print(
        "Running Phase 1.1 order-bias study (exploratory): "
        f"{args.replicates} replicates, splits {args.splits}"
    )
    result, analysis = run_order_bias_study(
        outdir=outdir,
        run_id=args.run_id,
        splits=_split_list(args.splits),
        budget_levels=_split_list(args.budgets),
        replicates=args.replicates,
        delta=args.delta,
        progress=print,
    )
    print(f"\nWrote results to {outdir}")
    print(
        f"{len(result.records)} runs, "
        f"{sum(1 for record in result.records if record.error)} errors, "
        f"{result.duration_seconds:.1f} s wall clock"
    )
    for comparison in analysis["primary"]["scripted_vs_shuffled"]:
        print(
            f"  {comparison['split']}/{comparison['budget_level']}: scripted vs shuffled "
            f"BCCT diff {comparison['mean_diff']:+.3f} "
            f"[{comparison['ci_lower']:+.3f}, {comparison['ci_upper']:+.3f}]"
        )
    print(f"Report: {outdir.as_posix()}/order_bias.md")
    return 0


def cmd_workflow(args: argparse.Namespace) -> int:
    try:
        result = run_domain_workflow(
            args.domain, seed=args.seed, strategy=args.strategy)
    except WorkflowError as exc:
        print("Error: %s" % exc)
        return 1
    if args.json:
        print(json.dumps(result, default=str))
        return 0
    print(result["problem_name"])
    print("decomposition method: %s" % result["decomposition"]["method"])
    for stage in result["stages"]:
        best = stage["best_candidate"]
        best_id = best["candidate_id"] if best else None
        print("%s %s %s best=%s" % (
            stage["id"], stage["title"], stage["status"], best_id))
    validation = result["validation"]
    print("validation: %s" % validation["status"])
    for reason in validation.get("reasons", []):
        print(reason)
    return 0


def cmd_domains(args: argparse.Namespace) -> int:
    for d in list_domains():
        print(f"{d['name']:20} {d['description']}")
    return 0


def cmd_solve(args: argparse.Namespace) -> int:
    name = args.domain
    alias = {"engineering_optimization": "engineering",
             "scientific_parameter_estimation": "scientific"}
    name = alias.get(name, name)
    result = run_domain(
        name,
        seed=args.seed,
        ledger_dir=getattr(args, "ledger_dir", None),
        write_ledger=getattr(args, "write_ledger", False),
        adaptive=getattr(args, "adaptive", False),
        diagnosis=getattr(args, "diagnosis", False),
        tolerance=getattr(args, "tolerance", None),
        model=getattr(args, "model", None),
    )
    json_path, md_path = write_reports(result, out_dir=args.out)
    print("Run ID:", result["run_id"])
    print("Domain:", result["domain"])
    best = result["final"]["best"]
    if best:
        print("Best:", best["candidate_id"], "objective=", best["objective"])
    print("Abstain:", result["final"]["abstain"])
    print("JSON:", json_path)
    print("Markdown:", md_path)
    ledger = result.get("ledger")
    if ledger:
        print("Ledger:", ledger.get("path"))
    if result.get("ledger_error"):
        print("Ledger error:", result["ledger_error"])
        return 1
    extensions = result.get("extensions", {})
    adaptive = extensions.get("adaptive")
    if adaptive:
        if adaptive.get("executed"):
            print("Adaptive: executed (%d steps, stopped: %s)" %
                  (adaptive.get("steps", 0), adaptive.get("stopped_reason", "unknown")))
        else:
            print("Adaptive: not executed (%s)" %
                  (adaptive.get("error") or adaptive.get("reason") or "unsupported"))
    if extensions.get("diagnosis_requested"):
        print("Diagnosis: requested only (not executed)")
    model_info = extensions.get("model")
    if model_info:
        print("Model: %s (%s)" % (model_info.get("status"),
                                   model_info.get("provider")))
        assistance = extensions.get("ai_assistance")
        if assistance:
            summary = assistance.get("stage_summary") or {}
            print("AI stages: %s" % ", ".join(
                "%s=%d" % (k, v) for k, v in sorted(summary.items())))
            if assistance.get("final_report"):
                print("AI report (advisory, not authoritative):",
                      assistance["final_report"].get("summary"))
    return 0



def cmd_models(args: argparse.Namespace) -> int:
    from chaosmind.models import list_adapters
    rows = list_adapters()
    discovery = None
    if getattr(args, "discover", False):
        from chaosmind.models import discover_models
        discovery = discover_models(getattr(args, "url", None))
    if args.json:
        payload = {"adapters": rows}
        if discovery is not None:
            payload["discovery"] = discovery
        print(json.dumps(payload if discovery is not None else rows, indent=2))
        return 0
    for row in rows:
        state = "available" if row["available"] else "unavailable"
        print(f"{row['name']:10} {state:12} {row.get('model') or '-'}  {row.get('reason') or ''}")
    if discovery is not None:
        if discovery.get("reachable"):
            print(f"Local server: {discovery.get('server')} (reachable)")
            for model in discovery.get("models", []):
                print(f"  model: {model}")
        else:
            print("Local server: not reachable")
            for attempt in discovery.get("attempts", []):
                print(f"  {attempt}")
    return 0


def cmd_inspect_domain(args: argparse.Namespace) -> int:
    info = domain_capabilities(args.domain)
    print(json.dumps(info, indent=2))
    return 0


def cmd_cross_domain(args: argparse.Namespace) -> int:
    result = run_calibrated_setpoint_workflow(
        seed=args.seed, target_response=args.target,
        tolerance=args.tolerance, model=getattr(args, "model", None))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "cross_domain.json"
    path.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    print("Workflow:", result.get("workflow"))
    print("Status:", result.get("status"))
    extensions = result.get("extensions") or {}
    if extensions.get("model"):
        print("Model:", extensions["model"].get("status"),
              "(%s)" % extensions["model"].get("provider"))
    if extensions.get("ai_assistance"):
        summary = extensions["ai_assistance"].get("stage_summary") or {}
        print("AI stages:", ", ".join(
            "%s=%d" % (k, v) for k, v in sorted(summary.items())))
    print("Saved:", path)
    return 0


def cmd_debug(args: argparse.Namespace) -> int:
    spec = ingest_project(args.project)
    print("Project:", spec.root)
    print("Supported:", spec.supported)
    print("Name:", spec.name)
    print("Source files:", len(spec.source_files))
    for f in spec.source_files:
        print("  ", f)
    print("Test files:", len(spec.test_files))
    for f in spec.test_files:
        print("  ", f)
    print("Config files:", spec.config_files)
    print("Test framework:", spec.test_framework)
    if spec.errors:
        print("Errors:")
        for e in spec.errors:
            print("  ", e)
    if spec.warnings:
        print("Warnings:")
        for w in spec.warnings:
            print("  ", w)
    sb = get_sandbox("docker")
    print("Sandbox available:", sb.available())
    print("Sandbox reason:", sb.availability_reason())
    if not spec.supported:
        print("Aborting: unsupported project.")
        return 2
    # Production authorization is disabled, so the CLI always refuses
    # execution regardless of local trust-store configuration.
    print("Refusing execution: production authorization is disabled "
          "and no independently enforced isolation boundary exists.")
    import json
    from pathlib import Path
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "project": spec.to_dict(),
        "sandbox": {"available": sb.available(),
                    "reason": sb.availability_reason()},
        "status": "trust_unavailable",
        "executed": False,
        "abstain": True,
        "reason": "production authorization is disabled; "
                  "execution refused (fail-closed)",
    }
    rp = out / "debug_report.json"
    with open(rp, "w") as f:
        json.dump(report, f, indent=2)
    print("Report written:", rp)
    return 2



def cmd_serve(args: argparse.Namespace) -> int:
    import os
    from chaosmind.collab.server import serve
    serve(db_path=args.db, storage_dir=args.storage,
          host=args.host, port=args.port,
          db_backend=getattr(args, "db_backend", None) or os.environ.get("CHAOSMIND_DB_BACKEND"),
          database_url=getattr(args, "database_url", None) or os.environ.get("CHAOSMIND_DATABASE_URL"),
          storage_backend=getattr(args, "storage_backend", None) or os.environ.get("CHAOSMIND_STORAGE_BACKEND"))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chaosmind",
        description="Synthetic software-diagnosis benchmark for experiment selection.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list-tasks", help="List the benchmark tasks.")
    list_parser.add_argument("--splits", default="dev,eval")
    list_parser.add_argument("--json", action="store_true")
    list_parser.set_defaults(func=cmd_list_tasks)

    task_parser = subparsers.add_parser("run-task", help="Run one task with several policies.")
    task_parser.add_argument("--task", required=True)
    task_parser.add_argument("--splits", default="dev,eval")
    task_parser.add_argument("--budget-level", default="medium", choices=("low", "medium", "high"))
    task_parser.add_argument("--policy", default=None, help="Run a single policy only.")
    task_parser.add_argument("--seed", type=int, default=0, help="Replicate index, not a raw seed.")
    task_parser.add_argument("--delta", type=float, default=DEFAULT_DELTA)
    task_parser.add_argument("--json", action="store_true")
    task_parser.set_defaults(func=cmd_run_task)

    run_parser = subparsers.add_parser("run", help="Run the full benchmark.")
    run_parser.add_argument("--splits", default="dev,eval")
    run_parser.add_argument("--policies", default="")
    run_parser.add_argument("--budgets", default="low,medium,high")
    run_parser.add_argument("--replicates", type=int, default=20)
    run_parser.add_argument("--delta", type=float, default=DEFAULT_DELTA)
    run_parser.add_argument("--max-steps", type=int, default=40)
    run_parser.add_argument("--out", default="experiments/phase1")
    run_parser.add_argument("--run-id", default=None)
    run_parser.set_defaults(func=cmd_run)

    report_parser = subparsers.add_parser("report", help="Build a Markdown report.")
    report_parser.add_argument("--results", required=True)
    report_parser.add_argument("--out", default=None)
    report_parser.set_defaults(func=cmd_report)

    bias_parser = subparsers.add_parser(
        "order-bias",
        help="Exploratory follow-up: declared versus shuffled scripted order.",
    )
    bias_parser.add_argument("--splits", default="dev,eval")
    bias_parser.add_argument("--budgets", default="low,medium,high")
    bias_parser.add_argument("--replicates", type=int, default=30)
    bias_parser.add_argument("--delta", type=float, default=DEFAULT_DELTA)
    bias_parser.add_argument("--out", default="experiments/phase1_1")
    bias_parser.add_argument("--run-id", default=None)
    bias_parser.set_defaults(func=cmd_order_bias)

    domains_parser = subparsers.add_parser("domains", help="List available problem domains.")
    domains_parser.set_defaults(func=cmd_domains)

    inspect_parser = subparsers.add_parser("inspect-domain", help="Show domain capabilities.")
    inspect_parser.add_argument("--domain", required=True)
    inspect_parser.set_defaults(func=cmd_inspect_domain)

    models_parser = subparsers.add_parser("models", help="List optional AI model adapters.")
    models_parser.add_argument("--json", action="store_true")
    models_parser.add_argument("--discover", action="store_true",
                              help="Query a local OpenAI-compatible/Ollama server for models.")
    models_parser.add_argument("--url", default=None,
                              help="Server URL for --discover (default: env or local Ollama).")
    models_parser.set_defaults(func=cmd_models)

    cross_parser = subparsers.add_parser("cross-domain", help="Run a cross-domain workflow.")
    cross_parser.add_argument("--seed", type=int, default=0)
    cross_parser.add_argument("--target", type=float, default=10.0)
    cross_parser.add_argument("--tolerance", type=float, default=0.0)
    cross_parser.add_argument("--model", default=None,
                              help="Optional AI model adapter name (for example local or mock).")
    cross_parser.add_argument("--out", default="out")
    cross_parser.set_defaults(func=cmd_cross_domain)

    solve_parser = subparsers.add_parser("solve", help="Run a domain through the universal core.")
    solve_parser.add_argument("--domain", required=True,
                            choices=("engineering", "scientific", "software_debugging",
                                     "software_debugging_generic",
                                     "engineering_optimization", "scientific_parameter_estimation"))
    solve_parser.add_argument("--seed", type=int, default=0)
    solve_parser.add_argument("--out", default="out")
    solve_parser.add_argument("--ledger-dir", default=None,
                            help="Directory for the append-only evidence ledger.")
    solve_parser.add_argument("--write-ledger", action="store_true",
                            help="Write a ledger record to --out.")
    solve_parser.add_argument("--adaptive", action="store_true",
                            help="Enable the optional adaptive experiment loop when supported.")
    solve_parser.add_argument("--diagnosis", action="store_true",
                            help="Request diagnosis metadata (request-only; no diagnosis is executed).")
    solve_parser.add_argument("--tolerance", type=float, default=None,
                            help="Domain-specific tolerance for constraint verification.")
    solve_parser.add_argument("--model", default=None,
                            help="Optional AI model adapter name (for example local or mock).")
    solve_parser.set_defaults(func=cmd_solve)

    workflow_parser = subparsers.add_parser(
        "workflow", help="Run a domain through the Phase 11 workflow engine.")
    workflow_parser.add_argument("domain")
    workflow_parser.add_argument("--seed", type=int, default=0)
    workflow_parser.add_argument("--strategy", default="all")
    workflow_parser.add_argument("--json", action="store_true")
    workflow_parser.set_defaults(func=cmd_workflow)

    debug_parser = subparsers.add_parser("debug", help="Debug a local Python project (sandboxed).")
    debug_parser.add_argument("--project", required=True)
    debug_parser.add_argument("--out", default="out")
    debug_parser.set_defaults(func=cmd_debug)

    serve_parser = subparsers.add_parser(
        "serve", help="Run the collaborative platform web app and API.")
    serve_parser.add_argument("--db", default="chaosmind_platform.db",
                              help="SQLite database path.")
    serve_parser.add_argument("--storage", default=None,
                              help="Upload storage directory (default: beside the database).")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--db-backend", default=None)
    serve_parser.add_argument("--database-url", default=None)
    serve_parser.add_argument("--storage-backend", default=None)
    serve_parser.set_defaults(func=cmd_serve)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
