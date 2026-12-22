"""End-to-end diagnostic demonstration using Evidence Layer V2.

Does NOT access ground truth. Produces out/diagnosis.json and out/report.md.
"""
import ast
import json
import os
import random
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from chaosmind.evidence_v2 import (
    StaticCollector, DynamicCollector, SBFLCollector,
    fuse, should_abstain, detect_contradictions, AuditTrail,
)

TARGET = os.path.join(HERE, "target")
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)

# --- load target module ---
import importlib.util
spec = importlib.util.spec_from_file_location("target", os.path.join(TARGET, "__init__.py"))
# load submodules
for name in ("calc", "stats", "pipeline"):
    specm = importlib.util.spec_from_file_location(f"target.{name}",
                                                   os.path.join(TARGET, f"{name}.py"))
    m = importlib.util.module_from_spec(specm)
    sys.modules[f"target.{name}"] = m
    specm.loader.exec_module(m)
from target import calc, stats, pipeline

# component ids
COMPONENTS = []
for mod, funcs in [("calc", ["add","subtract","multiply","divide","compute"]),
                   ("stats", ["mean","median","total"]),
                   ("pipeline", ["run"])]:
    for f in funcs:
        COMPONENTS.append(f"{mod}::{f}")

FUNC_MAP = {}
for mod, funcs in [("calc", ["add","subtract","multiply","divide","compute"]),
                   ("stats", ["mean","median","total"]),
                   ("pipeline", ["run"])]:
    m = sys.modules[f"target.{mod}"]
    for f in funcs:
        FUNC_MAP[f"{mod}::{f}"] = getattr(m, f)

# --- discover tests ---
import target.tests as T
test_names = [n for n in dir(T) if n.startswith("test_")]

# --- static deps: parse test file AST ---
with open(os.path.join(TARGET, "tests.py")) as fh:
    tree = ast.parse(fh.read())
FUNC_NAMES = {f for c in ("calc","stats","pipeline") for f in
              {"add","subtract","multiply","divide","compute","mean","median",
               "total","run"}}

static_edges = {}  # test -> set of component ids
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
        comps = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                fn = None
                if isinstance(sub.func, ast.Name):
                    fn = sub.func.id
                elif isinstance(sub.func, ast.Attribute):
                    fn = sub.func.attr
                if fn in FUNC_NAMES:
                    # find module
                    for mod, funcs in [("calc", ["add","subtract","multiply","divide","compute"]),
                                       ("stats", ["mean","median","total"]),
                                       ("pipeline", ["run"])]:
                        if fn in funcs:
                            comps.add(f"{mod}::{fn}")
        static_edges[node.name] = comps

# --- dynamic coverage: run each test with tracer ---
def run_test_with_trace(test_fn):
    executed = set()
    failed = False
    error = None

    def tracer(frame, event, arg):
        if event == "call":
            code = frame.f_code
            # identify component
            name = code.co_name
            # module via qualname? use filename
            fname = os.path.basename(frame.f_code.co_filename)
            mod = fname.replace(".py", "")
            # map module name
            modmap = {"calc": "calc", "stats": "stats", "pipeline": "pipeline"}
            if mod in modmap and name in [f for fs in
                                          [["add","subtract","multiply","divide","compute"],
                                           ["mean","median","total"],
                                           ["run"]] for f in fs]:
                executed.add(f"{mod}::{name}")
        return tracer

    old = sys.gettrace()
    sys.settrace(tracer)
    try:
        test_fn()
    except Exception as e:
        failed = True
        error = str(e)
    finally:
        sys.settrace(old)
    return executed, failed, error

coverage = {}
test_outcomes = {}
for tn in test_names:
    fn = getattr(T, tn)
    exec_set, failed, err = run_test_with_trace(fn)
    coverage[tn] = exec_set
    test_outcomes[tn] = "fail" if failed else "pass"

# --- SBFL ---
failed_tests = set(t for t, o in test_outcomes.items() if o == "fail")
all_tests = set(test_names)
component_tests = {}
for comp in COMPONENTS:
    component_tests[comp] = set(t for t in test_names if comp in coverage.get(t, set()))

