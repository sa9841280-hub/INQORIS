"""Generic software-debugging domain for arbitrary Python projects.

Uses ingestion and sandbox. Never executes project code on the host.
Only the concrete ``SimulatedSandbox`` may be injected, and only with an
explicit opt-in.  Production sandbox selection is fail-closed and own-created.
"""

from __future__ import annotations

from chaosmind.core.problem import (Constraint, KnowledgeItem, Objective,
                                    ProblemSpec, Variable)
from chaosmind.core.interfaces import DomainModule
from chaosmind.domains.base import DomainBase
from chaosmind.ingestion.project import ingest_project, ProjectSpec
from chaosmind.sandbox.base import Sandbox, ExecutionResult, ExecutionStatus
from chaosmind.sandbox.registry import get_sandbox
from chaosmind.sandbox.command import validate_command
from chaosmind.sandbox.simulated import SimulatedSandbox
from chaosmind.parsing.test_results import parse_test_output
from chaosmind.analysis.source import analyze_project
from chaosmind.analysis.safety import load_source
from .diagnosis import build_diagnosis
from .languages import analyze_source_text, registered_languages

_STATIC_MARKERS = {
    "TODO": 3.0,
    "FIXME": 3.0,
    "BUG": 3.0,
    "XXX": 2.0,
    "raise ": 1.0,
    "except": 0.5,
    "pass": 0.5,
}


