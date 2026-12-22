"""Evidence-driven diagnosis for generic Python projects."""

from __future__ import annotations

import os
from typing import Dict, List, Any, Set, Optional

from chaosmind.evidence_v2.evidence import EvidenceRecord
from chaosmind.evidence_v2.collection import StaticCollector, DynamicCollector
from chaosmind.evidence_v2.fusion import fuse
from chaosmind.evidence_v2.validation import detect_contradictions
from chaosmind.parsing.test_results import TestResult
from chaosmind.analysis.source import SourceAnalysis
from chaosmind.analysis.safety import load_source
from chaosmind.paths import PathContractError, canonical_repo_path, to_posix


def _rel(path, root):
    """Return a repository-relative canonical path.

    The original path is kept for reporting when it cannot be normalized.
    """
    try:
        return canonical_repo_path(path, root)
    except PathContractError:
        return to_posix(path)


def _component_range(sa, cid):
    """Return the declared line range of a component, if known."""
    if "::" not in cid:
        return None
    rel_file, func_name = cid.rsplit("::", 1)
    for m in sa.modules:
        if m.path != rel_file:
            continue
        for f in m.functions:
            if f.name == func_name:
                return [f.lineno, f.end_lineno or f.lineno]
    return None


def _component_for(sa, rel_file, func_name=None, line=None):
    for m in sa.modules:
        if m.path != rel_file:
            continue
        if func_name:
            for f in m.functions:
                if f.name == func_name:
                    return f"{m.path}::{f.name}"
        if line is not None:
            for f in m.functions:
                if f.lineno <= line <= (f.end_lineno or f.lineno):
                    return f"{m.path}::{f.name}"
    for m in sa.modules:
        if m.path == rel_file and m.functions:
            return f"{m.path}::{m.functions[0].name}"
    return None


