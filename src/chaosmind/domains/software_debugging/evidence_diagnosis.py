"""Evidence-centered diagnosis adapter for software debugging.

This adapter keeps Python-specific analysis inside the software-debugging
domain and feeds abstract evidence into the universal diagnosis pipeline.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from chaosmind.core.diagnosis import (
    DiagnosisProblem,
    Evidence,
    Experiment,
    Hypothesis,
    Observation,
    OutcomeType,
    EvidenceCenteredPipeline,
)
from chaosmind.domains.software_debugging.diagnosis import build_diagnosis


def _strength(source_type: str, direct: bool) -> str:
    if source_type == "traceback":
        return "direct"
    if direct:
        return "direct"
    if source_type in ("static", "dynamic"):
        return "inferred"
    return "heuristic"


def build_evidence_diagnosis(
    project_root: str,
    source_analysis: Any,
    test_result: Any,
    dynamic_coverage: Optional[Dict[str, Any]] = None,
    use_static: bool = True,
    use_dynamic: bool = True,
    use_sbfl: bool = True,
    use_test_name_hints: bool = False,
    use_traceback: bool = True,
    blind_mode: bool = False,
) -> Dict[str, Any]:
    base = build_diagnosis(
        project_root=project_root,
        source_analysis=source_analysis,
        test_result=test_result,
        dynamic_coverage=dynamic_coverage,
        use_static=use_static,
        use_dynamic=use_dynamic,
        use_sbfl=use_sbfl,
        use_test_name_hints=use_test_name_hints,
        use_traceback=use_traceback,
        blind_mode=blind_mode,
    )

    observations: List[Observation] = []
    for name in base.get("failing_tests", []):
        observations.append(
            Observation(
                observation_id=name,
                kind="failing_test",
                description=f"Failing test: {name}",
                source="test_results",
            )
        )

    evidence: List[Evidence] = []
    for candidate in base.get("ranked", []):
        comp = candidate.get("component")
        for ev in candidate.get("evidence", []):
            eid = f"E-{comp}-{len(evidence)}"
            evidence.append(
                Evidence(
                    evidence_id=eid,
                    kind=ev.get("source_type", "unknown"),
                    source_type=ev.get("source_type", "unknown"),
                    origin=ev.get("origin", "analysis"),
                    subject=ev.get("subject", ""),
                    target=comp,
                    location=comp,
                    strength=_strength(ev.get("source_type", ""), bool(ev.get("direct"))),
                    supports=[comp],
                    independence_key=f"{ev.get('source_type')}:{ev.get('origin')}:{ev.get('subject')}",
                    provenance={
                        "component": comp,
                        "direct": bool(ev.get("direct")),
                    },
                    raw={"direct": bool(ev.get("direct"))},
                )
            )

    # Add traceback hits as direct evidence.
    for hit in base.get("traceback_hits", []):
        comp = hit.get("component")
        if not comp:
            continue
        evidence.append(
            Evidence(
                evidence_id=f"E-traceback-{comp}",
                kind="traceback",
                source_type="traceback",
                origin="test_traceback",
                subject=hit.get("test", ""),
                target=comp,
                location=comp,
                strength="direct",
                supports=[comp],
                independence_key=f"traceback:{hit.get('test')}",
                provenance={"line": hit.get("line"), "file": hit.get("file")},
                raw={"line_range": hit.get("line_range")},
            )
        )

    hypotheses: List[Hypothesis] = []
    for candidate in base.get("ranked", []):
        comp = candidate.get("component")
        supporting = [e.evidence_id for e in evidence if e.target == comp]
        hypotheses.append(
            Hypothesis(
                hypothesis_id=f"H-{comp}",
                explanation=f"Defect may be in {comp}",
                location=comp,
                suspected_components=[comp],
                supporting_evidence=supporting,
                contradicting_evidence=[],
                missing_evidence=[] if supporting else ["source mapping"],
                assumptions=[],
                observed_symptoms=[o.observation_id for o in observations],
                unresolved=bool(base.get("abstain")),
            )
        )

    problem = DiagnosisProblem(
        name="software-debugging",
        description="Evidence-centered diagnosis for a Python project.",
        structure={
            "components": base.get("components", []),
            "modes": base.get("modes", {}),
        },
        observations=observations,
        constraints=[],
        uncertainties=[base.get("reason", "")] if base.get("reason") else [],
        missing_information=[] if not base.get("abstain") else [base.get("reason", "")],
    )

    pipeline = EvidenceCenteredPipeline(
        problem=problem,
        evidence=evidence,
        hypotheses=hypotheses,
        tie_epsilon=0.5,
        supported_threshold=4.0,
    )
    result = pipeline.run()

    # Preserve backward-compatible keys.
    if base.get("abstain"):
        result.outcome = OutcomeType.INSUFFICIENT
        result.experiments = []
        result.explanation["outcome"] = "insufficient"
        result.explanation["reason"] = base.get("reason", "insufficient evidence")

    out = dict(base)
    out["evidence_pipeline"] = result.to_dict()
    out["outcome"] = result.outcome.value
    out["experiments"] = [e.to_dict() for e in result.experiments]
    out["hypotheses"] = [h.to_dict() for h in result.hypotheses]
    return out
