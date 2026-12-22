"""Universal problem-solving core.

A domain-independent layer for specifying, analyzing, solving and explaining
problems. Domain-specific modules plug in through the interfaces in
``chaosmind.core.interfaces``.
"""

from .problem import (Variable, Objective, Constraint, KnowledgeItem,
                      ProblemSpec)
from .analysis import analyze_problem, validate_problem
from .hypotheses import Candidate, generate_candidates
from .experiments import ExperimentPlan, plan_experiments
from .execution import EvaluationRecord, run_evaluation
from .evidence import compare_candidates, verify_constraints, detect_contradictions
from .explanation import final_explanation
from .interfaces import DomainModule

from .diagnosis import (
    Observation, Evidence, Hypothesis, Experiment, DiagnosisProblem,
    DiagnosisResult, OutcomeType, EvidenceCenteredPipeline,
    ScoringWeights, validate_outcome_likelihoods,
    ProbabilityValidationError,
)
from .experiment_selection import (
    compare_selection_strategies, experiment_information_gain,
    SelectionPolicy,
)
from .adaptive_loop import (
    AdaptiveLoop, AdaptiveResult, AdaptiveStep, run_adaptive_loop,
    AdaptiveProblemSolver, ExperimentEvidenceRecord, HypothesisUpdate,
    run_non_adaptive_loop,
)
from .domain_adaptive import adapt_domain, domain_supports_adaptive

__all__ = [
    "Variable", "Objective", "Constraint", "KnowledgeItem", "ProblemSpec",
    "analyze_problem", "validate_problem",
    "Candidate", "generate_candidates",
    "ExperimentPlan", "plan_experiments",
    "EvaluationRecord", "run_evaluation",
    "compare_candidates", "verify_constraints", "detect_contradictions",
    "final_explanation", "DomainModule",
    "Observation", "Evidence", "Hypothesis", "Experiment", "DiagnosisProblem",
    "DiagnosisResult", "OutcomeType", "EvidenceCenteredPipeline",
    "ScoringWeights", "validate_outcome_likelihoods", "ProbabilityValidationError",
    "compare_selection_strategies", "experiment_information_gain", "SelectionPolicy",
    "AdaptiveLoop", "AdaptiveResult", "AdaptiveStep", "run_adaptive_loop",
    "AdaptiveProblemSolver", "ExperimentEvidenceRecord", "HypothesisUpdate",
    "run_non_adaptive_loop", "adapt_domain", "domain_supports_adaptive",
]