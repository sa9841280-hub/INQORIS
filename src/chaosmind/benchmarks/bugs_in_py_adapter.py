"""Static-only BugsInPy adapter.

This module implements the Phase 7.3.3 adapter interface on top of the
existing blind static evaluation pipeline.  It does not add a reasoning
engine, does not execute project code, and does not change diagnosis
behaviour.

Interface (mirrors ``static_eval``)::

    prepare_cases(manifest_path, base_dir, work_dir, ...) -> dict
    run_diagnosis(work_dir) -> dict
    score_cases(manifest_path, base_dir, work_dir, ...) -> dict
    report(results_path, out_path=None) -> str
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from typing import Any, Dict, Iterable, List, Optional, Sequence

from chaosmind.benchmarks import static_eval as _se
from chaosmind.benchmarks.static_engine import ALLOWED_KEYS, validate_engine_input
from chaosmind.paths import (
    PathContractError,
    canonical_repo_path,
    resolve_in_root,
)

NEUTRAL_PREFIX = "case"
EVAL_DIRNAME = "evaluation"
ENGINE_DIRNAME = "engine_inputs"
DIAG_DIRNAME = "diagnoses"


def _read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path: str, payload: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)


def _sha256_file(path: str) -> str:
    return _se._sha256_file(path)


def _engine_input_hash(payload: Dict[str, Any]) -> str:
    return _se._engine_input_contract_hash(payload)


def _neutral_id(index: int) -> str:
    return f"{NEUTRAL_PREFIX}-{index:04d}"


def _separate_layout(work_dir: str) -> Dict[str, str]:
    engine_dir = os.path.join(work_dir, ENGINE_DIRNAME)
    eval_dir = os.path.join(work_dir, EVAL_DIRNAME)
    diag_dir = os.path.join(work_dir, DIAG_DIRNAME)
    for d in (engine_dir, eval_dir, diag_dir):
        os.makedirs(d, exist_ok=True)
    return {"engine": engine_dir, "evaluation": eval_dir, "diagnosis": diag_dir}


def prepare_cases(
    manifest_path: str,
    base_dir: str,
    work_dir: str,
    exclude: Iterable[str] = _se.DEFAULT_EXCLUDES,
    neutralize_ids: bool = False,
) -> Dict[str, Any]:
    """Build blind snapshots and engine inputs with separate eval storage.

    Returns the same shape as ``static_eval.prepare`` plus provenance.  Ground
    truth is copied into an evaluation-only directory and is never placed in
    the engine input.
    """
    prepared_result = _se.prepare(manifest_path, base_dir, work_dir, exclude=exclude)
    layout = _separate_layout(work_dir)

    prepared = list(prepared_result.get("prepared", []))
    # Reorganise into physically separate directories while keeping the
    # original prepared entries working for score().
    new_prepared: List[Dict[str, Any]] = []
    mapping: Dict[str, str] = {}

    for index, item in enumerate(prepared, start=1):
        case_id = item["case_id"]
        engine_case_dir = os.path.join(layout["engine"], case_id)
        eval_case_dir = os.path.join(layout["evaluation"], case_id)
        diag_case_dir = os.path.join(layout["diagnosis"], case_id)
        os.makedirs(engine_case_dir, exist_ok=True)
        os.makedirs(eval_case_dir, exist_ok=True)
        os.makedirs(diag_case_dir, exist_ok=True)

        # Copy the blind engine input into the engine-only directory.
        src_input = item["engine_input"]
        dst_input = os.path.join(engine_case_dir, "engine_input.json")
        shutil.copyfile(src_input, dst_input)

        # Neutral identifiers for the engine-facing representation.
        engine_case_id = case_id
        engine_project = item["project"]
        if neutralize_ids:
            engine_case_id = _neutral_id(index)
            engine_project = f"project-{index:04d}"
            mapping[case_id] = engine_case_id
            # Rewrite the engine input with neutral ids.
            with open(dst_input, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            payload["case_id"] = engine_case_id
            payload["project"] = engine_project
            _se._write_json(dst_input, payload)
            # Re-hash.
            item_hash = _engine_input_hash(payload)
        else:
            with open(dst_input, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            item_hash = _engine_input_hash(payload)

        # Copy snapshot into engine-only directory tree (symlink-free copy).
        src_snapshot = item["snapshot_root"]
        dst_snapshot = os.path.join(engine_case_dir, "project")
        if os.path.exists(dst_snapshot):
            shutil.rmtree(dst_snapshot)
        shutil.copytree(src_snapshot, dst_snapshot)

        # Update engine input snapshot_root to the new location.
        with open(dst_input, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        payload["snapshot_root"] = dst_snapshot
        _se._write_json(dst_input, payload)
        item_hash = _engine_input_hash(payload)

        # Validate the blind contract.
        validate_engine_input(payload)

        # Evaluation-only: copy ground truth reference (kept in manifest; store
        # a marker file recording that ground truth lives in the manifest).
        eval_manifest_ref = os.path.join(eval_case_dir, "evaluation_manifest_ref.txt")
        with open(eval_manifest_ref, "w", encoding="utf-8") as handle:
            handle.write(os.path.abspath(manifest_path))

        # Engine output path in the diagnosis-only directory.
        engine_output = os.path.join(diag_case_dir, "diagnosis.json")

        # Provenance record.
        provenance = {
            "case_id": case_id,
            "project": item["project"],
            "neutral_engine_case_id": engine_case_id if neutralize_ids else case_id,
            "repository_url": item.get("repository_url", ""),
            "license": item["license"],
            "source_files": list(item["source_files"]),
            "snapshot_sha256": _tree_hash(dst_snapshot),
            "engine_input_path": dst_input,
            "engine_input_sha256": item_hash,
            "engine_output_path": engine_output,
            "ground_truth_location": "manifest (evaluation-only)",
            "neutralized": neutralize_ids,
        }
        _write_json(os.path.join(eval_case_dir, "provenance.json"), provenance)

        new_item = dict(item)
        new_item["engine_input"] = dst_input
        new_item["snapshot_root"] = dst_snapshot
        new_item["engine_output"] = engine_output
        new_item["engine_input_sha256"] = item_hash
        new_item["evaluation_dir"] = eval_case_dir
        new_item["neutral_engine_case_id"] = engine_case_id if neutralize_ids else case_id
        new_item["neutralized"] = neutralize_ids
        new_prepared.append(new_item)

    # Rewrite prepared.json with the new layout (used by run_diagnosis/score).
    prepared_doc = {
        "prepared": new_prepared,
        "excluded": prepared_result.get("excluded", []),
        "blocked": prepared_result.get("blocked", []),
        "benchmark": prepared_result.get("benchmark"),
        "benchmark_revision": prepared_result.get("benchmark_revision"),
    }
    _write_json(os.path.join(work_dir, "prepared.json"), prepared_doc)

    # Top-level provenance.
    _write_json(os.path.join(work_dir, "provenance.json"), {
        "manifest": os.path.abspath(manifest_path),
        "base_dir": os.path.abspath(base_dir),
        "work_dir": os.path.abspath(work_dir),
        "neutralize_ids": neutralize_ids,
        "id_mapping": mapping,
        "cases": [p["case_id"] for p in new_prepared],
    })

    result = dict(prepared_result)
    result["prepared"] = new_prepared
    result["neutralize_ids"] = neutralize_ids
    result["id_mapping"] = mapping
    return result


def _tree_hash(root: str) -> str:
    digest = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace("\\", "/")
            digest.update(rel.encode("utf-8"))
            with open(full, "rb") as handle:
                for chunk in iter(lambda: handle.read(65536), b""):
                    digest.update(chunk)
    return digest.hexdigest()


def run_diagnosis(work_dir: str) -> Dict[str, Any]:
    """Run the existing static engine on each prepared case.

    Reads only the blind engine inputs.  Returns a summary dict.
    """
    prepared_path = os.path.join(work_dir, "prepared.json")
    prepared_doc = _read_json(prepared_path)
    prepared = prepared_doc["prepared"]

    results: List[Dict[str, Any]] = []
    for item in prepared:
        input_path = item["engine_input"]
        output_path = item["engine_output"]
        # Ensure diagnosis directory exists.
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        _se._run_engine(input_path, output_path)
        with open(output_path, "r", encoding="utf-8") as handle:
            diagnosis = json.load(handle)
        # Defensive: engine output must not contain evaluation-only fields.
        for forbidden in ("defect_file", "defect_function", "defect_lines",
                          "ground_truth", "corrected_source", "fixed_root"):
            if forbidden in diagnosis:
                raise RuntimeError(f"engine output leaked {forbidden} for {item['case_id']}")
        results.append({"case_id": item["case_id"], "output": output_path,
                        "status": diagnosis.get("status")})

    return {"work_dir": os.path.abspath(work_dir),
            "cases": len(results), "results": results}


def score_cases(
    manifest_path: str,
    base_dir: str,
    work_dir: str,
    out_path: Optional[str] = None,
    seeds: Sequence[int] = _se.RANDOM_SEEDS,
) -> Dict[str, Any]:
    """Score after diagnosis outputs are frozen.  Loads ground truth only now."""
    prepared_path = os.path.join(work_dir, "prepared.json")
    prepared_doc = _read_json(prepared_path)
    results = _se.score(manifest_path, base_dir, prepared_doc, seeds=seeds)

    # Re-attach engine input hashes from prepared items.
    hashes = {item["case_id"]: item["engine_input_sha256"]
              for item in prepared_doc["prepared"]}
    results["engine_input_hashes"] = hashes

    # Provenance: record scoring outputs hash.
    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        _write_json(out_path, results)
    return results


def report(results_path: str, out_path: Optional[str] = None) -> str:
    """Generate a Markdown evaluation report from a results JSON file."""
    data = _read_json(results_path)
    lines: List[str] = []
    lines.append("# Phase 7.3.3 Static-Only BugsInPy Adapter Report")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    summary = data.get("summary", {})
    for method in ("chaosmind", "random", "structural"):
        s = summary.get(method, {})
        lines.append(f"- **{method}**: cases={s.get('cases')}, "
                     f"top1={s.get('top1')}, top3={s.get('top3')}, "
                     f"mrr={s.get('mean_reciprocal_rank')}, "
                     f"abstentions={s.get('abstentions')}")
    lines.append("")
    lines.append("## Configuration")
    lines.append("")
    lines.append(f"- benchmark: {data.get('benchmark')}")
    lines.append(f"- benchmark_revision: {data.get('benchmark_revision')}")
    lines.append(f"- external_code_executed: {data.get('evaluation', {}).get('external_code_executed')}")
    lines.append(f"- ground_truth_loaded_after_diagnosis: "
                 f"{data.get('evaluation', {}).get('ground_truth_loaded_after_diagnosis')}")
    lines.append("")
    lines.append("## Per-case results")
    lines.append("")
    for case in data.get("cases", []):
        lines.append(f"### {case.get('case_id')}")
        lines.append("")
        lines.append(f"- project: {case.get('project')}")
        lines.append(f"- license: {case.get('license')}")
        lines.append(f"- engine_input_sha256: {case.get('engine_input_sha256')}")
        lines.append(f"- engine_output_sha256: {case.get('engine_output_sha256')}")
        cm = case.get("chaosmind", {})
        lines.append(f"- chaosmind status: {cm.get('status')} ({cm.get('reason')})")
        m = cm.get("metrics", {})
        lines.append(f"- chaosmind metrics: top1={m.get('top1')}, top3={m.get('top3')}, "
                     f"rank={m.get('rank')}, rr={m.get('reciprocal_rank')}")
        lines.append(f"- defect file in engine sources: {case.get('defect_file_in_engine_sources')}")
        lines.append("")
    lines.append("## Limitations")
    lines.append("")
    lines.append("- Static-only: no BugsInPy code was executed.")
    lines.append("- No independent external validation; synthetic fixtures only.")
    lines.append("- Docker/sandbox controls remain unverified.")
    lines.append("- BugsInPy framework license unresolved.")
    lines.append("")

    markdown = "\n".join(lines)
    if out_path is None:
        out_path = os.path.splitext(results_path)[0] + ".md"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(markdown)
    return markdown


# Convenience aliases matching the documented interface.
__all__ = [
    "prepare_cases", "run_diagnosis", "score_cases", "report",
    "ALLOWED_KEYS", "validate_engine_input",
]
