"""Command-line interface.

Five commands, each with a small number of options:

    python -m inqoris list-tasks
    python -m inqoris run-task --task dev-easy-00 --budget-level medium
    python -m inqoris run --splits dev,eval --replicates 20
    python -m inqoris report --results experiments/phase1/run-XXXX
    python -m inqoris order-bias --splits dev,eval --replicates 30

The legacy command name ``chaosmind`` remains available as a compatibility
command.

Nothing here needs a network connection, a GPU, an API key or a language model.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Sequence

from chaosmind import __version__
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
        print(f"unknown task {args.task!r}; try `python -m inqoris list-tasks`", file=sys.stderr)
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
        "Next: python -m inqoris report --results "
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


def cmd_version(args: argparse.Namespace) -> int:
    print(__version__)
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



def _executions_db_path(args: argparse.Namespace) -> str:
    return (getattr(args, "db", None)
            or os.environ.get("CHAOSMIND_DB_PATH")
            or os.environ.get("CHAOSMIND_PLATFORM_DB")
            or "chaosmind_platform.db")


def _parse_positive_int(value, name: str) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError("%s must be an integer." % name) from None
    if number < 1:
        raise ValueError("%s must be a positive integer." % name)
    return number


def _valid_execution_id(value) -> bool:
    import uuid
    if not isinstance(value, str) or not value:
        return False
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return True


def _resolve_execution_project(db, reference: str):
    try:
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT id FROM projects WHERE id = ? OR slug = ? COLLATE NOCASE",
                (reference, reference)).fetchone()
    except Exception:
        return None
    return row["id"] if row is not None else None


def _pretty_json_value(value) -> str:
    if value is None or value == "":
        return "-"
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except Exception:
            return value
    else:
        parsed = value
    return json.dumps(parsed, indent=2, sort_keys=True, default=str)


def _print_execution_row(row: dict) -> None:
    scalar_keys = (
        "id", "project_id", "workflow_id", "actor_id", "domain", "status",
        "failure_code", "idempotency_key", "created_at", "updated_at",
        "started_at", "heartbeat_at", "finished_at",
    )
    for key in scalar_keys:
        value = row.get(key)
        print("%s: %s" % (key, "-" if value is None else value))
    print("attempt: %s/%s" % (row.get("attempt_count"), row.get("max_attempts")))
    print("Request:")
    print(_pretty_json_value(row.get("request_json")))
    print("Result:")
    print(_pretty_json_value(row.get("result_json")))
    print("Error:")
    print(_pretty_json_value(row.get("error_json")))


def cmd_executions(args: argparse.Namespace) -> int:
    import threading
    from chaosmind.collab.db import Database
    from chaosmind.collab.errors import NotFoundError, PlatformError
    from chaosmind.collab.execution_lifecycle import (
        get_execution, list_executions, retry_run)
    from chaosmind.collab.execution_worker import ExecutionWorker, WorkerConfig

    action = getattr(args, "executions_action", None)
    db = Database(_executions_db_path(args))
    try:
        if action == "list":
            status = args.status
            if status is not None and status not in (
                    "queued", "running", "succeeded", "failed", "unknown", "cancelled"):
                print("Error: invalid status %r; use queued, running, succeeded, "
                      "failed, unknown or cancelled." % status, file=sys.stderr)
                return 2
            try:
                limit = _parse_positive_int(args.limit, "--limit")
            except ValueError as exc:
                print("Error: %s" % exc, file=sys.stderr)
                return 2
            project_id = _resolve_execution_project(db, args.project)
            if project_id is None:
                print("Error: project %s not found." % args.project, file=sys.stderr)
                return 1
            rows = list_executions(db, project_id, status=status, limit=limit)
            if not rows:
                print("no executions")
                return 0
            for row in rows:
                print("%s  %-9s  %5s  %-20s  %s" % (
                    row["id"][:8], row["status"],
                    "%s/%s" % (row["attempt_count"], row["max_attempts"]),
                    row["created_at"] or "-", row["failure_code"] or "-"))
            return 0
        if action == "show":
            eid = args.execution_id
            if not _valid_execution_id(eid):
                print("Error: invalid execution id %r; expected a UUID." % eid,
                      file=sys.stderr)
                return 2
            try:
                row = get_execution(db, eid)
            except NotFoundError:
                print("Error: execution %s not found." % eid, file=sys.stderr)
                return 1
            _print_execution_row(row)
            return 0
        if action == "retry":
            eid = getattr(args, "execution_id", None)
            if eid is None:
                print("Error: --id is required to retry an execution.",
                      file=sys.stderr)
                return 2
            if not _valid_execution_id(eid):
                print("Error: invalid execution id %r; expected a UUID." % eid,
                      file=sys.stderr)
                return 2
            try:
                row = get_execution(db, eid)
            except NotFoundError:
                print("Error: execution %s not found." % eid, file=sys.stderr)
                return 1
            try:
                if row["status"] == "unknown":
                    if getattr(args, "confirm", False):
                        print("Warning: retrying an unknown outcome may duplicate effects.",
                              file=sys.stderr)
                    from chaosmind.collab.execution_lifecycle import retry_unknown_execution
                    result = retry_unknown_execution(
                        db, eid, actor_id=row["actor_id"],
                        confirm=getattr(args, "confirm", False))
                else:
                    result = retry_run(db, eid, actor_id=row["actor_id"])
            except NotFoundError:
                print("Error: execution %s not found." % eid, file=sys.stderr)
                return 1
            except PlatformError as exc:
                print("Error: %s" % exc, file=sys.stderr)
                return 3
            print("retried %s  status=%s  attempt=%s/%s" % (
                result["id"][:8], result["status"],
                result["attempt_count"], result["max_attempts"]))
            return 0
        if action == "run-once":
            try:
                threads = None
                if args.threads is not None:
                    threads = _parse_positive_int(args.threads, "--threads")
                limit = None
                if args.limit is not None:
                    limit = _parse_positive_int(args.limit, "--limit")
            except ValueError as exc:
                print("Error: %s" % exc, file=sys.stderr)
                return 2
            project_id = _resolve_execution_project(db, args.project)
            if project_id is None:
                print("Error: project %s not found." % args.project, file=sys.stderr)
                return 1
            config = WorkerConfig.from_env()
            config.project = project_id
            if threads is not None:
                config.threads = threads

            class _LimitedExecutionWorker(ExecutionWorker):
                def __init__(self, worker_db, worker_config, claim_limit):
                    super().__init__(worker_db, config=worker_config)
                    self._claim_limit = claim_limit
                    self._claimed_count = 0
                    self._claim_lock = threading.Lock()

                def _claim_next(self):
                    with self._claim_lock:
                        if (self._claim_limit is not None
                                and self._claimed_count >= self._claim_limit):
                            return None
                        eid = super()._claim_next()
                        if eid is not None:
                            self._claimed_count += 1
                        return eid

            worker = _LimitedExecutionWorker(db, config, limit)
            stats = worker.run_once()
            print(json.dumps(stats, sort_keys=True))
            return 0
        print("Error: unknown executions action: %s" % action, file=sys.stderr)
        return 2
    except Exception as exc:
        print("Error: %s" % exc, file=sys.stderr)
        return 1
    finally:
        try:
            db.close()
        except Exception:
            pass


def _cmd_worker_service(args: argparse.Namespace, action: str) -> int:
    from chaosmind.collab import worker_service

    db_path = getattr(args, "db", None) or os.environ.get("CHAOSMIND_DB_PATH")
    if action == "start":
        threads = 2
        if getattr(args, "threads", None) is not None:
            try:
                threads = _parse_positive_int(args.threads, "--threads")
            except ValueError as exc:
                print("Error: %s" % exc, file=sys.stderr)
                return 2
        interval = 0.5
        if getattr(args, "interval", None) is not None:
            try:
                interval = float(args.interval)
            except (TypeError, ValueError):
                print("Error: --interval must be a number", file=sys.stderr)
                return 2
            if interval <= 0:
                print("Error: --interval must be positive", file=sys.stderr)
                return 2
        info = worker_service.start_service(
            threads=threads, interval=interval, db_path=db_path)
        if info.get("already_running"):
            print("worker already running (pid %s)"
                  % (info.get("state") or {}).get("supervisor_pid"))
        else:
            print("worker started (pid %s)" % info.get("supervisor_pid"))
        print("state dir: %s" % info["paths"]["dir"])
        print("log: %s" % info["paths"]["log"])
        return 0
    if action == "status":
        info = worker_service.status()
        for line in worker_service.format_status(info):
            print(line)
        return 0 if info["running"] else 1
    info = worker_service.stop_service()
    print("worker stopped" if info.get("was_running") else "worker not running")
    print("log: %s" % info["paths"]["log"])
    return 0 if info.get("stopped") else 1


def cmd_worker(args: argparse.Namespace) -> int:
    action = getattr(args, "action", None)
    if action in ("start", "status", "stop"):
        return _cmd_worker_service(args, action)
    from chaosmind.collab.execution_worker import main as worker_main
    argv = []
    if args.db:
        argv.extend(["--db", args.db])
    if args.threads is not None:
        argv.extend(["--threads", str(args.threads)])
    if args.project:
        argv.extend(["--project", args.project])
    if args.once:
        argv.append("--once")
    return worker_main(argv)


def cmd_serve(args: argparse.Namespace) -> int:
    import os
    from chaosmind.collab.server import serve
    serve(db_path=args.db, storage_dir=args.storage,
          host=args.host, port=args.port,
          db_backend=getattr(args, "db_backend", None) or os.environ.get("CHAOSMIND_DB_BACKEND"),
          database_url=getattr(args, "database_url", None) or os.environ.get("CHAOSMIND_DATABASE_URL"),
          storage_backend=getattr(args, "storage_backend", None) or os.environ.get("CHAOSMIND_STORAGE_BACKEND"))
    return 0


def _load_json_option(value):
    if value is None:
        return None
    if isinstance(value, str) and value.startswith("@"):
        path = value[1:]
        try:
            with open(path, "r", encoding="utf-8") as handle:
                return json.load(handle)
        except OSError as exc:
            raise ValueError(
                "cannot read JSON file %s: %s" % (path, exc)) from exc
        except ValueError as exc:
            raise ValueError(
                "invalid JSON in %s: %s" % (path, exc)) from exc
    try:
        return json.loads(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid JSON value: %s" % exc) from exc


def cmd_experiment(args: argparse.Namespace) -> int:
    from chaosmind.collab.errors import PlatformError
    from chaosmind.collab.service import PlatformService
    actor = getattr(args, "actor", None)
    if not actor:
        print("Error: --actor is required for experiment commands",
              file=sys.stderr)
        return 2
    db_path = (getattr(args, "db", None)
               or os.environ.get("CHAOSMIND_PLATFORM_DB")
               or "chaosmind_platform.db")
    action = getattr(args, "experiment_action", None)
    service = PlatformService(db_path=db_path)
    try:
        if action == "create":
            result = service.create_experiment(
                actor, args.project, args.investigation, args.title,
                objective=args.objective,
                hypothesis_id=args.hypothesis,
                group_id=args.group,
                strategy=args.strategy or "manual",
                execution_mode=args.execution_mode or "simulated",
                inputs=_load_json_option(args.inputs),
                parameters=_load_json_option(args.parameters),
                success_criteria=_load_json_option(args.criteria),
                metrics=_load_json_option(args.metrics))
        elif action == "list":
            result = service.list_experiments(
                actor, args.project,
                investigation_id=args.investigation,
                group_id=args.group, state=args.state,
                include_archived=bool(args.include_archived))
        elif action == "show":
            result = service.get_experiment(actor, args.experiment_id)
        elif action == "transition":
            result = service.transition_experiment(
                actor, args.experiment_id, args.to_state,
                reason=args.reason)
        elif action == "run":
            result = service.start_experiment_run(
                actor, args.experiment_id, adapter_id=args.adapter,
                timeout_seconds=args.timeout)
        elif action == "runs":
            result = service.list_experiment_runs(actor, args.experiment_id)
        elif action == "compare":
            result = service.compare_experiment_runs(
                actor, args.project, args.run_ids,
                metrics=_load_json_option(args.metrics))
        elif action == "validate":
            result = service.evaluate_experiment_run(actor, args.run_id)
        elif action == "evidence":
            result = service.link_run_evidence(
                actor, args.run_id, args.hypothesis, args.relation,
                note=args.note)
        else:
            print("Error: unknown experiment action: %s" % action,
                  file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, default=str))
        return 0
    except PlatformError as exc:
        print("Error: [%s] %s" % (exc.code, exc.message),
              file=sys.stderr)
        return 1
    except (ValueError, TypeError, OSError) as exc:
        print("Error: %s" % exc, file=sys.stderr)
        return 1
    finally:
        service.close()


def cmd_agent(args: argparse.Namespace) -> int:
    from chaosmind.collab.errors import PlatformError
    from chaosmind.collab.service import PlatformService
    actor = getattr(args, "actor", None)
    if not actor:
        print("Error: --actor is required for agent commands",
              file=sys.stderr)
        return 2
    db_path = (getattr(args, "db", None)
               or os.environ.get("CHAOSMIND_PLATFORM_DB")
               or "chaosmind_platform.db")
    action = getattr(args, "agent_action", None)
    service = PlatformService(db_path=db_path)
    try:
        if action == "register":
            result = service.register_agent(
                actor, args.name, args.role, version=args.agent_version,
                description=args.description,
                capabilities=args.capabilities,
                task_types=args.task_types,
                domains=args.domains,
                adapter_id=args.adapter,
                permissions=args.permissions,
                limits=_load_json_option(args.limits),
                model_id=args.model_id)
        elif action == "list":
            result = service.list_agents(actor, role=args.role_filter,
                                         status=args.status)
        elif action == "show":
            result = service.get_agent(actor, args.agent_id)
        elif action == "match":
            result = service.match_agents(
                actor, args.task_type, domain=args.domain,
                required_capabilities=args.capabilities, role=args.role_filter)
        elif action == "orchestrate":
            result = service.create_orchestration(
                actor, args.project, args.objective,
                investigation_id=args.investigation,
                context=_load_json_option(args.context),
                evidence=_load_json_option(args.evidence),
                claims=_load_json_option(args.claims),
                seed=args.seed,
                limits=_load_json_option(args.limits),
                domain=args.domain,
                auto_synthesize=not args.no_synthesis)
        elif action == "runs":
            result = service.list_orchestrations(
                actor, project_reference=args.project, status=args.status)
        elif action == "run":
            result = service.run_orchestration(actor, args.run_id,
                                               max_steps=args.max_steps)
        elif action == "step":
            result = service.step_orchestration(actor, args.run_id)
        elif action == "status":
            result = service.get_orchestration(actor, args.run_id)
        elif action == "tasks":
            result = service.list_orchestration_tasks(actor, args.run_id)
        elif action == "events":
            result = service.orchestration_events(actor, args.run_id)
        elif action == "messages":
            result = service.list_agent_messages(actor, args.run_id,
                                                kind=args.kind,
                                                task_id=args.task)
        elif action == "message":
            result = service.post_agent_message(
                actor, args.run_id, args.kind,
                payload=_load_json_option(args.payload),
                task_id=args.task, sender_type=args.sender_type,
                sender_id=args.sender_id)
        elif action == "findings":
            result = service.list_run_findings(actor, args.run_id,
                                               status=args.status)
        elif action == "challenges":
            result = service.list_run_challenges(actor, args.run_id,
                                                 status=args.status)
        elif action == "resolve":
            result = service.resolve_challenge(
                actor, args.challenge_id, args.decision, args.resolution,
                evidence_refs=_load_json_option(args.evidence))
        elif action == "cancel":
            result = service.cancel_orchestration(actor, args.run_id,
                                                  reason=args.reason)
        elif action == "resume":
            result = service.resume_orchestration(actor, args.run_id,
                                                  reason=args.reason)
        elif action == "synthesize":
            result = service.synthesize_orchestration(actor, args.run_id)
        elif action == "result":
            result = service.get_orchestration_result(actor, args.run_id)
        elif action == "report":
            result = service.orchestration_report(actor, args.run_id)
        else:
            print("Error: unknown agent action: %s" % action,
                  file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, default=str))
        return 0
    except PlatformError as exc:
        print("Error: [%s] %s" % (exc.code, exc.message),
              file=sys.stderr)
        return 1
    except (ValueError, TypeError, OSError) as exc:
        print("Error: %s" % exc, file=sys.stderr)
        return 1
    finally:
        service.close()


def cmd_auth(args: argparse.Namespace) -> int:
    from chaosmind.collab.errors import PlatformError
    from chaosmind.collab.service import PlatformService
    db_path = (getattr(args, "db", None)
               or os.environ.get("CHAOSMIND_PLATFORM_DB")
               or os.environ.get("CHAOSMIND_DB_PATH")
               or "chaosmind_platform.db")
    action = getattr(args, "auth_action", None)
    service = PlatformService(db_path=db_path)
    try:
        if action == "issue-reset-token":
            result = service.issue_password_reset_token(args.user)
            print("reset token: %s" % result["token"])
            print("user: %s" % result["username"])
            print("expires_in_seconds: %s" % result["expires_in_seconds"])
            return 0
        if action == "reset-password":
            result = service.reset_password(args.token, args.new_password)
            print("password reset; sessions revoked: %s"
                  % result["sessions_revoked"])
            return 0
        print("Error: unknown auth action: %s" % action, file=sys.stderr)
        return 2
    except PlatformError as exc:
        print("Error: [%s] %s" % (exc.code, exc.message), file=sys.stderr)
        return 1
    except (ValueError, TypeError, OSError) as exc:
        print("Error: %s" % exc, file=sys.stderr)
        return 1
    finally:
        service.close()



def cmd_secrets_rotate(args: argparse.Namespace) -> int:
    from chaosmind.collab.db import Database
    from chaosmind.collab.security import rotate_sealed_secrets

    db_path = (getattr(args, "db", None)
               or os.environ.get("CHAOSMIND_PLATFORM_DB")
               or os.environ.get("CHAOSMIND_DB_PATH")
               or "chaosmind_platform.db")
    dry_run = bool(getattr(args, "dry_run", False))
    db = Database(db_path)
    try:
        result = rotate_sealed_secrets(db, dry_run=dry_run)
        print("read=%d resealed=%d failed=%d"
              % (result["read"], result["resealed"], result["failed"]))
        return 0 if result["failed"] == 0 else 1
    except Exception as exc:
        print("Error: %s" % exc, file=sys.stderr)
        return 1
    finally:
        db.close()





def cmd_init(args: argparse.Namespace) -> int:
    import os

    from chaosmind.collab.db import Database
    from chaosmind.collab.migrations import MIGRATIONS

    db_path = _db_path_from_args(args)
    code_version = max(version for version, _, _ in MIGRATIONS)

    if os.path.exists(db_path) and not getattr(args, "force", False):
        print("init failed: database already exists")
        return 1

    if os.path.exists(db_path) and getattr(args, "force", False):
        os.remove(db_path)
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = db_path + suffix
            if os.path.exists(sidecar):
                os.remove(sidecar)

    db = Database(db_path)
    try:
        version = db.schema_version()
    finally:
        db.close()

    print("initialised %s schema %d" % (db_path, version))
    if version != code_version:
        print("init failed: schema %d does not match %d" % (version, code_version))
        return 1
    return 0


def cmd_housekeeping(args: argparse.Namespace) -> int:
    import os

    from chaosmind.collab.housekeeping import run_housekeeping

    db_path = _db_path_from_args(args)
    dry_run = bool(getattr(args, "dry_run", False))
    keep_audit_days = getattr(args, "keep_audit_days", None)

    try:
        result = run_housekeeping(
            db_path, dry_run=dry_run, keep_audit_days=keep_audit_days)
    except FileNotFoundError as exc:
        print("housekeeping failed: %s" % exc)
        return 1
    except ValueError as exc:
        print("housekeeping failed: %s" % exc)
        return 1
    except Exception as exc:
        print("housekeeping failed: %s" % type(exc).__name__)
        return 1

    counts = result["counts"]
    # stable order
    for table in counts:
        print("%s: %d" % (table, counts[table]))
    print("total: %d" % result["total"])
    if result["dry_run"]:
        print("dry run: no changes made")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    import os
    import sqlite3

    from chaosmind.collab.db import Database
    from chaosmind.collab.mail import (
        MAIL_SMTP_HOST_ENV,
        MAIL_SMTP_PORT_ENV,
        MAIL_TRANSPORT_ENV,
    )
    from chaosmind.collab.migrations import MIGRATIONS
    from chaosmind.collab.security import local_master_key_source, rotate_sealed_secrets
    from chaosmind.collab.db import secure_sqlite_path
    from chaosmind.collab.key_manager import EnvKeyManager

    db_path = (getattr(args, "db", None)
               or os.environ.get("CHAOSMIND_PLATFORM_DB")
               or os.environ.get("CHAOSMIND_DB_PATH")
               or "chaosmind_platform.db")
    code_version = max(version for version, _, _ in MIGRATIONS)

    # Database schema check without triggering a migration or creating a file.
    db_version = 0
    not_initialised = not os.path.exists(db_path)
    if os.path.exists(db_path):
        try:
            raw_conn = sqlite3.connect(db_path)
            try:
                table_row = raw_conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                    "AND name = 'schema_migrations'"
                ).fetchone()
                if table_row is None:
                    db_version = 0
                else:
                    version_row = raw_conn.execute(
                        "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
                    ).fetchone()
                    db_version = int(version_row[0]) if version_row else 0
            finally:
                raw_conn.close()
        except Exception:
            db_version = 0
    if db_version == 0:
        not_initialised = True

    lines = []
    has_fail = False

    if not_initialised:
        lines.append("database: not initialised; run: inqoris init --db %s" % db_path)
        has_fail = True
    elif db_version == code_version:
        lines.append("database: ok schema %d/%d" % (db_version, code_version))
    else:
        lines.append("database: fail schema %d/%d" % (db_version, code_version))
        has_fail = True

    # Secrets check.
    if not_initialised:
        lines.append("secrets: skipped (database not initialised)")
    else:
        try:
            db = Database(db_path)
            try:
                result = rotate_sealed_secrets(db, dry_run=True)
            finally:
                db.close()
            read_count = result["read"]
            failed_count = result["failed"]
            if failed_count == 0:
                lines.append("secrets: ok read=%d failed=%d"
                             % (read_count, failed_count))
            else:
                lines.append("secrets: fail read=%d failed=%d"
                             % (read_count, failed_count))
                has_fail = True
        except Exception as exc:
            lines.append("secrets: fail %s" % type(exc).__name__)
            has_fail = True

    # Permission check for database files.
    try:
        permission_failures = secure_sqlite_path(db_path)
        if permission_failures:
            lines.append("permissions: fail " + "; ".join(permission_failures))
            has_fail = True
        else:
            lines.append("permissions: ok")
    except Exception as exc:
        lines.append("permissions: fail %s" % type(exc).__name__)
        has_fail = True

    # Key source check.
    try:
        key_ids = EnvKeyManager().list_key_ids()
        if key_ids:
            lines.append("key source: ok environment")
        else:
            source, key_path = local_master_key_source(db_path)
            if source == "user":
                lines.append("key source: ok user key file %s" % key_path)
            elif source == "legacy":
                lines.append("key source: warn legacy key file %s" % key_path)
            else:
                lines.append("key source: warn no local key file (new keys: %s)"
                             % key_path)
    except Exception:
        source, key_path = local_master_key_source(db_path)
        lines.append("key source: warn local key file %s" % key_path)

    # Email check.
    choice = os.environ.get(MAIL_TRANSPORT_ENV, "outbox").strip().lower()
    if not choice:
        choice = "outbox"
    if choice == "outbox":
        lines.append("email: ok outbox transport")
    elif choice == "smtp":
        host = os.environ.get(MAIL_SMTP_HOST_ENV, "").strip()
        port_raw = os.environ.get(MAIL_SMTP_PORT_ENV, "").strip()
        port = 0
        try:
            port = int(port_raw)
        except ValueError:
            port = 0
        if host and 1 <= port <= 65535:
            lines.append("email: ok smtp configured")
        else:
            lines.append("email: fail smtp settings incomplete")
            has_fail = True
    else:
        lines.append("email: fail unknown mail transport")
        has_fail = True

    # Secret backend check.
    try:
        import cryptography  # noqa: F401
        lines.append("secret backend: ok cryptography present")
    except ImportError:
        lines.append("secret backend: warn cryptography absent; using fallback")

    # Rate limiter check.
    lines.append("rate limiter: warn sqlite backend, single host only")

    # Sandbox check.
    lines.append("sandbox: warn disabled (no independently enforced isolation boundary)")

    for line in lines:
        print(line)
    if has_fail:
        print("not ready")
        return 1
    print("ready")
    return 0





def _db_path_from_args(args):
    import os
    return (getattr(args, "db", None)
            or os.environ.get("CHAOSMIND_PLATFORM_DB")
            or os.environ.get("CHAOSMIND_DB_PATH")
            or "chaosmind_platform.db")


def cmd_backup(args: argparse.Namespace) -> int:
    import os
    import sqlite3

    from chaosmind.collab.migrations import MIGRATIONS

    db_path = _db_path_from_args(args)
    out_path = args.out
    code_version = max(version for version, _, _ in MIGRATIONS)

    if not os.path.exists(db_path):
        print("backup failed: database file not found")
        return 1
    if os.path.exists(out_path) and not getattr(args, "force", False):
        print("backup failed: output already exists")
        return 1

    try:
        if os.path.exists(out_path) and getattr(args, "force", False):
            os.remove(out_path)
        src = sqlite3.connect(db_path)
        try:
            dst = sqlite3.connect(out_path)
            try:
                src.backup(dst)
                dst.commit()
                table_row = dst.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                    "AND name = 'schema_migrations'").fetchone()
                if table_row is None:
                    schema_version = 0
                else:
                    version_row = dst.execute(
                        "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
                    ).fetchone()
                    schema_version = int(version_row[0]) if version_row else 0
            finally:
                dst.close()
        finally:
            src.close()
        size = os.path.getsize(out_path)
        print("%s %d %d" % (out_path, size, schema_version))
        return 0
    except Exception:
        try:
            if os.path.exists(out_path):
                os.remove(out_path)
        except OSError:
            pass
        print("backup failed: %s" % type(Exception).__name__)
        return 1


def cmd_restore(args: argparse.Namespace) -> int:
    import datetime
    import os
    import sqlite3

    from chaosmind.collab.migrations import MIGRATIONS

    db_path = _db_path_from_args(args)
    from_path = args.from_path
    code_version = max(version for version, _, _ in MIGRATIONS)

    if not os.path.exists(from_path):
        print("restore failed: source file not found")
        return 1

    try:
        with open(from_path, "rb") as handle:
            header = handle.read(16)
    except OSError:
        print("restore failed: cannot read source")
        return 1
    if header != b"SQLite format 3\x00":
        print("restore failed: source is not a SQLite database")
        return 1

    try:
        src = sqlite3.connect("file:%s?mode=ro" % from_path, uri=True)
        try:
            table_row = src.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                "AND name = 'schema_migrations'").fetchone()
            if table_row is None:
                print("restore failed: source has no schema_migrations table")
                return 1
            version_row = src.execute(
                "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
            ).fetchone()
            source_version = int(version_row[0]) if version_row else 0
        finally:
            src.close()
    except Exception:
        print("restore failed: cannot read source schema")
        return 1

    if source_version != code_version:
        print("restore failed: schema version %d does not match %d"
              % (source_version, code_version))
        return 1

    has_tables = False
    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(db_path)
            try:
                tables = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name NOT LIKE 'sqlite_%'").fetchall()
                has_tables = bool(tables)
            finally:
                conn.close()
        except Exception:
            has_tables = False

    if has_tables and not getattr(args, "force", False):
        print("restore failed: target database already has tables")
        return 1

    safety_copy = None
    if has_tables and getattr(args, "force", False):
        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y%m%dT%H%M%SZ")
        safety_copy = "%s.pre-restore-%s" % (db_path, timestamp)
        try:
            src_conn = sqlite3.connect(db_path)
            try:
                dst_conn = sqlite3.connect(safety_copy)
                try:
                    src_conn.backup(dst_conn)
                    dst_conn.commit()
                finally:
                    dst_conn.close()
            finally:
                src_conn.close()
        except Exception:
            print("restore failed: cannot write safety copy")
            return 1

    # Replace the target file.
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = db_path + suffix
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                print("restore failed: cannot remove target")
                return 1

    try:
        src_conn = sqlite3.connect("file:%s?mode=ro" % from_path, uri=True)
        try:
            dst_conn = sqlite3.connect(db_path)
            try:
                src_conn.backup(dst_conn)
                dst_conn.commit()
            finally:
                dst_conn.close()
        finally:
            src_conn.close()
        if safety_copy is not None and os.path.exists(safety_copy):
            try:
                os.unlink(safety_copy)
            except OSError:
                pass
    except Exception:
        print("restore failed: cannot restore")
        return 1

    safety_text = "-"
    print("%s %d %s" % (db_path, code_version, safety_text))
    return 0



def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inqoris",
        description=("INQORIS — Collaborative Problem-Solving Infrastructure. "
                     "Synthetic software-diagnosis benchmark for experiment "
                     "selection."),
        epilog="Legacy command: chaosmind (compatibility alias).",
    )
    parser.add_argument("--version", "-V", action="version",
                        version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    version_parser = subparsers.add_parser(
        "version", help="Print the INQORIS version.")
    version_parser.set_defaults(func=cmd_version)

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

    secrets_parser = subparsers.add_parser(
        "secrets", help="Secret maintenance commands.")
    secrets_parser.add_argument("--db", default=None,
                                help="Platform SQLite database path.")
    secrets_sub = secrets_parser.add_subparsers(
        dest="secrets_action", required=True)

    def _secrets_common(leaf):
        leaf.add_argument("--db", default=argparse.SUPPRESS,
                          help="Platform SQLite database path.")
        leaf.set_defaults(func=cmd_secrets_rotate)
        return leaf

    secrets_rotate = _secrets_common(secrets_sub.add_parser(
        "rotate", help="Re-seal stored secrets under the current key."))
    secrets_rotate.add_argument("--dry-run", action="store_true",
                                help="Read and unseal without writing.")

    doctor_parser = subparsers.add_parser(
        "doctor", help="Check whether this install is ready to use.")
    doctor_parser.add_argument("--db", default=None,
                               help="Platform SQLite database path.")
    doctor_parser.set_defaults(func=cmd_doctor)

    init_parser = subparsers.add_parser(
        "init", help="Initialise the platform database.")
    init_parser.add_argument("--db", default=None,
                             help="Platform SQLite database path.")
    init_parser.add_argument("--force", action="store_true",
                             help="Overwrite an existing database.")
    init_parser.set_defaults(func=cmd_init)

    housekeeping_parser = subparsers.add_parser(
        "housekeeping", help="Clean up expired data.")
    housekeeping_parser.add_argument("--db", default=None,
                                     help="Platform SQLite database path.")
    housekeeping_parser.add_argument("--dry-run", action="store_true",
                                     help="Report counts without changing data.")
    housekeeping_parser.add_argument("--keep-audit-days", type=int, default=None,
                                     help="Delete audit/event rows older than N days.")
    housekeeping_parser.set_defaults(func=cmd_housekeeping)

    apikey_parser = subparsers.add_parser("apikey", help="Manage programmatic API keys.")
    apikey_sub = apikey_parser.add_subparsers(dest="apikey_command", required=True)

    apikey_create = apikey_sub.add_parser("create", help="Create an API key.")
    apikey_create.add_argument("--db", default=None)
    apikey_create.add_argument("--user", required=True, help="Owner email.")
    apikey_create.add_argument("--name", required=True, help="Key name.")
    apikey_create.add_argument("--scope", choices=["read", "write"], default="read")
    apikey_create.add_argument("--expires-days", type=int, default=None,
                              dest="expires_days")
    apikey_create.set_defaults(func=cmd_apikey_create)

    apikey_list = apikey_sub.add_parser("list", help="List API keys.")
    apikey_list.add_argument("--db", default=None)
    apikey_list.set_defaults(func=cmd_apikey_list)

    apikey_revoke = apikey_sub.add_parser("revoke", help="Revoke an API key.")
    apikey_revoke.add_argument("--db", default=None)
    apikey_revoke.add_argument("--prefix", default=None)
    apikey_revoke.add_argument("--name", default=None)
    apikey_revoke.set_defaults(func=cmd_apikey_revoke)

    backup_parser = subparsers.add_parser(
        "backup", help="Back up the platform database to a file.")
    backup_parser.add_argument("--out", required=True,
                              help="Output file path.")
    backup_parser.add_argument("--db", default=None,
                              help="Platform SQLite database path.")
    backup_parser.add_argument("--force", action="store_true",
                              help="Overwrite an existing output file.")
    backup_parser.set_defaults(func=cmd_backup)

    restore_parser = subparsers.add_parser(
        "restore", help="Restore the platform database from a backup file.")
    restore_parser.add_argument("--from", dest="from_path", required=True,
                               help="Source backup file path.")
    restore_parser.add_argument("--db", default=None,
                               help="Platform SQLite database path.")
    restore_parser.add_argument("--force", action="store_true",
                               help="Overwrite an existing target database.")
    restore_parser.set_defaults(func=cmd_restore)

    experiment_parser = subparsers.add_parser(
        "experiment",
        help="Manage Phase 14 experiments through the platform service.")
    experiment_parser.add_argument(
        "--actor", default=None, help="Acting user id.")
    experiment_parser.add_argument(
        "--db", default=None, help="Platform SQLite database path.")
    exp_sub = experiment_parser.add_subparsers(
        dest="experiment_action", required=True)

    def _exp_common(leaf):
        leaf.add_argument("--actor", default=argparse.SUPPRESS,
                          help="Acting user id.")
        leaf.add_argument("--db", default=argparse.SUPPRESS,
                          help="Platform SQLite database path.")
        leaf.set_defaults(func=cmd_experiment)
        return leaf

    exp_create = _exp_common(
        exp_sub.add_parser("create", help="Create an experiment."))
    exp_create.add_argument("--project", required=True)
    exp_create.add_argument("--investigation", required=True)
    exp_create.add_argument("--title", required=True)
    exp_create.add_argument("--objective", default=None)
    exp_create.add_argument("--hypothesis", default=None)
    exp_create.add_argument("--group", default=None)
    exp_create.add_argument("--strategy", default=None)
    exp_create.add_argument("--execution-mode", default=None)
    exp_create.add_argument("--inputs", default=None)
    exp_create.add_argument("--parameters", default=None)
    exp_create.add_argument("--criteria", default=None)
    exp_create.add_argument("--metrics", default=None)

    exp_list = _exp_common(
        exp_sub.add_parser("list", help="List experiments in a project."))
    exp_list.add_argument("--project", required=True)
    exp_list.add_argument("--investigation", default=None)
    exp_list.add_argument("--group", default=None)
    exp_list.add_argument("--state", default=None)
    exp_list.add_argument("--include-archived", action="store_true")

    exp_show = _exp_common(
        exp_sub.add_parser("show", help="Show one experiment."))
    exp_show.add_argument("experiment_id")

    exp_transition = _exp_common(
        exp_sub.add_parser("transition", help="Transition an experiment."))
    exp_transition.add_argument("experiment_id")
    exp_transition.add_argument("--to-state", required=True)
    exp_transition.add_argument("--reason", default=None)

    exp_run = _exp_common(
        exp_sub.add_parser("run", help="Start an experiment run."))
    exp_run.add_argument("experiment_id")
    exp_run.add_argument("--adapter", default=None)
    exp_run.add_argument("--timeout", type=float, default=None)

    exp_runs = _exp_common(
        exp_sub.add_parser("runs", help="List runs for an experiment."))
    exp_runs.add_argument("experiment_id")

    exp_compare = _exp_common(
        exp_sub.add_parser("compare", help="Compare completed runs."))
    exp_compare.add_argument("--project", required=True)
    exp_compare.add_argument("run_ids", nargs="+")
    exp_compare.add_argument("--metrics", default=None)

    exp_validate = _exp_common(
        exp_sub.add_parser("validate", help="Evaluate run criteria."))
    exp_validate.add_argument("run_id")

    exp_evidence = _exp_common(
        exp_sub.add_parser("evidence", help="Link a run to a hypothesis."))
    exp_evidence.add_argument("run_id")
    exp_evidence.add_argument("--hypothesis", required=True)
    exp_evidence.add_argument("--relation", required=True,
                              choices=("supports", "contradicts"))
    exp_evidence.add_argument("--note", default=None)

    agent_parser = subparsers.add_parser(
        "agent",
        help="Register agents and run Phase 15 orchestrations.")
    agent_parser.add_argument("--actor", default=None, help="Acting user id.")
    agent_parser.add_argument("--db", default=None,
                              help="Platform SQLite database path.")
    agent_sub = agent_parser.add_subparsers(dest="agent_action",
                                            required=True)

    def _agent_common(leaf):
        leaf.add_argument("--actor", default=argparse.SUPPRESS,
                          help="Acting user id.")
        leaf.add_argument("--db", default=argparse.SUPPRESS,
                          help="Platform SQLite database path.")
        leaf.set_defaults(func=cmd_agent)
        return leaf

    a_register = _agent_common(agent_sub.add_parser(
        "register", help="Register a specialist agent."))
    a_register.add_argument("--name", required=True)
    a_register.add_argument("--role", required=True,
                            choices=("researcher", "analyst", "experimenter",
                                     "critic", "synthesizer"))
    a_register.add_argument("--agent-version", default="1")
    a_register.add_argument("--description", default=None)
    a_register.add_argument("--capabilities", nargs="*", default=None)
    a_register.add_argument("--task-types", nargs="*", default=None)
    a_register.add_argument("--domains", nargs="*", default=None)
    a_register.add_argument("--permissions", nargs="*", default=None)
    a_register.add_argument("--adapter", default=None)
    a_register.add_argument("--model-id", default=None)
    a_register.add_argument("--limits", default=None)

    a_list = _agent_common(agent_sub.add_parser("list", help="List agents."))
    a_list.add_argument("--role", dest="role_filter", default=None)
    a_list.add_argument("--status", default=None)

    a_show = _agent_common(agent_sub.add_parser("show", help="Show one agent."))
    a_show.add_argument("agent_id")

    a_match = _agent_common(agent_sub.add_parser(
        "match", help="Match agents to a task type."))
    a_match.add_argument("--task-type", required=True)
    a_match.add_argument("--domain", default=None)
    a_match.add_argument("--role", dest="role_filter", default=None)
    a_match.add_argument("--capabilities", nargs="*", default=None)

    a_orch = _agent_common(agent_sub.add_parser(
        "orchestrate", help="Create a multi-agent orchestration run."))
    a_orch.add_argument("--project", required=True)
    a_orch.add_argument("--objective", required=True)
    a_orch.add_argument("--investigation", default=None)
    a_orch.add_argument("--context", default=None)
    a_orch.add_argument("--evidence", default=None)
    a_orch.add_argument("--claims", default=None)
    a_orch.add_argument("--domain", default=None)
    a_orch.add_argument("--seed", type=int, default=0)
    a_orch.add_argument("--limits", default=None)
    a_orch.add_argument("--no-synthesis", action="store_true")

    a_runs = _agent_common(agent_sub.add_parser(
        "runs", help="List orchestration runs."))
    a_runs.add_argument("--project", default=None)
    a_runs.add_argument("--status", default=None)

    a_run = _agent_common(agent_sub.add_parser(
        "run", help="Execute a run to completion."))
    a_run.add_argument("run_id")
    a_run.add_argument("--max-steps", type=int, default=None)

    a_step = _agent_common(agent_sub.add_parser(
        "step", help="Execute one scheduling step."))
    a_step.add_argument("run_id")

    a_status = _agent_common(agent_sub.add_parser(
        "status", help="Show one orchestration run."))
    a_status.add_argument("run_id")

    a_tasks = _agent_common(agent_sub.add_parser(
        "tasks", help="List tasks of a run."))
    a_tasks.add_argument("run_id")

    a_events = _agent_common(agent_sub.add_parser(
        "events", help="List the append-only execution history."))
    a_events.add_argument("run_id")

    a_messages = _agent_common(agent_sub.add_parser(
        "messages", help="List structured messages of a run."))
    a_messages.add_argument("run_id")
    a_messages.add_argument("--kind", default=None)
    a_messages.add_argument("--task", default=None)

    a_message = _agent_common(agent_sub.add_parser(
        "message", help="Post a structured message to a run."))
    a_message.add_argument("run_id")
    a_message.add_argument("--kind", required=True)
    a_message.add_argument("--payload", default=None)
    a_message.add_argument("--task", default=None)
    a_message.add_argument("--sender-type", default="user")
    a_message.add_argument("--sender-id", default=None)

    a_findings = _agent_common(agent_sub.add_parser(
        "findings", help="List findings of a run."))
    a_findings.add_argument("run_id")
    a_findings.add_argument("--status", default=None)

    a_challenges = _agent_common(agent_sub.add_parser(
        "challenges", help="List challenges of a run."))
    a_challenges.add_argument("run_id")
    a_challenges.add_argument("--status", default=None)

    a_resolve = _agent_common(agent_sub.add_parser(
        "resolve", help="Resolve a challenge with a decision."))
    a_resolve.add_argument("challenge_id")
    a_resolve.add_argument("--decision", required=True,
                          choices=("accepted", "rejected", "unresolved"))
    a_resolve.add_argument("--resolution", required=True)
    a_resolve.add_argument("--evidence", default=None)

    a_cancel = _agent_common(agent_sub.add_parser(
        "cancel", help="Cancel a run."))
    a_cancel.add_argument("run_id")
    a_cancel.add_argument("--reason", default=None)

    a_resume = _agent_common(agent_sub.add_parser(
        "resume", help="Resume a paused or failed run."))
    a_resume.add_argument("run_id")
    a_resume.add_argument("--reason", default=None)

    a_synth = _agent_common(agent_sub.add_parser(
        "synthesize", help="Rebuild the synthesized result."))
    a_synth.add_argument("run_id")

    a_result = _agent_common(agent_sub.add_parser(
        "result", help="Show the structured result."))
    a_result.add_argument("run_id")

    a_report = _agent_common(agent_sub.add_parser(
        "report", help="Show the human-readable report."))
    a_report.add_argument("run_id")

    executions_parser = subparsers.add_parser(
        "executions", aliases=["execution"],
        help="List, show, retry and run workflow executions from the command line.")
    executions_parser.add_argument(
        "--db", default=None, help="Platform SQLite database path.")
    exec_sub = executions_parser.add_subparsers(
        dest="executions_action", required=True)

    def _exec_common(leaf):
        leaf.add_argument("--db", default=argparse.SUPPRESS,
                          help="Platform SQLite database path.")
        leaf.set_defaults(func=cmd_executions)
        return leaf

    ex_list = _exec_common(exec_sub.add_parser(
        "list", help="List executions in a project."))
    ex_list.add_argument("--project", required=True)
    ex_list.add_argument("--status", default=None)
    ex_list.add_argument("--limit", default="50")

    ex_show = _exec_common(exec_sub.add_parser(
        "show", help="Show one execution and its request, result and error."))
    ex_show.add_argument("execution_id")

    ex_retry = _exec_common(exec_sub.add_parser(
        "retry", help="Retry a failed execution."))
    ex_retry.add_argument("execution_id", nargs="?")
    ex_retry.add_argument("--id", dest="execution_id",
                          help="Execution id to retry.")
    ex_retry.add_argument("--confirm", action="store_true",
                          help="Confirm retry of an unknown execution.")

    ex_run_once = _exec_common(exec_sub.add_parser(
        "run-once", help="Run the worker once for queued executions."))
    ex_run_once.add_argument("--project", required=True)
    ex_run_once.add_argument("--threads", default=None)
    ex_run_once.add_argument("--limit", default=None)

    worker_parser = subparsers.add_parser(
        "worker", help="Run the background workflow execution worker.")
    worker_parser.add_argument(
        "action", nargs="?", default=None, choices=["start", "status", "stop"],
        help="Service action: start, status or stop.")
    worker_parser.add_argument("--db", default=None)
    worker_parser.add_argument("--interval", type=float, default=None,
                               help="Worker poll interval seconds.")
    worker_parser.add_argument("--threads", type=int, default=None)
    worker_parser.add_argument("--project", default=None)
    worker_parser.add_argument("--once", action="store_true")
    worker_parser.set_defaults(func=cmd_worker)

    auth_parser = subparsers.add_parser(
        "auth", help="Operator account maintenance commands.")
    auth_parser.add_argument("--db", default=None,
                             help="Platform SQLite database path.")
    auth_sub = auth_parser.add_subparsers(dest="auth_action", required=True)

    def _auth_common(leaf):
        leaf.add_argument("--db", default=argparse.SUPPRESS,
                          help="Platform SQLite database path.")
        leaf.set_defaults(func=cmd_auth)
        return leaf

    auth_issue = _auth_common(auth_sub.add_parser(
        "issue-reset-token",
        help="Issue a single-use password reset token for one user."))
    auth_issue.add_argument("--user", required=True,
                            help="Username or email of the account.")

    auth_reset = _auth_common(auth_sub.add_parser(
        "reset-password",
        help="Apply a reset token and set a new password."))
    auth_reset.add_argument("--token", required=True)
    auth_reset.add_argument("--new-password", required=True)

    plan_parser = subparsers.add_parser(
        "plan", help="Show or change the paid plan definition.")
    plan_parser.add_argument("--db", default=None,
                             help="Platform SQLite database path.")
    plan_sub = plan_parser.add_subparsers(dest="plan_command", required=True)

    plan_show = plan_sub.add_parser("show", help="Show the paid plan.")
    plan_show.add_argument("--db", default=argparse.SUPPRESS,
                           help="Platform SQLite database path.")
    plan_show.add_argument("--json", action="store_true",
                           help="Print plan as JSON.")
    plan_show.set_defaults(func=cmd_plan)

    plan_set = plan_sub.add_parser("set", help="Change the paid plan.")
    plan_set.add_argument("--db", default=argparse.SUPPRESS,
                          help="Platform SQLite database path.")
    plan_set.add_argument("--id", default="free",
                          help="Plan id to change (default: starter).")
    plan_set.add_argument("--name", default=None, help="Display name.")
    plan_set.add_argument("--description", default=None, help="Short description.")
    plan_set.add_argument("--price", type=float, default=None,
                          help="Price amount (positive number).")
    plan_set.add_argument("--currency", default=None,
                          help="Three-letter currency code.")
    plan_set.add_argument("--period", choices=("month", "year"), default=None,
                          help="Billing period.")
    plan_set.add_argument("--introductory", action=argparse.BooleanOptionalAction,
                          default=None, help="Introductory price flag.")
    plan_set.add_argument("--max-api-keys", type=int, dest="max_api_keys",
                          default=None, help="Maximum API keys.")
    plan_set.add_argument("--max-seats", type=int, dest="max_seats",
                          default=None, help="Maximum seats per organization.")
    plan_set.add_argument("--max-operations-per-month", type=int,
                          dest="max_operations_per_month", default=None,
                          help="Maximum operations per month.")
    plan_set.set_defaults(func=cmd_plan)

    subscription_parser = subparsers.add_parser(
        "subscription", help="Manage organisation subscriptions (test mode only).")
    subscription_parser.add_argument("--db", default=None,
                                     help="Platform SQLite database path.")
    subscription_sub = subscription_parser.add_subparsers(
        dest="subscription_command", required=True)

    subscription_show = subscription_sub.add_parser(
        "show", help="Show an organisation subscription.")
    subscription_show.add_argument("--db", default=argparse.SUPPRESS,
                                   help="Platform SQLite database path.")
    subscription_show.add_argument("--org", required=True,
                                    help="Organization id or slug.")
    subscription_show.add_argument("--json", action="store_true",
                                   help="Print subscription as JSON.")
    subscription_show.set_defaults(func=cmd_subscription)

    subscription_activate = subscription_sub.add_parser(
        "activate", help="Activate a test-mode subscription.")
    subscription_activate.add_argument("--db", default=argparse.SUPPRESS,
                                       help="Platform SQLite database path.")
    subscription_activate.add_argument("--org", required=True,
                                        help="Organization id or slug.")
    subscription_activate.add_argument("--test-mode", dest="test_mode",
                                       action="store_true",
                                       help="Required. Runs in TEST MODE only; no money moves.")
    subscription_activate.set_defaults(func=cmd_subscription)

    subscription_cancel = subscription_sub.add_parser(
        "cancel", help="Cancel an active test-mode subscription.")
    subscription_cancel.add_argument("--db", default=argparse.SUPPRESS,
                                     help="Platform SQLite database path.")
    subscription_cancel.add_argument("--org", required=True,
                                      help="Organization id or slug.")
    subscription_cancel.set_defaults(func=cmd_subscription)

    subscription_list = subscription_sub.add_parser(
        "list", help="List subscriptions.")
    subscription_list.add_argument("--db", default=argparse.SUPPRESS,
                                    help="Platform SQLite database path.")
    subscription_list.add_argument("--json", action="store_true",
                                   help="Print subscriptions as JSON.")
    subscription_list.set_defaults(func=cmd_subscription)

    leads_parser = subparsers.add_parser(
        "leads", help="Read landing-page lead sign-ups.")
    leads_parser.add_argument("--db", default=None,
                             help="Path to the platform database.")
    leads_sub = leads_parser.add_subparsers(
        dest="leads_command", required=True)
    leads_list = leads_sub.add_parser("list", help="List lead sign-ups.")
    leads_list.add_argument("--db", default=argparse.SUPPRESS,
                            help="Path to the platform database.")
    leads_list.add_argument("--json", action="store_true",
                            help="Print leads as JSON.")
    leads_list.set_defaults(func=cmd_leads)

    return parser


def cmd_apikey_create(args: argparse.Namespace) -> int:
    from chaosmind.collab.service import PlatformService
    from chaosmind.collab.errors import PlatformError
    db_path = _db_path_from_args(args)
    service = PlatformService(db_path=db_path)
    try:
        result = service.create_api_key(
            actor_id=None, user_email=args.user, name=args.name,
            scope=args.scope, expires_days=args.expires_days)
    except PlatformError as exc:
        print("apikey create failed: %s" % exc)
        service.close()
        return 1
    except Exception as exc:
        print("apikey create failed: %s" % type(exc).__name__)
        service.close()
        return 1
    print("API key (shown once): %s" % result["key"])
    print("prefix: %s" % result["prefix"])
    print("name: %s" % result["name"])
    print("scope: %s" % result["scope"])
    if result["expires_at"]:
        print("expires: %s" % result["expires_at"])
    service.close()
    return 0


def cmd_apikey_list(args: argparse.Namespace) -> int:
    from chaosmind.collab.service import PlatformService
    db_path = _db_path_from_args(args)
    service = PlatformService(db_path=db_path)
    keys = service.list_api_keys()
    if not keys:
        print("no api keys")
        service.close()
        return 0
    for k in keys:
        print("%s %s owner=%s scope=%s created=%s expires=%s last_used=%s" % (
            k["name"], k["prefix"], k["owner"], k["scope"], k["created_at"],
            k["expires_at"] if k["expires_at"] else "-", k["last_used_at"] if k["last_used_at"] else "-"))
    service.close()
    return 0


def cmd_apikey_revoke(args: argparse.Namespace) -> int:
    from chaosmind.collab.service import PlatformService
    from chaosmind.collab.errors import PlatformError
    db_path = _db_path_from_args(args)
    service = PlatformService(db_path=db_path)
    prefix = getattr(args, "prefix", None)
    name = getattr(args, "name", None)
    try:
        count = service.revoke_api_key(prefix=prefix, name=name)
    except PlatformError as exc:
        print("apikey revoke failed: %s" % exc)
        service.close()
        return 1
    except Exception as exc:
        print("apikey revoke failed: %s" % type(exc).__name__)
        service.close()
        return 1
    print("revoked %d key(s)" % count)
    service.close()
    return 0



def cmd_plan(args: argparse.Namespace) -> int:
    import os

    from chaosmind.collab.db import Database
    from chaosmind.collab.plans import (
        DEFAULT_PLAN_ID, get_plan, list_plans, update_plan,
        VALID_BILLING_PERIODS)

    db_path = _db_path_from_args(args)
    action = getattr(args, "plan_command", None)
    try:
        db = Database(db_path)
    except Exception as exc:
        print("plan failed: %s" % type(exc).__name__)
        return 1
    try:
        if action == "show":
            plans = list_plans(db)
            if getattr(args, "json", False):
                import json
                print(json.dumps({"plans": plans}, indent=2, sort_keys=True))
            else:
                for plan in plans:
                    print(plan["name"])
                    print(plan["description"])
                    intro = " (introductory)" if plan["introductory"] else ""
                    print("Price: %.2f %s / %s%s" % (
                        plan["price_amount"], plan["currency"],
                        plan["billing_period"], intro))
                    limits = plan.get("limits") or {}
                    if limits:
                        print("Limits: " + ", ".join(
                            "%s=%s" % (k, v) for k, v in sorted(limits.items())))
            return 0
        if action == "set":
            plan_id = getattr(args, "id", None) or DEFAULT_PLAN_ID
            try:
                updated = update_plan(
                    db,
                    plan_id=plan_id,
                    name=getattr(args, "name", None),
                    description=getattr(args, "description", None),
                    price_amount=getattr(args, "price", None),
                    currency=getattr(args, "currency", None),
                    billing_period=getattr(args, "period", None),
                    introductory=getattr(args, "introductory", None),
                    max_api_keys=getattr(args, "max_api_keys", None),
                    max_seats=getattr(args, "max_seats", None),
                    max_operations_per_month=getattr(
                        args, "max_operations_per_month", None),
                )
            except Exception as exc:
                print("plan set failed: %s" % exc)
                return 1
            print("updated %s: %.2f %s / %s" % (
                updated["name"], updated["price_amount"], updated["currency"],
                updated["billing_period"]))
            return 0
        print("plan failed: unknown action %r" % action)
        return 1
    finally:
        db.close()


def cmd_leads(args: argparse.Namespace) -> int:
    import json

    from chaosmind.collab.service import PlatformService

    db_path = _db_path_from_args(args)
    svc = PlatformService(db_path=db_path)
    try:
        rows = svc.list_leads()
    except Exception as exc:
        print("leads failed: %s" % type(exc).__name__)
        svc.close()
        return 1
    finally:
        try:
            svc.close()
        except Exception:
            pass
    if getattr(args, "json", False):
        print(json.dumps({"leads": rows, "count": len(rows)},
                        indent=2, sort_keys=True))
        return 0
    print("count: %d" % len(rows))
    for row in rows:
        print("%s  %s  %s" % (
            row["email"], row["created_at"], row["consent_version"]))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


def cmd_subscription(args):
    import json

    from chaosmind.collab.service import PlatformService

    db_path = _db_path_from_args(args)
    svc = PlatformService(db_path=db_path)
    try:
        command = getattr(args, "subscription_command", None)
        if command == "show":
            org = getattr(args, "org", None)
            sub = svc.get_subscription(None, org)
            if getattr(args, "json", False):
                print(json.dumps(sub, indent=2, sort_keys=True, default=str))
                return 0
            if sub is None:
                print("no subscription for %s" % org)
                return 0
            print("subscription %s: %s TEST MODE=%s price=%.2f %s" % (
                org, sub.get("status"), "yes" if sub.get("test_mode") else "no",
                sub.get("price_amount", 0.0), sub.get("currency")))
            return 0
        if command == "activate":
            if not getattr(args, "test_mode", False):
                print("subscription activate failed: --test-mode is required")
                return 1
            org = getattr(args, "org", None)
            try:
                sub = svc.activate_subscription(None, org, test_mode=True)
            except Exception as exc:
                print("subscription activate failed: %s" % exc)
                return 1
            print("activated TEST MODE subscription for %s: %s" % (
                org, sub.get("status")))
            return 0
        if command == "cancel":
            org = getattr(args, "org", None)
            try:
                sub = svc.cancel_subscription(None, org)
            except Exception as exc:
                print("subscription cancel failed: %s" % exc)
                return 1
            print("cancelled TEST MODE subscription for %s: %s" % (
                org, sub.get("status")))
            return 0
        if command == "list":
            rows = svc.list_subscriptions()
            if getattr(args, "json", False):
                print(json.dumps({"subscriptions": rows, "count": len(rows)},
                                 indent=2, sort_keys=True, default=str))
                return 0
            print("count: %d" % len(rows))
            for row in rows:
                print("%s  %s  TEST MODE=%s  %.2f %s" % (
                    row.get("org_id"), row.get("status"),
                    "yes" if row.get("test_mode") else "no",
                    row.get("price_amount", 0.0), row.get("currency")))
            return 0
        print("subscription failed: unknown command %r" % command)
        return 1
    finally:
        try:
            svc.close()
        except Exception:
            pass

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