class GenericDebuggingDomain(DomainBase):
    name = "software-debugging-generic"

    def __init__(self, project_path, sandbox=None, trusted_sandbox: bool = False,
                 allow_simulation: bool = False):
        self.project_path = project_path
        self.project = ingest_project(project_path)
        # Explicit injection is reduced to the concrete simulation backend.
        # A caller-supplied object, subclass or duck-typed FailClosedSandbox is
        # never accepted, and no self-reported flag can grant trust.
        if trusted_sandbox:
            raise ValueError(
                "trusted_sandbox injection is disabled; only the concrete "
                "SimulatedSandbox is accepted with allow_simulation=True")
        if sandbox is None:
            self.sandbox = get_sandbox("docker")
            self.is_simulation_only = False
        else:
            if type(sandbox) is not SimulatedSandbox:
                raise ValueError(
                    "only the concrete SimulatedSandbox may be injected; "
                    "arbitrary execution backends are not accepted")
            if not allow_simulation:
                raise ValueError(
                    "simulated sandbox requires allow_simulation=True and "
                    "is never treated as production execution")
            self.sandbox = sandbox
            self.is_simulation_only = True
        # Execution remains disabled while no verified isolation boundary exists.
        self.execution_available = False
        self.execution_reason = self.sandbox.availability_reason()
        if self.is_simulation_only:
            self.execution_reason = "simulation only; no real workload execution"
        self.analysis_mode = "static-only"
        self.dynamic_execution = "disabled"
        self._static_scores = self._compute_static_scores()

    def build_problem(self) -> ProblemSpec:
        src = self.project.source_files
        tests = self.project.test_files
        return ProblemSpec(
            name=f"debug:{self.project.name or self.project.root}",
            description=(
                "Diagnose defects in project at %s (%d source, %d test files)."
                % (self.project.root, len(src), len(tests))
            ),
            variables=[Variable("source_index", 0, max(0, len(src) - 1),
                                "index into discovered source files", "integer")]
            if src else [Variable("none", 0, 0, "no sources", "integer")],
            objectives=[Objective("suspiciousness", "maximize",
                                  "diagnostic suspiciousness")],
            constraints=[Constraint("sandbox", "execution only in verified sandbox",
                                    "inequality")],
            knowledge=[
                KnowledgeItem("Project ingested via generic ingestion.", "fact"),
                KnowledgeItem("Execution requires a verified sandbox.", "assumption"),
            ],
            assumptions=["No hidden ground truth is accessed."],
            missing_information=[] if self.execution_available else
            ["sandbox unavailable: " + self.execution_reason],
        )

    def _compute_static_scores(self):
        """Deterministic static suspicion score per discovered source file."""
        scores = {}
        self._language_analysis = {}
        for rel in self.project.source_files:
            read = load_source(self.project.root, rel, max_bytes=200_000, max_lines=5_000)
            text = read.text or ""
            analysis = analyze_source_text(rel, text)
            self._language_analysis[rel] = analysis
            score = 0.0
            for marker, weight in _STATIC_MARKERS.items():
                score += weight * text.count(marker)
            # Add structural findings from the language analyzer (for example
            # bare except, mutable defaults, unsafe C calls). The analyzer is
            # deterministic and static-only.
            score += float(analysis.get("suspicious_score", 0.0))
            scores[rel] = score
        return scores

    def evaluator(self):
        sources = list(self.project.source_files)
        scores = self._static_scores

        def _eval(candidate):
            if not sources:
                return {"objective": 0.0, "feasible": True,
                        "constraint_violations": {}, "cost": 1.0}
            idx = int(candidate.get("source_index", 0))
            idx = max(0, min(len(sources) - 1, idx))
            rel = sources[idx]
            return {
                "objective": float(scores.get(rel, 0.0)),
                "feasible": True,
                "constraint_violations": {},
                "cost": 1.0,
            }
        return _eval

    def reference_solution(self):
        if not self.project.source_files:
            return {"values": {"source_index": 0}, "objective": 0.0}
        best = max(self.project.source_files,
                   key=lambda rel: self._static_scores.get(rel, 0.0))
        idx = list(self.project.source_files).index(best)
        return {"values": {"source_index": idx},
                "objective": float(self._static_scores.get(best, 0.0))}

    def baselines(self):
        return ["static_heuristic"]

    def static_scores(self):
        return dict(self._static_scores)

    def language_analysis(self):
        return dict(getattr(self, "_language_analysis", {}))

    def diagnose_static(self):
        """Build a static-only diagnosis report without executing target code."""
        sources = list(self.project.source_files)
        scores = self._static_scores
        ordered = sorted(sources, key=lambda r: (-scores.get(r, 0.0), r))
        hypotheses = [
            {
                "hypothesis_id": "H-source-" + rel,
                "explanation": "Defect may be in " + rel,
                "score": float(scores.get(rel, 0.0)),
                "rank": i + 1,
            }
            for i, rel in enumerate(ordered)
        ]
        best = ordered[0] if ordered else None
        proposed_fixes = []
        regression_tests = []
        if best is not None:
            proposed_fixes.append(
                "Inspect and repair the highest-scoring source file: " + best
            )
            regression_tests.append(
                "Add a focused test that reproduces the suspected defect in " + best
            )
            regression_tests.append(
                "Add a regression test for each public function in " + best
            )
        return {
            "analysis_mode": self.analysis_mode,
            "dynamic_execution": self.dynamic_execution,
            "executed_target_code": False,
            "supported_languages": registered_languages(),
            "language_analysis": dict(getattr(self, "_language_analysis", {})),
            "hypotheses": hypotheses,
            "evidence": [
                {"kind": "static_marker_score", "scores": dict(scores)},
                {"kind": "source_files", "count": len(sources)},
            ],
            "contradictions": [],
            "uncertainty": {
                "confidence": "low" if not best or scores.get(best, 0.0) == 0.0 else "medium",
                "reason": "Static marker scores only; no dynamic execution or coverage available.",
                "abstain": best is None,
            },
            "proposed_fixes": proposed_fixes,
            "regression_test_recommendations": regression_tests,
            "final_diagnosis": {
                "best_source": best,
                "best_score": float(scores.get(best, 0.0)) if best else 0.0,
                "abstain": best is None,
                "reason": ("No source files were discovered." if best is None
                           else "Selected by static marker score; not verified dynamically."),
            },
        }

    def ingestion_report(self):
        return self.project.to_dict()

    def sandbox_status(self):
        return {"available": self.execution_available,
                "simulation_only": self.is_simulation_only,
                "reason": self.execution_reason}

    def run_tests(self, command, config=None):
        from chaosmind.sandbox.base import SandboxConfig, ExecutionRequest
        errs = validate_command(command)
        if errs:
            return ExecutionResult(status=ExecutionStatus.REJECTED,
                                  error="; ".join(errs), backend="none")
        if config is None:
            config = SandboxConfig()
        cfg_errs = config.validate()
        if cfg_errs:
            return ExecutionResult(status=ExecutionStatus.REJECTED,
                                  error="; ".join(cfg_errs), backend="none")
        req = ExecutionRequest(command=list(command),
                               project_path=self.project.root)
        result = self.sandbox.run(req, config)
        if self.is_simulation_only:
            result.simulated = True
            result.backend = "simulated"
        return result

    def analyze_execution(self, result):
        """Convert an execution result into a small evidence summary."""
        simulated = self.is_simulation_only or bool(
            getattr(result, "simulated", False))
        summary = {
            "status": result.status.value,
            "exit_code": result.exit_code,
            "passed": (result.status.value == "success"
                       and (result.exit_code or 0) == 0
                       and not simulated),
            "simulated": simulated,
            "stdout_lines": len((result.stdout or "").splitlines()),
            "stderr_lines": len((result.stderr or "").splitlines()),
            "duration_seconds": result.duration_seconds,
            "error": result.error,
            "backend": result.backend,
        }
        return summary

    def diagnose(self, execution_result, framework="auto", blind_mode=False):
        parsed = parse_test_output(
            (execution_result.stdout or "") + "\n" + (execution_result.stderr or ""),
            framework=framework)
        sa = analyze_project(self.project.root,
                             self.project.source_files, self.project.test_files)
        diag = build_diagnosis(self.project.root, sa, parsed, blind_mode=blind_mode)
        diag["parsed_tests"] = {
            "framework": parsed.framework,
            "total": parsed.total,
            "passed": parsed.passed,
            "failed": parsed.failed,
            "errors": parsed.errors,
            "crashed": parsed.crashed,
            "parse_ok": parsed.parse_ok,
        }
        return diag