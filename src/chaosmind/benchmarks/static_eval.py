"""Reusable blind static benchmark evaluation.

Stages, each with a narrow input:

1. ``prepare``  reads the local manifest and copies only buggy source files
   into a clean snapshot. It writes an engine input with no ground truth,
   fixed-version files, test files, test names or diffs.
2. ``diagnose`` runs in a separate process and sees only the engine input.
3. ``score``   runs after the engine exits and only then loads ground truth.

Run:

    PYTHONPATH=src python -m chaosmind.benchmarks.static_eval run \\
        --manifest <local manifest.json> --base-dir <case folder> \\
        --out <results.json> --exclude pysnooper-1

The benchmark is BugsInPy. Its metadata stays local and is not copied into
the repository.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from chaosmind.analysis.safety import parse_source
from chaosmind.benchmarks.static_engine import ALLOWED_KEYS
from chaosmind.paths import PathContractError, canonical_repo_path, resolve_in_root

DEFAULT_EXCLUDES = ("pysnooper-1",)
_CASE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_IGNORED_DIRS = {".git", ".hg", ".svn", "__pycache__", ".pytest_cache",
                 ".mypy_cache", ".tox", "venv", ".venv", "env", "node_modules",
                 "build", "dist", ".idea", ".vscode", ".eggs"}
_TEST_DIRS = {"test", "tests", "testing"}
_TEST_FILES = {"test.py", "tests.py", "conftest.py"}
RANDOM_SEEDS = (6501, 6502, 6503, 6504, 6505)


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _engine_input_contract_hash(payload: Dict[str, Any]) -> str:
    """Hash the blind payload with the snapshot root replaced by '.'.

    The hash is identical across work directories and runs.
    """
    canonical = dict(payload)
    canonical["snapshot_root"] = "."
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _write_json(path: str, payload: Any) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)


def _read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _looks_like_test_path(relative: str) -> bool:
    parts = relative.split("/")
    base = parts[-1]
    if base in _TEST_DIRS:
        return True
    if any(part in _TEST_DIRS for part in parts[:-1]):
        return True
    return (base.startswith("test_") or base.endswith("_test.py")
            or base in _TEST_FILES)


def discover_source_files(root: str) -> List[str]:
    """List non-test Python files. Reads names only, never file content."""
    root = os.path.abspath(root)
    sources = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames
                             if d not in _IGNORED_DIRS and not _looks_like_test_path(d))
        for filename in sorted(filenames):
            if not filename.endswith(".py"):
                continue
            full = os.path.join(dirpath, filename)
            relative = canonical_repo_path(full, root)
            if _looks_like_test_path(relative):
                continue
            sources.append(relative)
    return sorted(sources)


def _manifest_cases(manifest_path: str) -> Dict[str, Any]:
    data = _read_json(manifest_path)
    if not isinstance(data, dict):
        raise ValueError("manifest must be a JSON object")
    if not isinstance(data.get("benchmark"), str) or not data["benchmark"].strip():
        raise ValueError("manifest.benchmark must be a non-empty string")
    if not isinstance(data.get("benchmark_revision"), str) or not data["benchmark_revision"].strip():
        raise ValueError("manifest.benchmark_revision must be a non-empty string")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("manifest.cases must be a non-empty list")
    by_id: Dict[str, Any] = {}
    for raw in cases:
        if not isinstance(raw, dict) or not isinstance(raw.get("case_id"), str):
            raise ValueError("every case must be an object with a case_id")
        if raw["case_id"] in by_id:
            raise ValueError(f"duplicate case_id: {raw['case_id']}")
        by_id[raw["case_id"]] = raw
    return data


def prepare(manifest_path: str, base_dir: str, work_dir: str,
            exclude: Iterable[str] = DEFAULT_EXCLUDES) -> Dict[str, Any]:
    """Create clean source snapshots and blind engine inputs."""
    data = _manifest_cases(manifest_path)
    excludes = set(exclude)
    prepared: List[Dict[str, Any]] = []
    excluded: List[Dict[str, str]] = []
    blocked: List[Dict[str, str]] = []

    cases_root = os.path.join(work_dir, "cases")
    os.makedirs(cases_root, exist_ok=True)

    for raw in data["cases"]:
        case_id = raw["case_id"]
        if case_id in excludes:
            excluded.append({"case_id": case_id,
                             "reason": "excluded before evaluation by the caller"})
            continue
        if not _CASE_ID_RE.match(case_id):
            blocked.append({"case_id": case_id, "reason": "unsafe case_id"})
            continue
        if not isinstance(raw.get("license"), str) or not raw["license"].strip():
            blocked.append({"case_id": case_id,
                            "reason": "no license recorded; usage not established"})
            continue
        if not isinstance(raw.get("buggy_root"), str) or not raw["buggy_root"].strip():
            blocked.append({"case_id": case_id, "reason": "buggy_root missing"})
            continue

        try:
            buggy_root = resolve_in_root(raw["buggy_root"], base_dir, must_exist=True)
        except PathContractError as exc:
            blocked.append({"case_id": case_id, "reason": f"invalid buggy_root: {exc}"})
            continue
        sources = discover_source_files(buggy_root)
        if not sources:
            blocked.append({"case_id": case_id, "reason": "no non-test Python sources"})
            continue

        case_dir = os.path.join(cases_root, case_id)
        snapshot_root = os.path.join(case_dir, "project")
        os.makedirs(snapshot_root, exist_ok=True)
        for relative in sources:
            source = resolve_in_root(relative, buggy_root, must_exist=True)
            destination = resolve_in_root(relative, snapshot_root)
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            shutil.copyfile(source, destination)

        engine_input = {
            "case_id": case_id,
            "project": raw.get("project", case_id),
            "snapshot_root": snapshot_root,
            "source_files": sources,
        }
        if set(engine_input) != ALLOWED_KEYS:
            raise AssertionError("engine input construction added unexpected keys")
        input_path = os.path.join(case_dir, "engine_input.json")
        output_path = os.path.join(case_dir, "diagnosis.json")
        _write_json(input_path, engine_input)

        prepared.append({
            "case_id": case_id,
            "project": engine_input["project"],
            "license": raw["license"],
            "repository_url": raw.get("repository_url", ""),
            "buggy_root": buggy_root,
            "source_files": sources,
            "snapshot_root": snapshot_root,
            "engine_input": input_path,
            "engine_output": output_path,
            "engine_input_sha256": _engine_input_contract_hash(engine_input),
        })

    _write_json(os.path.join(work_dir, "prepared.json"), {
        "prepared": prepared,
        "excluded": excluded,
        "blocked": blocked,
    })
    return {"prepared": prepared, "excluded": excluded, "blocked": blocked,
            "benchmark": data["benchmark"],
            "benchmark_revision": data["benchmark_revision"]}


def _run_engine(input_path: str, output_path: str) -> None:
    src_root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    env = dict(os.environ)
    env["PYTHONPATH"] = src_root + (os.pathsep + env["PYTHONPATH"]
                                    if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, "-m", "chaosmind.benchmarks.static_engine",
         input_path, output_path],
        capture_output=True, text=True, env=env, cwd=src_root,
    )
    if proc.returncode != 0:
        raise RuntimeError("engine process failed: " + (proc.stderr or proc.stdout))
    if not os.path.isfile(output_path):
        raise RuntimeError("engine produced no output")


def random_ranking(files: Sequence[str], seed: int) -> List[str]:
    import random
    ordered = list(files)
    random.Random(seed).shuffle(ordered)
    return ordered


def structural_ranking(root: str, files: Sequence[str]) -> Tuple[List[str], Dict[str, float]]:
    """Rank files by generic AST structure: inbound calls and imports.

    No project name, filename or defect pattern is used.
    """
    defined: Dict[str, set] = {}
    imports: Dict[str, List[str]] = {}
    calls: Dict[str, List[str]] = {}
    for relative in files:
        parsed = parse_source(root, relative)
        tree = parsed.tree
        if tree is None:
            defined[relative] = set()
            imports[relative] = []
            calls[relative] = []
            continue
        names = set()
        call_names: List[str] = []
        module_names: List[str] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
            elif isinstance(node, ast.Import):
                module_names.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    module_names.append(node.module)
            elif isinstance(node, ast.Call):
                target = None
                if isinstance(node.func, ast.Name):
                    target = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    target = node.func.attr
                if target:
                    call_names.append(target)
        defined[relative] = names
        imports[relative] = module_names
        calls[relative] = call_names

    scores = {relative: 0.0 for relative in files}
    for relative in files:
        for name in defined[relative]:
            for other in files:
                if other == relative:
                    continue
                scores[relative] += sum(1 for call in calls[other] if call == name)
    for other in files:
        for module in imports[other]:
            parts = module.split(".")
            for relative in files:
                if relative == other:
                    continue
                stem = os.path.basename(relative)[:-3]
                dotted = relative[:-3].replace("/", ".")
                if stem and (stem in parts or dotted.endswith(module)):
                    scores[relative] += 1.0

    ordered = sorted(files, key=lambda item: (-scores[item], item))
    return ordered, scores


def rank_metrics(ranking: Optional[Sequence[str]], target: str) -> Dict[str, Any]:
    if ranking is None:
        return {"top1": None, "top3": None, "rank": None,
                "reciprocal_rank": None, "applicable": False}
    rank = None
    for index, relative in enumerate(ranking, start=1):
        if relative == target:
            rank = index
            break
    return {
        "top1": rank == 1,
        "top3": rank is not None and rank <= 3,
        "rank": rank,
        "reciprocal_rank": (1.0 / rank) if rank else 0.0,
        "applicable": True,
    }


def score(manifest_path: str, base_dir: str, prepared: Dict[str, Any],
          seeds: Sequence[int] = RANDOM_SEEDS) -> Dict[str, Any]:
    """Load ground truth only after all engine outputs exist, then score."""
    data = _manifest_cases(manifest_path)
    raw_by_id = {raw["case_id"]: raw for raw in data["cases"]}
    cases: List[Dict[str, Any]] = []

    for item in prepared["prepared"]:
        case_id = item["case_id"]
        source_files = list(item["source_files"])
        diagnosis = _read_json(item["engine_output"])
        acceptable_case_ids = {case_id}
        if item.get("neutral_engine_case_id"):
            acceptable_case_ids.add(item["neutral_engine_case_id"])
        if diagnosis.get("case_id") not in acceptable_case_ids:
            raise ValueError(f"diagnosis case_id mismatch for {case_id}")

        ground_truth = raw_by_id[case_id]["ground_truth"]
        defect_file = canonical_repo_path(ground_truth["defect_file"],
                                          item["buggy_root"])
        defect_function = ground_truth.get("defect_function")
        defect_lines = list(ground_truth.get("defect_lines", []))
        engine_covers_defect = defect_file in source_files

        chaosmind_metrics = rank_metrics(
            [entry["file"] for entry in diagnosis["file_ranking"]]
            if diagnosis["status"] == "ranked" else None,
            defect_file)

        random_runs = []
        for seed in seeds:
            ranking = random_ranking(source_files, seed)
            random_runs.append({"seed": seed, "file_ranking": ranking,
                                "metrics": rank_metrics(ranking, defect_file)})
        random_metrics = {
            "trials": len(random_runs),
            "top1_hits": sum(1 for run in random_runs if run["metrics"]["top1"]),
            "top3_hits": sum(1 for run in random_runs if run["metrics"]["top3"]),
            "mean_reciprocal_rank": round(
                sum(run["metrics"]["reciprocal_rank"] for run in random_runs)
                / len(random_runs), 6),
            "ranks": [run["metrics"]["rank"] for run in random_runs],
            "seeds": [run["seed"] for run in random_runs],
        }
        structural_files, structural_scores = structural_ranking(
            item["snapshot_root"], source_files)

        case_result = {
            "case_id": case_id,
            "project": item["project"],
            "license": item["license"],
            "repository_url": item["repository_url"],
            "engine_input_sha256": item["engine_input_sha256"],
            "engine_output_sha256": _sha256_file(item["engine_output"]),
            "source_files": source_files,
            "ground_truth": {
                "defect_file": defect_file,
                "defect_function": defect_function,
                "defect_lines": defect_lines,
                "verification": ground_truth.get("verification", ""),
                "confidence": "static_diff_only",
                "line_anchors_are_approximate": case_id == "httpie-1",
            },
            "ground_truth_in_engine_input": False,
            "defect_file_in_engine_sources": engine_covers_defect,
            "chaosmind": {
                "status": diagnosis["status"],
                "reason": diagnosis["reason"],
                "file_ranking": [entry["file"] for entry in diagnosis["file_ranking"]],
                "component_ranking": diagnosis["component_ranking"],
                "records_count": diagnosis["records_count"],
                "metrics": chaosmind_metrics,
                "function_top1": None,
                "function_top1_reason": (
                    "engine abstained; no function was proposed" if diagnosis["abstain"]
                    else "function-level scoring not enabled"),
            },
            "baselines": {
                "random": {
                    "seeds": random_metrics["seeds"],
                    "rankings": {str(run["seed"]): run["file_ranking"]
                                 for run in random_runs},
                    "metrics": random_metrics,
                    "runs": random_runs,
                    "function_top1": None,
                    "function_top1_reason": "file-ranking baseline",
                },
                "structural": {
                    "method": "inbound AST calls and imports, higher is first",
                    "file_ranking": structural_files,
                    "scores": structural_scores,
                    "metrics": rank_metrics(structural_files, defect_file),
                    "function_top1": None,
                    "function_top1_reason": "file-ranking baseline",
                },
            },
        }
        if not engine_covers_defect:
            case_result["classification"] = "defect outside engine input"
        cases.append(case_result)

    def _summary(method: str) -> Dict[str, Any]:
        if method == "random":
            rows = [case["baselines"]["random"] for case in cases]
            trials = sum(row["metrics"]["trials"] for row in rows)
            return {
                "cases": len(cases),
                "trials": trials,
                "top1": sum(row["metrics"]["top1_hits"] for row in rows),
                "top3": sum(row["metrics"]["top3_hits"] for row in rows),
                "mean_reciprocal_rank": round(
                    sum(row["metrics"]["mean_reciprocal_rank"] * row["metrics"]["trials"]
                        for row in rows) / trials, 6) if trials else None,
            }
        rows = [case["chaosmind"] if method == "chaosmind"
                else case["baselines"][method] for case in cases]
        metrics = [row["metrics"] for row in rows]
        applicable = [m for m in metrics if m.get("applicable")]
        abstained = sum(1 for row in rows
                        if row.get("status") == "abstained")
        return {
            "cases": len(cases),
            "applicable_cases": len(applicable),
            "abstentions": abstained,
            "top1": sum(1 for m in applicable if m["top1"]),
            "top3": sum(1 for m in applicable if m["top3"]),
            "mean_reciprocal_rank": (
                round(sum(m["reciprocal_rank"] for m in applicable) / len(applicable), 6)
                if applicable else None),
        }

    return {
        "benchmark": prepared["benchmark"],
        "benchmark_revision": prepared["benchmark_revision"],
        "evaluation": {
            "type": "blind_static",
            "engine_input_scope": "buggy source snapshot, canonical paths, no tests",
            "external_code_executed": False,
            "ground_truth_loaded_after_diagnosis": True,
            "sample_size": len(cases),
            "sample_size_warning": (
                "Three cases only. Not enough for statistical significance."),
            "function_level_scoring": (
                "No method produced a function ranking; function-level metrics are null."),
        },
        "excluded_cases": prepared["excluded"],
        "blocked_cases": prepared["blocked"],
        "cases": cases,
        "summary": {
            "chaosmind": _summary("chaosmind"),
            "random": _summary("random"),
            "structural": _summary("structural"),
        },
    }


def run(manifest_path: str, base_dir: str, work_dir: str,
        out_path: str, exclude: Iterable[str] = DEFAULT_EXCLUDES) -> Dict[str, Any]:
    prepared = prepare(manifest_path, base_dir, work_dir, exclude=exclude)
    for item in prepared["prepared"]:
        _run_engine(item["engine_input"], item["engine_output"])
    results = score(manifest_path, base_dir, prepared)
    results["engine_input_hashes"] = {
        item["case_id"]: item["engine_input_sha256"]
        for item in prepared["prepared"]}
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    _write_json(out_path, results)
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Blind static benchmark evaluation on local project snapshots.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "run"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--manifest", required=True)
        cmd.add_argument("--base-dir", required=True)
        cmd.add_argument("--work-dir", required=True)
        cmd.add_argument("--exclude", action="append", default=[])
    run_parser = sub.choices["run"]
    run_parser.add_argument("--out", required=True)
    preview = sub.add_parser("score")
    preview.add_argument("--manifest", required=True)
    preview.add_argument("--base-dir", required=True)
    preview.add_argument("--work-dir", required=True)
    preview.add_argument("--out", required=True)
    preview.add_argument("--exclude", action="append", default=[])
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    excludes = tuple(args.exclude) if args.exclude else DEFAULT_EXCLUDES
    if args.command == "prepare":
        result = prepare(args.manifest, args.base_dir, args.work_dir, exclude=excludes)
        print(json.dumps({"prepared": len(result["prepared"]),
                          "excluded": len(result["excluded"]),
                          "blocked": len(result["blocked"])}, indent=2))
        return 0
    if args.command == "score":
        prepared_path = os.path.join(args.work_dir, "prepared.json")
        prepared = _read_json(prepared_path)
        results = score(args.manifest, args.base_dir, prepared)
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        _write_json(args.out, results)
        print(json.dumps(results["summary"], indent=2))
        return 0
    results = run(args.manifest, args.base_dir, args.work_dir, args.out,
                  exclude=excludes)
    print(json.dumps(results["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
