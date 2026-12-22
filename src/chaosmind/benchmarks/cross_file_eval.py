"""Evaluate cross-file reasoning against Phase 6.6 and a structural baseline.

Both engines run in separate processes on the same source-only snapshot.
Ground truth is loaded only after all engine outputs exist.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence

from chaosmind.analysis.source import analyze_project
from chaosmind.benchmarks.static_eval import (RANDOM_SEEDS, discover_source_files,
                                              random_ranking, rank_metrics,
                                              structural_ranking)
from chaosmind.domains.software_debugging.diagnosis import build_diagnosis
from chaosmind.parsing.test_results import TestResult

ALLOWED_KEYS = frozenset({"case_id", "snapshot_root", "source_files"})
KINDS = {"defect", "clean", "ambiguous"}
ENGINES = {"phase66": "chaosmind.analysis.static_reasoning",
           "cross_file": "chaosmind.analysis.cross_file"}


def _read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path: str, payload: Any) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _contract_hash(payload: Dict[str, Any]) -> str:
    canonical = dict(payload)
    canonical["snapshot_root"] = "."
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def fixture_hash(fixtures_root: str) -> str:
    digest = hashlib.sha256()
    root = os.path.abspath(fixtures_root)
    for case_id in sorted(os.listdir(root)):
        program = os.path.join(root, case_id, "program")
        if not os.path.isdir(program):
            continue
        digest.update(case_id.encode("utf-8"))
        for relative in discover_source_files(program):
            digest.update(relative.encode("utf-8"))
            with open(os.path.join(program, *relative.split("/")), "rb") as handle:
                digest.update(handle.read())
    return digest.hexdigest()


def prepare(fixtures_root: str, work_dir: str) -> List[Dict[str, Any]]:
    fixtures_root = os.path.abspath(fixtures_root)
    cases = []
    for case_id in sorted(os.listdir(fixtures_root)):
        program = os.path.join(fixtures_root, case_id, "program")
        if not os.path.isdir(program):
            continue
        sources = discover_source_files(program)
        if not sources:
            raise ValueError(f"{case_id}: no sources")
        snapshot = os.path.join(work_dir, "cases", case_id, "project")
        os.makedirs(snapshot, exist_ok=True)
        for relative in sources:
            destination = os.path.join(snapshot, *relative.split("/"))
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            shutil.copyfile(os.path.join(program, *relative.split("/")),
                            destination)
        payload = {"case_id": case_id, "snapshot_root": snapshot,
                   "source_files": sources}
        if set(payload) != ALLOWED_KEYS:
            raise AssertionError("unexpected engine input key")
        input_path = os.path.join(work_dir, "cases", case_id, "engine_input.json")
        _write_json(input_path, payload)
        cases.append({
            "case_id": case_id, "source_files": sources,
            "snapshot_root": snapshot, "engine_input": input_path,
            "outputs": {name: os.path.join(work_dir, "cases", case_id,
                                           f"{name}.json")
                        for name in ENGINES},
            "engine_input_sha256": _contract_hash(payload),
        })
    if not cases:
        raise ValueError("no cases found")
    return cases


def _run_engine(module: str, input_path: str, output_path: str) -> float:
    src_root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    env = dict(os.environ)
    env["PYTHONPATH"] = src_root + (os.pathsep + env["PYTHONPATH"]
                                    if env.get("PYTHONPATH") else "")
    started = time.perf_counter()
    proc = subprocess.run([sys.executable, "-m", module, input_path, output_path],
                          capture_output=True, text=True, env=env, cwd=src_root)
    duration = time.perf_counter() - started
    if proc.returncode != 0:
        raise RuntimeError(f"{module} failed: " + (proc.stderr or proc.stdout))
    return duration


def _load_ground_truth(path: str) -> Dict[str, Any]:
    data = _read_json(path)
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list):
        raise ValueError("ground truth must contain a cases list")
    by_id = {}
    for raw in cases:
        case_id = raw.get("case_id")
        if not isinstance(case_id, str):
            raise ValueError("ground truth case_id missing")
        if raw.get("kind") not in KINDS:
            raise ValueError(f"{case_id}: invalid kind")
        if case_id in by_id:
            raise ValueError(f"duplicate ground truth case: {case_id}")
        by_id[case_id] = raw
    return by_id


def _function_ranking(diagnosis: Dict[str, Any]) -> List[str]:
    ranking = []
    for candidate in diagnosis.get("candidates", []):
        if candidate.get("function"):
            ranking.append(f"{candidate['file']}::{candidate['function']}")
    return ranking


def _metrics(diagnosis: Dict[str, Any], gt_file: Optional[str],
             gt_function: Optional[str]) -> Dict[str, Any]:
    if diagnosis.get("abstain") or not diagnosis.get("file_ranking"):
        return {"predicted": False, "file": None, "function": None,
                "file_metrics": None, "function_metrics": None}
    files = diagnosis["file_ranking"]
    functions = _function_ranking(diagnosis)
    return {
        "predicted": True,
        "file": files[0] if files else None,
        "function": functions[0] if functions else None,
        "file_metrics": rank_metrics(files, gt_file) if gt_file else None,
        "function_metrics": (rank_metrics(functions, f"{gt_file}::{gt_function}")
                             if gt_file and gt_function else None),
    }


def _chaosmind_static(snapshot: str, files: Sequence[str],
                      gt_file: Optional[str]) -> Dict[str, Any]:
    analysis = analyze_project(snapshot, list(files), [])
    diagnosis = build_diagnosis(snapshot, analysis, TestResult(),
                                use_test_name_hints=False, blind_mode=True)
    return {"predicted": False, "abstain": bool(diagnosis["abstain"]),
            "reason": diagnosis["reason"], "file_metrics": None}


def score(cases: List[Dict[str, Any]], ground_truth_path: str, split: str,
          timings: Dict[str, Dict[str, float]],
          fixture_digest: str) -> Dict[str, Any]:
    truth = _load_ground_truth(ground_truth_path)
    prepared_ids = {case["case_id"] for case in cases}
    if set(truth) != prepared_ids:
        raise ValueError("ground truth mismatch: missing=%s unknown=%s"
                         % (sorted(set(truth) - prepared_ids),
                            sorted(prepared_ids - set(truth))))

    rows = []
    for case in cases:
        case_id = case["case_id"]
        gt = truth[case_id]
        gt_file = gt.get("defect_file")
        gt_function = gt.get("defect_function")
        phase66 = _read_json(case["outputs"]["phase66"])
        cross = _read_json(case["outputs"]["cross_file"])

        structural_files, structural_scores = structural_ranking(
            case["snapshot_root"], case["source_files"])
        rows.append({
            "case_id": case_id,
            "kind": gt["kind"],
            "category": gt.get("category", ""),
            "ground_truth": {"defect_file": gt_file,
                             "defect_function": gt_function},
            "source_files": case["source_files"],
            "engine_input_sha256": case["engine_input_sha256"],
            "output_hashes": {name: _sha256_file(path)
                              for name, path in case["outputs"].items()},
            "timings_seconds": timings.get(case_id, {}),
            "cross_file": {
                "abstain": bool(cross.get("abstain")),
                "reason": cross.get("reason", ""),
                "file_ranking": cross.get("file_ranking", []),
                "function_ranking": _function_ranking(cross),
                "evidence_types": sorted({item["evidence_type"]
                                          for item in cross.get("evidence", [])}),
                "chains": cross.get("chains", []),
                "graph": cross.get("graph"),
                "metrics": _metrics(cross, gt_file, gt_function),
            },
            "phase66": {
                "abstain": bool(phase66.get("abstain")),
                "file_ranking": phase66.get("file_ranking", []),
                "function_ranking": _function_ranking(phase66),
                "evidence_types": sorted({item["evidence_type"]
                                          for item in phase66.get("evidence", [])}),
                "metrics": _metrics(phase66, gt_file, gt_function),
            },
            "structural": {
                "predicted": True,
                "file_ranking": structural_files,
                "scores": structural_scores,
                "metrics": rank_metrics(structural_files, gt_file) if gt_file else None,
            },
            "chaosmind_static": _chaosmind_static(
                case["snapshot_root"], case["source_files"], gt_file),
        })

    def aggregate(method: str) -> Dict[str, Any]:
        defect = [row for row in rows if row["kind"] == "defect"]
        clean = [row for row in rows if row["kind"] == "clean"]
        ambiguous = [row for row in rows if row["kind"] == "ambiguous"]

        if method == "structural":
            def predicted(row): return row["structural"]["predicted"]
            def file_metrics(row): return row["structural"]["metrics"]
            def function_metrics(row): return None
        elif method == "cross_file":
            def predicted(row): return row["cross_file"]["metrics"]["predicted"]
            def file_metrics(row): return row["cross_file"]["metrics"]["file_metrics"]
            def function_metrics(row): return row["cross_file"]["metrics"]["function_metrics"]
        elif method == "phase66":
            def predicted(row): return row["phase66"]["metrics"]["predicted"]
            def file_metrics(row): return row["phase66"]["metrics"]["file_metrics"]
            def function_metrics(row): return row["phase66"]["metrics"]["function_metrics"]
        else:
            def predicted(row): return False
            def file_metrics(row): return row["chaosmind_static"]["file_metrics"]
            def function_metrics(row): return None

        applicable = [row for row in defect if file_metrics(row)]
        top1 = sum(1 for row in defect if file_metrics(row) and file_metrics(row)["top1"])
        top3 = sum(1 for row in defect if file_metrics(row) and file_metrics(row)["top3"])
        rr = (round(sum(file_metrics(row)["reciprocal_rank"] for row in applicable)
                    / len(applicable), 6) if applicable else None)
        predictions = [row for row in rows if predicted(row)]
        correct = sum(1 for row in predictions
                      if file_metrics(row) and file_metrics(row)["top1"])
        function_cases = [row for row in defect if function_metrics(row)]
        function_top1 = sum(1 for row in function_cases
                            if function_metrics(row)["top1"])
        clean_predicted = sum(1 for row in clean if predicted(row))
        ambiguous_abstained = sum(1 for row in ambiguous if not predicted(row))
        return {
            "cases": len(rows),
            "predictions": len(predictions),
            "abstentions": len(rows) - len(predictions),
            "file_top1": top1,
            "file_top3": top3,
            "mean_reciprocal_rank": rr,
            "defect_cases": len(defect),
            "defect_recall": round(top1 / len(defect), 4) if defect else None,
            "defect_recall_wilson_95": _wilson(top1, len(defect)) if defect else None,
            "file_precision": round(correct / len(predictions), 4)
            if predictions else None,
            "function_top1": function_top1,
            "function_applicable": len(function_cases),
            "clean_cases": len(clean),
            "clean_false_positives": clean_predicted,
            "clean_false_positive_rate": round(clean_predicted / len(clean), 4)
            if clean else None,
            "ambiguous_cases": len(ambiguous),
            "ambiguous_correct_abstentions": ambiguous_abstained,
            "ambiguous_abstention_rate": round(ambiguous_abstained / len(ambiguous), 4)
            if ambiguous else None,
        }

    graph_totals = {"nodes": 0, "edges": 0, "unresolved_edges": 0,
                    "cycles": 0, "max_chain_length": 0}
    for row in rows:
        graph = row["cross_file"].get("graph") or {}
        for key in graph_totals:
            value = graph.get(key, 0) or 0
            if key == "cycles" and isinstance(value, list):
                value = len(value)
            if key == "max_chain_length":
                graph_totals[key] = max(graph_totals[key], value)
            else:
                graph_totals[key] += value
    return {
        "benchmark": "cross_file_reasoning_fixtures",
        "split": split,
        "sample_size": len(rows),
        "fixture_sha256": fixture_digest,
        "external_code_executed": False,
        "ground_truth_loaded_after_diagnosis": True,
        "random_seeds": list(RANDOM_SEEDS),
        "graph_totals": graph_totals,
        "cases": rows,
        "summary": {
            "cross_file": aggregate("cross_file"),
            "phase66": aggregate("phase66"),
            "structural": aggregate("structural"),
            "chaosmind_static": aggregate("chaosmind_static"),
        },
    }


def _wilson(successes: int, total: int, z: float = 1.96) -> Optional[List[float]]:
    if total == 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denominator
    return [round(max(0.0, centre - margin), 4),
            round(min(1.0, centre + margin), 4)]


def run(fixtures_root: str, ground_truth_path: str, work_dir: str,
        out_path: str, split: str) -> Dict[str, Any]:
    digest = fixture_hash(fixtures_root)
    cases = prepare(fixtures_root, work_dir)
    timings: Dict[str, Dict[str, float]] = {}
    for case in cases:
        timings[case["case_id"]] = {}
        for name, module in ENGINES.items():
            timings[case["case_id"]][name] = round(
                _run_engine(module, case["engine_input"],
                            case["outputs"][name]), 6)
    results = score(cases, ground_truth_path, split, timings, digest)
    _write_json(out_path, results)
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Evaluate cross-file reasoning on controlled fixtures.")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("run")
    cmd.add_argument("--fixtures", required=True)
    cmd.add_argument("--ground-truth", required=True)
    cmd.add_argument("--work-dir", required=True)
    cmd.add_argument("--out", required=True)
    cmd.add_argument("--split", default="dev")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    results = run(args.fixtures, args.ground_truth, args.work_dir,
                  args.out, args.split)
    print(json.dumps(results["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
