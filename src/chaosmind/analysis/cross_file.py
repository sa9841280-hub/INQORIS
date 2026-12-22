"""Cross-file data-flow evidence built on the program graph.

This module reuses the Phase 6.6 evidence and ranking model. It adds only
relationships that need module and import resolution:

* calls across modules, including import aliases,
* parameter and argument binding across modules,
* return-value type used in an incompatible expression at the call site,
* imported module-level variables with multiple type families or an
  incompatible use.

Every added item carries an ordered evidence chain with path and line for each
step. It never executes or imports project code.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from chaosmind.analysis.program_graph import build_program_graph
from chaosmind.analysis.static_reasoning import (
    DIRECT, HEURISTIC, INFERRED, StaticEvidence, StaticReasoningReport,
    analyze_tree, rank_report, validate_engine_input,
)
from chaosmind.paths import PathContractError


def _step(path: str, line: int, description: str) -> Dict[str, Any]:
    return {"path": path, "line": line, "description": description}


def _incompatible(left: Optional[str], right: Optional[str]) -> bool:
    if not left or not right:
        return False
    return left != right


def _use_incompatible(left: Optional[str], right: Optional[str],
                      operator: Optional[str] = None) -> bool:
    """Return True when a literal of ``left`` cannot validly be used as
    ``right`` in an expression with ``operator``.

    The comparison is conservative: a use is only reported when the operator
    cannot accept the two literal families in Python.
    """
    if not left or not right:
        return False
    if left == right:
        return False
    if operator == "Compare":
        # Equality and membership comparisons are defined for unrelated types;
        # ordering comparisons are rare enough that reporting them here would
        # create more false positives than true defects.
        return False
    if operator == "Add":
        return True
    if operator == "Mult":
        return not (left == "number" or right == "number")
    if operator in {"Sub", "Div", "FloorDiv", "Pow", "Truediv"}:
        return not (left == "number" and right == "number")
    if operator == "Mod":
        if left == "text":
            return False
        return not (left == "number" and right == "number")
    return True


def _function(funcs: Dict[str, Any], function_id: Optional[str]) -> Optional[Dict[str, Any]]:
    if not function_id:
        return None
    return funcs.get(function_id)


def _cross_file_evidence(graph) -> List[StaticEvidence]:
    analysis = graph.analysis
    funcs: Dict[str, Any] = analysis.get("functions", {})
    calls: List[Dict[str, Any]] = analysis.get("calls", [])
    bindings: Dict[str, Any] = analysis.get("import_bindings", {})
    module_vars: Dict[str, Any] = analysis.get("module_vars", {})
    var_uses: List[Dict[str, Any]] = analysis.get("import_var_uses", [])
    evidence: List[StaticEvidence] = []

    for call in calls:
        callee = _function(funcs, call["callee_id"])
        if not callee:
            continue
        if call["module"] == callee["module"]:
            continue
        caller = _function(funcs, call["caller_id"])
        caller_name = caller["name"] if caller else None
        call_step = _step(call["path"], call["line"],
                          f"call to '{call['callee_name']}' in module "
                          f"'{callee['module']}'")
        signature_step = _step(callee["path"], callee["line"],
                               f"signature of '{callee['name']}'")

        if call["binding_problems"]:
            evidence.append(StaticEvidence(
                evidence_type="cross_file_call_binding",
                path=call["path"], line_start=call["line"],
                line_end=call["line"], function=caller_name,
                symbol=callee["simple_name"],
                relationship="cross-module call cannot bind to the imported signature",
                relevance="the call site is inconsistent with the callee parameters",
                evidence_class=DIRECT,
                detail="; ".join(call["binding_problems"]),
                chain=(call_step, signature_step)))

        params = callee["params"]
        positional = call["positional"]
        if (not call["keywords"] and positional
                and len(positional) == len(params)
                and all(positional)):
            mismatches = [(index, name, params[index])
                          for index, name in enumerate(positional)
                          if name in params and name != params[index]]
            if len(mismatches) >= 2:
                mapping = ", ".join(
                    f"position {index + 1}: '{name}' matches parameter '{parameter}'"
                    for index, name, parameter in mismatches)
                evidence.append(StaticEvidence(
                    evidence_type="cross_file_argument_swap",
                    path=call["path"], line_start=call["line"],
                    line_end=call["line"], function=caller_name,
                    symbol=callee["simple_name"],
                    relationship="argument names map to other parameters of an imported function",
                    relevance="arguments may be passed in the wrong order across modules",
                    evidence_class=HEURISTIC,
                    detail=mapping,
                    chain=(call_step, signature_step)))

        families = {item["family"] for item in callee["returns"]
                    if item["family"]}
        if len(families) == 1 and call["uses"]:
            family = next(iter(families))
            for use in call["uses"]:
                if not _use_incompatible(family, use.get("literal_family"),
                                         use.get("operator")):
                    continue
                chain = tuple(
                    [_step(callee["path"], item["line"],
                           f"returns a {family} value") for item in callee["returns"]]
                    + [call_step,
                       _step(use["path"], use["line"],
                             f"result used with a {use['literal_family']} literal")])
                evidence.append(StaticEvidence(
                    evidence_type="cross_file_return_type_use",
                    path=use["path"], line_start=use["line"],
                    line_end=use["line"], function=use.get("function"),
                    symbol=callee["simple_name"],
                    relationship="a value returned from another module is used as an incompatible type",
                    relevance="the value type and the consumer expression disagree",
                    evidence_class=INFERRED,
                    detail=f"returns {family}; used with {use['literal_family']}",
                    chain=chain))

    for module, module_bindings in bindings.items():
        for alias, binding in module_bindings.items():
            if binding.get("kind") != "variable":
                continue
            target_module = binding.get("target_module", "")
            target_name = binding.get("target_name", "")
            assignments = module_vars.get(target_module, {}).get(target_name, [])
            families = {item["family"] for item in assignments if item["family"]}
            if not families:
                continue
            for use in var_uses:
                if use.get("module") != module or use.get("alias") != alias:
                    continue
                if not use.get("literal_family"):
                    continue
                assignment_steps = tuple(
                    _step(_module_path(graph, target_module), item["line"],
                          f"assigns {item['family']}")
                    for item in sorted(assignments, key=lambda value: value["line"]))
                import_step = _step(use["path"], binding.get("line", use["line"]),
                                    f"imports '{target_name}' from '{target_module}'")
                use_step = _step(use["path"], use["line"],
                                 f"uses '{alias}' with a {use['literal_family']} literal")
                if len(families) >= 2:
                    evidence.append(StaticEvidence(
                        evidence_type="cross_file_imported_reassignment",
                        path=use["path"], line_start=use["line"],
                        line_end=use["line"], function=use.get("function"),
                        symbol=target_name,
                        relationship="an imported module variable is assigned different type families",
                        relevance="its downstream use may receive an unexpected type",
                        evidence_class=INFERRED,
                        detail="families: " + ", ".join(sorted(families)),
                        chain=assignment_steps + (import_step, use_step)))
                    break
                family = next(iter(families))
                if _use_incompatible(family, use["literal_family"],
                                     use.get("operator")):
                    evidence.append(StaticEvidence(
                        evidence_type="cross_file_import_type_use",
                        path=use["path"], line_start=use["line"],
                        line_end=use["line"], function=use.get("function"),
                        symbol=target_name,
                        relationship="an imported module value is used as an incompatible type",
                        relevance="the imported value and the consumer expression disagree",
                        evidence_class=INFERRED,
                        detail=f"imported {family}; used with {use['literal_family']}",
                        chain=assignment_steps + (import_step, use_step)))
    # Deduplicate on the evidence id while keeping first order.
    unique = {}
    for item in evidence:
        unique.setdefault(item.evidence_id, item)
    return list(unique.values())


def _module_path(graph, module: str) -> str:
    for relative, name in graph.module_names.items():
        if name == module:
            return relative
    return module.replace(".", "/") + ".py"


def _base_index(base: StaticReasoningReport) -> set:
    return {(item.evidence_type, item.path, item.line_start)
            for item in base.evidence}


def analyze_program(root: str, source_files: Sequence[str]) -> StaticReasoningReport:
    files = sorted(source_files)
    base = analyze_tree(root, files)
    graph = build_program_graph(root, files)
    base_keys = _base_index(base)
    added = []
    for item in _cross_file_evidence(graph):
        if item.evidence_type == "cross_file_argument_swap" \
                and ("argument_swap_suspicion", item.path, item.line_start) in base_keys:
            continue
        if item.evidence_type == "cross_file_call_binding" \
                and ("call_binding_mismatch", item.path, item.line_start) in base_keys:
            continue
        added.append(item)

    combined = list(base.evidence) + added
    report = StaticReasoningReport(
        source_files=files,
        evidence=combined,
        parse_errors=base.parse_errors,
        functions_analyzed=base.functions_analyzed,
        graph=graph.stats(),
    )
    rank_report(report)
    chains = []
    for item in report.evidence:
        if item.chain:
            chains.append({
                "evidence_type": item.evidence_type,
                "component": item.component,
                "length": len(item.chain),
                "steps": [dict(step) for step in item.chain],
            })
    report.chains = chains
    if report.graph is not None:
        report.graph["evidence_chain_count"] = len(chains)
        report.graph["max_chain_length"] = max((item["length"] for item in chains),
                                               default=0)
        report.graph["candidate_count"] = len(report.candidates)
        report.graph["source_files"] = len(files)
    return report


def validate_input(payload: Dict[str, Any]) -> None:
    validate_engine_input(payload)


def diagnose(payload: Dict[str, Any]) -> Dict[str, Any]:
    validate_input(payload)
    report = analyze_program(payload["snapshot_root"], payload["source_files"])
    result = report.to_dict()
    result["case_id"] = payload["case_id"]
    return result


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: python -m chaosmind.analysis.cross_file INPUT OUTPUT",
              file=sys.stderr)
        return 2
    with open(argv[0], "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    try:
        result = diagnose(payload)
    except (ValueError, PathContractError) as exc:
        print(f"engine input rejected: {exc}", file=sys.stderr)
        return 2
    with open(argv[1], "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
