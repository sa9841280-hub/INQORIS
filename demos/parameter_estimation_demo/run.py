"""Parameter estimation demonstration using the universal core."""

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
from chaosmind.domains.scientific.parameter_estimation import (
    ScientificParameterEstimationDomain)

OUT = Path(__file__).resolve().parent / "out"
SEED = 7


def main() -> None:
    OUT.mkdir(exist_ok=True)
    domain = ScientificParameterEstimationDomain()
    problem = domain.build_problem()
    evaluator = domain.evaluator()
    reference = domain.reference_solution()

    analysis = analyze_problem(problem)
    print("Problem:", problem.name)
    print("Analysis valid:", analysis["validation"]["valid"])
    print("Uncertainty:", analysis["uncertainty"])
    print("Reference:", reference)

    # Random search baseline
    t0 = time.perf_counter()
    random_cands = generate_candidates(problem, n=2000, seed=SEED, strategy="random")
    plan = plan_experiments([c.candidate_id for c in random_cands],
                            cost_per_eval=1.0, budget=2000.0, strategy="all",
                            baseline="random")
    id2cand = {c.candidate_id: c for c in random_cands}
    records = []
    for cid in plan.candidate_ids:
        c = id2cand[cid]
        rec = run_evaluation(evaluator, cid, c.values, seed=SEED)
        records.append(rec)
    random_time = time.perf_counter() - t0
    ranked = compare_candidates(records, direction="minimize")
    best_random = ranked[0] if ranked else None
    print("Random search best:", best_random, "time %.3fs" % random_time)

    # Grid search baseline
    t0 = time.perf_counter()
    grid_cands = generate_candidates(problem, n=441, seed=SEED, strategy="grid")
    plan_g = plan_experiments([c.candidate_id for c in grid_cands],
                              cost_per_eval=1.0, budget=441.0, strategy="all",
                              baseline="grid")
    id2g = {c.candidate_id: c for c in grid_cands}
    grecords = []
    for cid in plan_g.candidate_ids:
        c = id2g[cid]
        rec = run_evaluation(evaluator, cid, c.values, seed=SEED)
        grecords.append(rec)
    grid_time = time.perf_counter() - t0
    granked = compare_candidates(grecords, direction="minimize")
    best_grid = granked[0] if granked else None
    print("Grid search best:", best_grid, "time %.3fs" % grid_time)

    # Least squares (closed form) candidate
    ls = domain.least_squares_solution()
    ls_rec = run_evaluation(evaluator, "least_squares", {"a": ls["a"], "b": ls["b"]}, seed=SEED)
    print("Least squares:", ls, "SSE %.6f" % ls_rec.outputs["objective"])

    all_records = records + grecords + [ls_rec]
    all_ranked = compare_candidates(all_records, direction="minimize")
    explanation = final_explanation(all_ranked, all_records, reference=reference)
    contradictions = detect_contradictions(all_records)

    result = {
        "problem": problem.name,
        "reference": reference,
        "least_squares": ls,
        "random_search": {
            "n_evaluated": len(records),
            "best": best_random,
            "time_seconds": random_time,
        },
        "grid_search": {
            "n_evaluated": len(grecords),
            "best": best_grid,
            "time_seconds": grid_time,
        },
        "combined_best": explanation["best"],
        "abstain": explanation["abstain"],
        "reason": explanation["reason"],
        "contradictions": contradictions,
        "uncertainty": explanation["uncertainty"],
    }
    with open(OUT / "results.json", "w") as f:
        json.dump(result, f, indent=2, default=str)

    lines = []
    lines.append("# Parameter estimation demonstration")
    lines.append("")
    lines.append("Problem: " + problem.description)
    lines.append("")
    lines.append("Reference (least squares): a=%.6f, b=%.6f, SSE=%.6f"
                 % (reference["values"]["a"], reference["values"]["b"],
                    reference["objective"]))
    lines.append("")
    lines.append("## Random search (2000 samples)")
    lines.append("- Best SSE: %s" % (best_random["objective"] if best_random else None))
    lines.append("- Time: %.3fs" % random_time)
    lines.append("")
    lines.append("## Grid search (441 points)")
    lines.append("- Best SSE: %s" % (best_grid["objective"] if best_grid else None))
    lines.append("- Time: %.3fs" % grid_time)
    lines.append("")
    lines.append("## Least squares (closed form)")
    lines.append("- SSE: %.6f" % ls_rec.outputs["objective"])
    lines.append("")
    lines.append("## Conclusion")
    lines.append("- Best combined SSE: %s" % (explanation["best"]["objective"] if explanation["best"] else None))
    lines.append("- Abstain: %s" % explanation["abstain"])
    lines.append("- Reason: %s" % explanation["reason"])
    lines.append("- Contradictions: %s" % (contradictions if contradictions else "none"))
    lines.append("")
    lines.append("Synthetic deterministic problem only. No real scientific or "
                 "industrial validation is claimed.")
    with open(OUT / "report.md", "w") as f:
        f.write("\n".join(lines) + "\n")
    print("Report written to", OUT / "report.md")


if __name__ == "__main__":
    main()