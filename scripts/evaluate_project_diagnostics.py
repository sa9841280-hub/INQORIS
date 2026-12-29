#!/usr/bin/env python
"""Evaluate project diagnostics against repo-owned fixtures."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from chaosmind.analysis.project_diagnostics import analyze_project, SUPPORTED_CATEGORIES

UNSUPPORTED = [
    "security_vulnerability_scan",
    "secret_detection",
    "dynamic_code_execution",
    "shell_command_injection_check",
    "sql_injection_semantics",
    "swallowed_exception_semantics",
    "performance_profiling",
]


def _fmt_metric(num, den):
    if den == 0:
        return "n/a"
    return "%.3f" % (num / den)


def evaluate(fixture_root):
    expected_path = os.path.join(fixture_root, "expected.json")
    with open(expected_path, "r", encoding="utf-8") as handle:
        expected_all = json.load(handle)

    start = time.perf_counter()
    stats = {c: {"expected": 0, "actual": 0, "tp": 0, "fp": 0, "fn": 0}
             for c in SUPPORTED_CATEGORIES}
    overall = {"expected": 0, "actual": 0, "tp": 0, "fp": 0, "fn": 0}
    fixture_rows = []

    for group in ("positive", "clean", "held_out"):
        group_dir = os.path.join(fixture_root, group)
        if not os.path.isdir(group_dir):
            continue
        for name in sorted(os.listdir(group_dir)):
            proj_dir = os.path.join(group_dir, name)
            if not os.path.isdir(proj_dir):
                continue
            expected = expected_all.get(group, {}).get(name, [])
            log_path = None
            if os.path.isfile(os.path.join(proj_dir, "build.log")):
                log_path = "build.log"
            result = analyze_project(proj_dir, log_path=log_path)
            actual = [{"category": f["category"], "file": f["file"],
                       "line": f["line"]} for f in result["findings"]]

            # Exact match by category, file and line.
            matched_actual = set()
            tp = 0
            for exp in expected:
                for i, act in enumerate(actual):
                    if i in matched_actual:
                        continue
                    if (act["category"] == exp["category"]
                            and act["file"] == exp["file"]
                            and act["line"] == exp.get("line")):
                        matched_actual.add(i)
                        tp += 1
                        break
            fp = len(actual) - tp
            fn = len(expected) - tp

            fixture_rows.append((group, name, len(expected), len(actual),
                                fp, fn))
            for item in expected:
                cat = item["category"]
                if cat in stats:
                    stats[cat]["expected"] += 1
            for item in actual:
                cat = item["category"]
                if cat in stats:
                    stats[cat]["actual"] += 1
            # Per-category tp/fp/fn by exact key.
            for cat in SUPPORTED_CATEGORIES:
                exp_cat = [e for e in expected if e["category"] == cat]
                act_cat = [a for a in actual if a["category"] == cat]
                matched = 0
                used = set()
                for e in exp_cat:
                    for j, a in enumerate(act_cat):
                        if j in used:
                            continue
                        if (a["file"] == e["file"]
                                and a["line"] == e.get("line")):
                            used.add(j)
                            matched += 1
                            break
                stats[cat]["tp"] += matched
                stats[cat]["fp"] += len(act_cat) - matched
                stats[cat]["fn"] += len(exp_cat) - matched

            overall["expected"] += len(expected)
            overall["actual"] += len(actual)
            overall["tp"] += tp
            overall["fp"] += fp
            overall["fn"] += fn

    duration = time.perf_counter() - start

    print("Project diagnostics evaluation")
    print("=" * 60)
    print("Fixture root: %s" % fixture_root)
    print("Duration: %.3f s" % duration)
    print()
    print("Per-fixture results:")
    for group, name, exp_n, act_n, fp, fn in fixture_rows:
        print("  %s/%s: expected=%d actual=%d fp=%d fn=%d" %
              (group, name, exp_n, act_n, fp, fn))
    print()
    print("Per-category metrics:")
    print("%-32s %8s %8s %8s %8s %8s %10s %10s" % (
        "category", "expected", "actual", "tp", "fp", "fn", "precision",
        "recall"))
    for cat in SUPPORTED_CATEGORIES:
        s = stats[cat]
        prec = _fmt_metric(s["tp"], s["tp"] + s["fp"])
        rec = _fmt_metric(s["tp"], s["tp"] + s["fn"])
        print("%-32s %8d %8d %8d %8d %8d %10s %10s" % (
            cat, s["expected"], s["actual"], s["tp"], s["fp"], s["fn"],
            prec, rec))
    print()
    prec_o = _fmt_metric(overall["tp"], overall["tp"] + overall["fp"])
    rec_o = _fmt_metric(overall["tp"], overall["tp"] + overall["fn"])
    print("Overall: expected=%d actual=%d tp=%d fp=%d fn=%d "
          "precision=%s recall=%s" % (
              overall["expected"], overall["actual"], overall["tp"],
              overall["fp"], overall["fn"], prec_o, rec_o))
    print()
    print("Unsupported cases (not implemented by design):")
    for item in UNSUPPORTED:
        print("  - " + item)
    print()
    print("Supported categories:")
    for c in SUPPORTED_CATEGORIES:
        print("  - " + c)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="tests/fixtures/project_diagnostics")
    args = parser.parse_args()
    evaluate(os.path.abspath(args.root))