def build_diagnosis(project_root: str, source_analysis: SourceAnalysis,
                    test_result: TestResult,
                    dynamic_coverage: Optional[Dict[str, Set[str]]] = None,
                    use_static: bool = True,
                    use_dynamic: bool = True,
                    use_sbfl: bool = True,
                    use_test_name_hints: bool = False,
                    use_traceback: bool = True,
                    blind_mode: bool = False) -> Dict[str, Any]:
    components = source_analysis.all_components()
    # Test-name and filename hints are disabled in all modes to prevent
    # evaluation leakage.
    use_test_name_hints = False
    failing_tests = [f.test_name for f in test_result.failures]

    # Map each component to the components it directly calls.
    callees_of = {}
    for m in source_analysis.modules:
        for f in m.functions:
            cid = f"{m.path}::{f.name}"
            callees_of[cid] = set()
            for call in (f.calls or []):
                for m2 in source_analysis.modules:
                    for f2 in m2.functions:
                        if f2.name == call:
                            callees_of[cid].add(f"{m2.path}::{f2.name}")

    traceback_hits: List[Dict[str, Any]] = []
    inferred_edges: Dict[str, Set[str]] = {}
    static_edges: Dict[str, Set[str]] = {}

    if use_traceback:
        for fail in test_result.failures:
            comps = set()
            if fail.file_path:
                rel = _rel(fail.file_path, project_root)
                cid = _component_for(source_analysis, rel, fail.function_name,
                                     fail.line_number)
                if cid:
                    comps.add(cid)
                    traceback_hits.append({"test": fail.test_name, "file": rel,
                                           "line": fail.line_number,
                                           "function": fail.function_name,
                                           "component": cid, "strength": "traceback",
                                           "line_range": _component_range(source_analysis, cid)})
            if comps:
                inferred_edges.setdefault(fail.test_name, set()).update(comps)

    if use_static:
        for tf, refs in source_analysis.test_references.items():
            comps = set()
            for ref in refs:
                for m in source_analysis.modules:
                    for fn in m.functions:
                        if fn.name == ref:
                            cid = f"{m.path}::{fn.name}"
                            comps.add(cid)
                            # propagate one level into callees for indirect defects
                            comps.update(callees_of.get(cid, set()))
            if comps:
                static_edges[tf] = comps

        test_file_of = {}
        for tf in source_analysis.test_references:
            read = load_source(project_root, tf)
            content = read.text if read.text is not None else ""
            for ft in failing_tests:
                short = ft.split("::")[-1]
                if short in content or ft in content:
                    test_file_of[ft] = tf
        for ft in failing_tests:
            tf = test_file_of.get(ft)
            if tf and tf in static_edges:
                comps = set(static_edges[tf])
                # Test-name hints are disabled to prevent evaluation leakage.
                inferred_edges.setdefault(ft, set()).update(comps)

    # Coverage: observed dynamic evidence when available, otherwise inferred.
    if use_dynamic:
        if dynamic_coverage is not None:
            coverage = {k: set(v) for k, v in dynamic_coverage.items()}
        else:
            coverage = {k: set(v) for k, v in inferred_edges.items()}
    else:
        coverage = {}

    records = []
    if use_static:
        records += StaticCollector().collect(static_edges, inferred=inferred_edges)
    if use_dynamic:
        records += DynamicCollector().collect(coverage)
    if use_sbfl:
        all_tests = set(failing_tests) if failing_tests else set()
        component_tests = {}
        source_for_component_tests = coverage if coverage else inferred_edges
        for cid in components:
            tests_covering = set()
            for tf, comps in source_for_component_tests.items():
                if cid in comps:
                    tests_covering.add(tf)
            if not tests_covering and use_static:
                for tf, comps in static_edges.items():
                    if cid in comps:
                        tests_covering.add(tf)
            component_tests[cid] = tests_covering
        from chaosmind.evidence_v2.collection import SBFLCollector
        failed_set = set(failing_tests)
        sbfl_tests = all_tests if all_tests else failed_set
        records += SBFLCollector().collect(failed_set, sbfl_tests, component_tests)

    states = fuse(records)
    contradictions = detect_contradictions(records)

    failed_set = set(failing_tests)
    scores: Dict[str, float] = {c: 0.0 for c in components}
    # Static evidence: presence is enough; do not multiply by test count.
    static_direct = set()
    static_inferred = set()
    for r in records:
        if r.target is None or r.source_type != "static":
            continue
        if r.direct:
            static_direct.add(r.target)
        else:
            static_inferred.add(r.target)
    for c in static_direct:
        scores[c] = scores.get(c, 0.0) + 1.0
    for c in static_inferred:
        scores[c] = scores.get(c, 0.0) + 2.0
    # Dynamic coverage: small bonus if a failing test actually executes it.
    dynamic_components = set()
    for r in records:
        if r.target is None or r.source_type != "dynamic":
            continue
        if r.subject in failed_set:
            dynamic_components.add(r.target)
    for c in dynamic_components:
        scores[c] = scores.get(c, 0.0) + 1.0
    # SBFL: component-level score, counted once per component.
    sbfl_best = {}
    for r in records:
        if r.target is None or r.source_type != "sbfl":
            continue
        sbfl_best[r.target] = max(sbfl_best.get(r.target, 0.0),
                                  r.suspiciousness or 0.0)
    for c, susp in sbfl_best.items():
        scores[c] = scores.get(c, 0.0) + susp * 5.0
    # Small bonus for internal callees (often the defect site in indirect calls).
    callee_components = set()
    for cids in callees_of.values():
        callee_components.update(cids)
    for c in callee_components:
        if scores.get(c, 0.0) > 0:
            scores[c] = scores.get(c, 0.0) + 1.5

    # Traceback-derived hits are strong, independent evidence when available.
    for hit in traceback_hits:
        cid = hit.get("component")
        if cid in scores:
            scores[cid] = scores.get(cid, 0.0) + 5.0

    ranked = sorted(components, key=lambda c: -scores.get(c, 0.0))

    abstain = False
    reason = ""
    if not test_result.failures:
        abstain = True
        reason = "no failing tests; cannot localize defect"
    elif not traceback_hits and not static_edges and not coverage:
        abstain = True
        reason = "no source evidence mapped from tests"
    else:
        top_score = scores.get(ranked[0], 0.0) if ranked else 0.0
        tied = [c for c in ranked if scores.get(c, 0.0) == top_score and top_score > 0]
        if top_score <= 0:
            abstain = True
            reason = "insufficient evidence to rank candidates"
        elif len(tied) > 1 and top_score < 6.0 and not (use_dynamic and dynamic_coverage):
            abstain = True
            reason = "multiple candidates tied with weak evidence; insufficient to distinguish"

    candidates = []
    for cid in ranked:
        ev_list = []
        for r in records:
            if r.target == cid:
                ev_list.append({"source_type": r.source_type, "origin": r.origin,
                                "subject": r.subject, "direct": r.direct})
        candidates.append({"component": cid, "score": round(scores.get(cid, 0.0), 3),
                           "evidence": ev_list})

    return {
        "components": components,
        "failing_tests": failing_tests,
        "records_count": len(records),
        "contradictions": [list(x) for x in contradictions],
        "ranked": candidates,
        "abstain": abstain,
        "reason": reason if reason else "evidence-based ranking produced",
        "traceback_hits": traceback_hits,
        "modes": {
            "use_static": use_static,
            "use_dynamic": use_dynamic,
            "use_sbfl": use_sbfl,
            "use_test_name_hints": use_test_name_hints,
            "use_traceback": use_traceback,
            "observed_dynamic": dynamic_coverage is not None,
            "blind_mode": blind_mode,
        },
    }