sbfl_records = SBFLCollector().collect(failed_tests, all_tests, component_tests)

# --- static records ---
static_records = StaticCollector().collect(static_edges)

# --- dynamic records ---
dynamic_records = DynamicCollector().collect(coverage)

# --- fuse ---
all_records = static_records + dynamic_records + sbfl_records
states = fuse(all_records)
contradictions = detect_contradictions(all_records)
at = AuditTrail()
at.add_records(all_records)
at.set_states(states)

# --- SBFL scores per component ---
sbfl_scores = {}
for comp in COMPONENTS:
    recs = [r for r in sbfl_records if r.target == comp]
    if recs:
        sbfl_scores[comp] = recs[0].suspiciousness
    else:
        sbfl_scores[comp] = 0.0

# --- rankings ---
random.seed(42)
random_ranking = list(COMPONENTS)
random.shuffle(random_ranking)

static_ranking = []
# components in static edges of failing tests first
failing_static = set()
for t in failed_tests:
    failing_static |= static_edges.get(t, set())
static_ranking = sorted(failing_static, key=lambda c: -sbfl_scores.get(c, 0)) + \
    [c for c in COMPONENTS if c not in failing_static]

sbfl_ranking = sorted(COMPONENTS, key=lambda c: -sbfl_scores.get(c, 0))

# combined: evidence v2 — components with sbfl_high or known state, ranked by score
combined_ranking = sorted(COMPONENTS, key=lambda c: (
    -sbfl_scores.get(c, 0),
))

# --- abstention per component state ---
abstain_components = []
for (t, c), info in states.items():
    if should_abstain(info["state"]):
        abstain_components.append(c)
abstain_components = sorted(set(abstain_components))

# --- write JSON ---
diagnosis = {
    "test_outcomes": test_outcomes,
    "coverage": {k: sorted(v) for k, v in coverage.items()},
    "static_edges": {k: sorted(v) for k, v in static_edges.items()},
    "sbfl_scores": sbfl_scores,
    "states": {f"{t}||{c}": {"state": v["state"].value,
                              "conflicts": v["conflicts"]}
               for (t, c), v in states.items()},
    "contradictions": [list(x) for x in contradictions],
    "abstain_components": abstain_components,
    "audit_summary": at.summary(),
    "rankings": {
        "random": random_ranking,
        "static_only": static_ranking,
        "sbfl_only": sbfl_ranking,
        "combined_evidence_v2": combined_ranking,
    },
}
with open(os.path.join(OUT, "diagnosis.json"), "w") as f:
    json.dump(diagnosis, f, indent=2)

# --- write report ---
lines = []
lines.append("# INQORIS debugging demonstration — diagnostic report")
lines.append("")
lines.append("## Test outcomes")
for t in sorted(test_outcomes):
    lines.append(f"- {t}: {test_outcomes[t]}")
lines.append("")
lines.append("## SBFL scores (suspiciousness, uncalibrated)")
for c in sorted(sbfl_scores, key=lambda x: -sbfl_scores[x]):
    lines.append(f"- {c}: {sbfl_scores[c]:.3f}")
lines.append("")
lines.append("## Evidence states (per test/component)")
for (t, c), info in sorted(states.items()):
    lines.append(f"- {t} / {c}: {info['state'].value} conflicts={info['conflicts']}")
lines.append("")
lines.append("## Contradictions")
for c in contradictions:
    lines.append(f"- {c}")
lines.append("")
lines.append("## Abstained components")
lines.append(f"- {abstain_components}")
lines.append("")
lines.append("## Baseline rankings")
for name, r in diagnosis["rankings"].items():
    lines.append(f"### {name}")
    for i, c in enumerate(r[:5], 1):
        lines.append(f"{i}. {c}")
lines.append("")
lines.append("## Audit summary")
lines.append(json.dumps(at.summary(), indent=2))
lines.append("")
with open(os.path.join(OUT, "report.md"), "w") as f:
    f.write("\n".join(lines))

print("Diagnosis written to", os.path.join(OUT, "diagnosis.json"))
print("Report written to", os.path.join(OUT, "report.md"))
print("Failing tests:", sorted(failed_tests))
print("Top SBFL:", sbfl_ranking[:3])
