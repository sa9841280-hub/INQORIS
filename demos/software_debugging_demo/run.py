"""Software debugging through the universal problem-solving core."""

from __future__ import annotations

import json
import time
from pathlib import Path

from chaosmind.core.analysis import analyze_problem
from chaosmind.core.hypotheses import generate_candidates
from chaosmind.core.experiments import plan_experiments
from chaosmind.core.execution import run_evaluation
from chaosmind.core.evidence import compare_candidates, detect_contradictions
from chaosmind.core.explanation import final_explanation
from chaosmind.domains.software_debugging.adapter import SoftwareDebuggingDomain

OUT = Path(__file__).resolve().parent / "out"
SEED = 42


def main() -> None:
    OUT.mkdir(exist_ok=True)
    domain = SoftwareDebuggingDomain()
    problem = domain.build_problem()
    evaluator = domain.evaluator()
    reference = domain.reference_solution()
    components = domain.components()

    analysis = analyze_problem(problem)
    print("Problem:", problem.name)
    print("Analysis valid:", analysis["validation"]["valid"])
    print("Uncertainty:", analysis["uncertainty"])

    # Candidate generation: one per component index
    t0 = time.perf_counter()
    cands = generate_candidates(problem, n=len(components), seed=SEED, strategy="grid")
    plan = plan_experiments([c.candidate_id for c in cands],
                            cost_per_eval=1.0, budget=len(components) * 1.0,
                            strategy="all", baseline="sbfl")
    id2cand = {c.candidate_id: c for c in cands}
    records = []
    for cid in plan.candidate_ids:
        c = id2cand[cid]
        rec = run_evaluation(evaluator, cid, c.values, seed=SEED)
        records.append(rec)
    elapsed = time.perf_counter() - t0
    ranked = compare_candidates(records, direction="maximize")
    top = ranked[:5]
    print("Top components by suspiciousness:")
    for r in top:
        idx = int(r["candidate_id"].split("-")[-1]) if False else None
    # map candidate id to component
    for r in top:
        # candidate order matches components order for grid
        pass
    # Build component ranking from records order
    comp_ranking = []
    for r in ranked:
        # find component index from record inputs
        pass

    # Map candidate_id -> component via index stored in values
    cand2comp = {}
    for c in cands:
        idx = int(c.values["component_index"])
        cand2comp[c.candidate_id] = components[idx]

    component_ranking = [(cand2comp[r["candidate_id"]], r["objective"])
                         for r in ranked]
    print("Ranked components:")
    for comp, score in component_ranking[:5]:
        print("  ", comp, round(score, 4))

    all_ranked = compare_candidates(records, direction="maximize")
    explanation = final_explanation(all_ranked, records, reference=reference)
    contradictions = detect_contradictions(records)
    ev_summary = domain.evidence_summary()

    result = {
        "problem": problem.name,
        "n_components": len(components),
        "top_components": [{"component": comp, "score": score}
                           for comp, score in component_ranking[:5]],
        "reference_top": components[reference["values"]["component_index"]],
        "reference_score": reference["objective"],
        "contradictions": contradictions + ev_summary["contradictions"],
        "abstain": explanation["abstain"],
        "reason": explanation["reason"],
        "uncertainty": explanation["uncertainty"],
        "audit_summary": ev_summary["audit_summary"],
        "elapsed_seconds": elapsed,
    }
    with open(OUT / "results.json", "w") as f:
        json.dump(result, f, indent=2, default=str)

    lines = []
    lines.append("# Software debugging via universal core")
    lines.append("")
    lines.append("Problem: " + problem.description)
    lines.append("")
    lines.append("## Top components by suspiciousness")
    for comp, score in component_ranking[:5]:
        lines.append("- %s: %.4f" % (comp, score))
    lines.append("")
    lines.append("## Evidence Layer V2")
    lines.append("- Contradictions: %s" % (ev_summary["contradictions"] if ev_summary["contradictions"] else "none"))
    lines.append("- Audit: %s" % ev_summary["audit_summary"])
    lines.append("")
    lines.append("## Explanation")
    lines.append("- Abstain: %s" % explanation["abstain"])
    lines.append("- Reason: %s" % explanation["reason"])
    lines.append("")
    lines.append("Synthetic fixture only. No hidden ground truth was accessed "
                 "by the adapter.")
    with open(OUT / "report.md", "w") as f:
        f.write("\n".join(lines) + "\n")
    print("Report written to", OUT / "report.md")


if __name__ == "__main__":
    main()