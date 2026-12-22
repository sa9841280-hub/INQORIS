"""Evaluation for the generic static reasoning engine.

The engine receives a source-only snapshot and never sees this module's
ground truth. Ground truth is loaded only after every engine output exists.

Run:

    PYTHONPATH=src python -m chaosmind.benchmarks.static_reasoning_eval run \\
        --fixtures tests/fixtures/static_reasoning/dev \\
        --ground-truth tests/fixtures/static_reasoning/ground_truth/dev.json \\
        --work-dir <temp work folder> --out <results.json>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence

from chaosmind.analysis.source import analyze_project
from chaosmind.benchmarks.static_eval import (RANDOM_SEEDS, discover_source_files,
                                              random_ranking, rank_metrics,
                                              structural_ranking)
from chaosmind.domains.software_debugging.diagnosis import build_diagnosis
from chaosmind.parsing.test_results import TestResult
from chaosmind.paths import canonical_repo_path

ALLOWED_ENGINE_KEYS = frozenset({"case_id", "snapshot_root", "source_files"})
KINDS = {"defect", "clean", "ambiguous"}


def _read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path: str, payload: Any) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)


def _sha256_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fixture_hash(fixtures_root: str) -> str:
    """Hash case layout and source bytes without reading ground truth."""
    digest = hashlib.sha256()
    for case_id in sorted(os.listdir(fixtures_root)):
        program = os.path.join(fixtures_root, case_id, "program")
        if not os.path.isdir(program):
            continue
        digest.update(case_id.encode("utf-8"))
        for relative in discover_source_files(program):
            digest.update(relative.encode("utf-8"))
            with open(os.path.join(program, relative), "rb") as handle:
                digest.update(handle.read())
    return digest.hexdigest()


def _contract_hash(payload: Dict[str, Any]) -> str:
    canonical = dict(payload)
    canonical["snapshot_root"] = "."
    return _sha256_bytes(json.dumps(canonical, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8"))


def prepare(fixtures_root: str, work_dir: str) -> Dict[str, Any]:
    fixtures_root = os.path.abspath(fixtures_root)
    cases = []
    for case_id in sorted(os.listdir(fixtures_root)):
        program = os.path.join(fixtures_root, case_id, "program")
        if not os.path.isdir(program):
            continue
        sources = discover_source_files(program)
        if not sources:
            raise ValueError(f"{case_id}: no source files")
        snapshot_root = os.path.join(work_dir, "cases", case_id, "project")
        os.makedirs(snapshot_root, exist_ok=True)
        for relative in sources:
            destination = os.path.join(snapshot_root, *relative.split("/"))
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            shutil.copyfile(os.path.join(program, *relative.split("/")), destination)
        payload = {"case_id": case_id, "snapshot_root": snapshot_root,
                   "source_files": sources}
        if set(payload) != ALLOWED_ENGINE_KEYS:
            raise AssertionError("engine input has unexpected keys")
        input_path = os.path.join(work_dir, "cases", case_id, "engine_input.json")
        output_path = os.path.join(work_dir, "cases", case_id, "diagnosis.json")
        _write_json(input_path, payload)
        cases.append({"case_id": case_id, "source_files": sources,
                      "snapshot_root": snapshot_root,
                      "engine_input": input_path, "engine_output": output_path,
                      "engine_input_sha256": _contract_hash(payload)})
    if not cases:
        raise ValueError("no cases found")
    return {"cases": cases}


def _run_engine(input_path: str, output_path: str) -> None:
    src_root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    env = dict(os.environ)
    env["PYTHONPATH"] = src_root + (os.pathsep + env["PYTHONPATH"]
                                    if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, "-m", "chaosmind.analysis.static_reasoning",
         input_path, output_path],
        capture_output=True, text=True, env=env, cwd=src_root)
    if proc.returncode != 0:
        raise RuntimeError("static reasoning engine failed: "
                           + (proc.stderr or proc.stdout))
    if not os.path.isfile(output_path):
        raise RuntimeError("static reasoning engine produced no output")


def _load_ground_truth(path: str) -> Dict[str, Any]:
    data = _read_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise ValueError("ground truth must contain a cases list")
    by_id = {}
    for raw in data["cases"]:
        case_id = raw.get("case_id")
        if not isinstance(case_id, str) or not case_id:
            raise ValueError("ground truth case_id must be a non-empty string")
        if raw.get("kind") not in KINDS:
            raise ValueError(f"{case_id}: invalid kind {raw.get('kind')!r}")
        if case_id in by_id:
            raise ValueError(f"duplicate ground truth case: {case_id}")
        by_id[case_id] = raw
    return by_id


def _rank(index: Optional[int]) -> Optional[int]:
    return index + 1 if index is not None else None


def _function_ranking(diagnosis: Dict[str, Any]) -> List[str]:
    ranking = []
    for candidate in diagnosis.get("candidates", []):
        function = candidate.get("function")
        if function:
            ranking.append(f"{candidate['file']}::{function}")
    return ranking


def _new_engine_metrics(diagnosis: Dict[str, Any], gt_file: Optional[str],
                        gt_function: Optional[str]) -> Dict[str, Any]:
    if diagnosis.get("abstain") or not diagnosis.get("file_ranking"):
        return {"predicted": False, "file": None, "function": None,
                "file_metrics": None, "function_metrics": None}
    file_ranking = diagnosis["file_ranking"]
    function_ranking = _function_ranking(diagnosis)
    file_metrics = rank_metrics(file_ranking, gt_file) if gt_file else None
    function_target = (f"{gt_file}::{gt_function}"
                       if gt_file and gt_function else None)
    function_metrics = (rank_metrics(function_ranking, function_target)
                        if function_target else None)
    return {
        "predicted": True,
        "file": file_ranking[0] if file_ranking else None,
        "function": function_ranking[0] if function_ranking else None,
        "file_metrics": file_metrics,
        "function_metrics": function_metrics,
    }


def _chaosmind_static(snapshot_root: str, files: Sequence[str],
                      gt_file: Optional[str]) -> Dict[str, Any]:
    analysis = analyze_project(snapshot_root, list(files), [])
    diagnosis = build_diagnosis(snapshot_root, analysis, TestResult(),
                                use_test_name_hints=False, blind_mode=True)
    if diagnosis["abstain"]:
        return {"predicted": False, "abstain": True, "reason": diagnosis["reason"],
                "file_metrics": None}
    ranking = []
    seen = set()
    for candidate in diagnosis["ranked"]:
        path = candidate["component"].rsplit("::", 1)[0]
        if path not in seen:
            seen.add(path)
            ranking.append(path)
    return {"predicted": bool(ranking), "abstain": False,
            "reason": diagnosis["reason"], "file_ranking": ranking,
            "file_metrics": rank_metrics(ranking, gt_file) if gt_file else None}


def _random_method(source_files: Sequence[str], gt_file: Optional[str],
                   seeds: Sequence[int]) -> Dict[str, Any]:
    runs = []
    for seed in seeds:
        ranking = random_ranking(source_files, seed)
        metrics = rank_metrics(ranking, gt_file) if gt_file else None
        runs.append({"seed": seed, "file_ranking": ranking, "metrics": metrics})
    if gt_file:
        ranks = [run["metrics"]["rank"] for run in runs]
        return {
            "predicted": True,
            "seeds": list(seeds),
            "ranks": ranks,
            "top1_hits": sum(1 for run in runs if run["metrics"]["top1"]),
            "top3_hits": sum(1 for run in runs if run["metrics"]["top3"]),
            "mean_reciprocal_rank": round(
                sum(run["metrics"]["reciprocal_rank"] for run in runs) / len(runs), 6),
            "runs": runs,
        }
    return {"predicted": True, "seeds": list(seeds), "ranks": [None] * len(runs),
            "top1_hits": 0, "top3_hits": 0, "mean_reciprocal_rank": 0.0,
            "runs": runs}


def _wilson(successes: int, total: int, z: float = 1.96) -> Optional[List[float]]:
    if total == 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denominator
    return [round(max(0.0, centre - margin), 4),
            round(min(1.0, centre + margin), 4)]


def score(manifest: Dict[str, Any], ground_truth_path: str,
          split: str) -> Dict[str, Any]:
    ground_truth = _load_ground_truth(ground_truth_path)
    prepared_ids = {case["case_id"] for case in manifest["cases"]}
    missing = sorted(set(ground_truth) - prepared_ids)
    unknown = sorted(prepared_ids - set(ground_truth))
    if missing or unknown:
        raise ValueError(f"ground truth mismatch; missing={missing} unknown={unknown}")

    cases = []
    for item in manifest["cases"]:
        case_id = item["case_id"]
        truth = ground_truth[case_id]
        diagnosis = _read_json(item["engine_output"])
        gt_file = truth.get("defect_file")
        gt_function = truth.get("defect_function")
        engine = _new_engine_metrics(diagnosis, gt_file, gt_function)

        structural_files, structural_scores = structural_ranking(
            item["snapshot_root"], item["source_files"])
        structural_metrics = rank_metrics(structural_files, gt_file) if gt_file else None

        cases.append({
            "case_id": case_id,
            "kind": truth["kind"],
            "category": truth.get("category", ""),
            "ground_truth": {"defect_file": gt_file,
                             "defect_function": gt_function},
            "source_files": item["source_files"],
            "engine_input_sha256": item["engine_input_sha256"],
            "engine_output_sha256": _sha256_file(item["engine_output"]),
            "static_reasoning": {
                "abstain": bool(diagnosis.get("abstain")),
                "reason": diagnosis.get("reason", ""),
                "file_ranking": diagnosis.get("file_ranking", []),
                "function_ranking": _function_ranking(diagnosis),
                "evidence_types": sorted({e["evidence_type"]
                                          for e in diagnosis.get("evidence", [])}),
                "top_evidence": diagnosis.get("evidence", [])[:5],
                "metrics": engine,
            },
            "chaosmind_static": _chaosmind_static(
                item["snapshot_root"], item["source_files"], gt_file),
            "structural": {
                "file_ranking": structural_files,
                "scores": structural_scores,
                "predicted": True,
                "metrics": structural_metrics,
            },
            "random": _random_method(item["source_files"], gt_file, RANDOM_SEEDS),
        })

    def aggregate(method: str) -> Dict[str, Any]:
        defect = [c for c in cases if c["kind"] == "defect"]
        clean = [c for c in cases if c["kind"] == "clean"]
        ambiguous = [c for c in cases if c["kind"] == "ambiguous"]

        if method == "random":
            predictions = len(cases) * len(RANDOM_SEEDS)
            top1 = sum(c["random"]["top1_hits"] for c in cases)
            top3 = sum(c["random"]["top3_hits"] for c in cases)
            rr = round(sum(c["random"]["mean_reciprocal_rank"] * len(RANDOM_SEEDS)
                           for c in cases) / predictions, 6) if predictions else None
            defect_top1 = sum(c["random"]["top1_hits"] for c in defect)
            defect_trials = len(defect) * len(RANDOM_SEEDS)
            clean_predicted = sum(1 for c in clean if c["random"]["predicted"])
            abstained = 0
            return {
                "cases": len(cases), "trials": predictions,
                "file_top1": top1, "file_top3": top3,
                "mean_reciprocal_rank": rr, "abstentions": abstained,
                "defect_trials": defect_trials, "defect_top1": defect_top1,
                "defect_recall": round(defect_top1 / defect_trials, 4)
                if defect_trials else None,
                "clean_cases": len(clean), "clean_false_positives": clean_predicted,
                "clean_false_positive_rate": round(clean_predicted / len(clean), 4)
                if clean else None,
                "ambiguous_cases": len(ambiguous),
                "ambiguous_correct_abstentions": 0,
                "ambiguous_abstention_rate": 0.0 if ambiguous else None,
                "function_top1": None,
            }

        if method == "static_reasoning":
            def case_metrics(case):
                return case["static_reasoning"]["metrics"]

            def file_metrics(case):
                return case_metrics(case)["file_metrics"]
        elif method == "structural":
            def case_metrics(case):
                return {"predicted": case["structural"]["predicted"]}

            def file_metrics(case):
                return case["structural"]["metrics"]
        else:
            def case_metrics(case):
                return case["chaosmind_static"]

            def file_metrics(case):
                return case_metrics(case).get("file_metrics")

        predicted_cases = [c for c in cases if case_metrics(c)["predicted"]]
        applicable = [c for c in defect if file_metrics(c)]
        top1 = sum(1 for c in defect if file_metrics(c) and file_metrics(c)["top1"])
        top3 = sum(1 for c in defect if file_metrics(c) and file_metrics(c)["top3"])
        rr = (round(sum(file_metrics(c)["reciprocal_rank"] for c in applicable)
                    / len(applicable), 6) if applicable else None)
        clean_predicted = sum(1 for c in clean if case_metrics(c)["predicted"])
        ambiguous_abstained = sum(1 for c in ambiguous
                                  if not case_metrics(c)["predicted"])
        correct_predictions = sum(1 for c in predicted_cases
                                  if file_metrics(c) and file_metrics(c)["top1"])
        function_applicable = [c for c in defect
                               if method == "static_reasoning"
                               and case_metrics(c).get("function_metrics")]
        function_top1 = sum(1 for c in defect
                            if method == "static_reasoning"
                            and case_metrics(c).get("function_metrics")
                            and case_metrics(c)["function_metrics"]["top1"])
        return {
            "cases": len(cases),
            "predictions": len(predicted_cases),
            "abstentions": len(cases) - len(predicted_cases),
            "abstention_rate": round((len(cases) - len(predicted_cases)) / len(cases), 4),
            "file_top1": top1, "file_top3": top3,
            "mean_reciprocal_rank": rr,
            "defect_cases": len(defect),
            "defect_recall": round(top1 / len(defect), 4) if defect else None,
            "defect_recall_wilson_95": _wilson(top1, len(defect)) if defect else None,
            "file_precision": round(correct_predictions / len(predicted_cases), 4)
            if predicted_cases else None,
            "clean_cases": len(clean),
            "clean_false_positives": clean_predicted,
            "clean_false_positive_rate": round(clean_predicted / len(clean), 4)
            if clean else None,
            "clean_fpr_wilson_95": _wilson(clean_predicted, len(clean)) if clean else None,
            "ambiguous_cases": len(ambiguous),
            "ambiguous_correct_abstentions": ambiguous_abstained,
            "ambiguous_abstention_rate": round(ambiguous_abstained / len(ambiguous), 4)
            if ambiguous else None,
            "function_top1": function_top1 if method == "static_reasoning" else None,
            "function_applicable": len(function_applicable)
            if method == "static_reasoning" else None,
        }

    return {
        "benchmark": "static_reasoning_fixtures",
        "split": split,
        "sample_size": len(cases),
        "sample_size_warning": "Small synthetic sample; no general superiority claim.",
        "fixture_sha256": manifest["fixture_sha256"],
        "external_code_executed": False,
        "ground_truth_loaded_after_diagnosis": True,
        "random_seeds": list(RANDOM_SEEDS),
        "cases": cases,
        "summary": {
            "static_reasoning": aggregate("static_reasoning"),
            "chaosmind_static": aggregate("chaosmind_static"),
            "structural": aggregate("structural"),
            "random": aggregate("random"),
        },
    }


def run(fixtures_root: str, ground_truth_path: str, work_dir: str,
        out_path: str, split: str) -> Dict[str, Any]:
    manifest = prepare(fixtures_root, work_dir)
    manifest["fixture_sha256"] = fixture_hash(fixtures_root)
    for item in manifest["cases"]:
        _run_engine(item["engine_input"], item["engine_output"])
    results = score(manifest, ground_truth_path, split)
    _write_json(out_path, results)
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Evaluate generic static reasoning on controlled fixtures.")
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
