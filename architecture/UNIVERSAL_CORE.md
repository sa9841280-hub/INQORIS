# Universal Problem-Solving Core

## Purpose

A domain-independent layer for specifying, analyzing, solving and explaining
problems. Domain modules plug in through the ``DomainModule`` interface.

## Modules

- ``chaosmind.core.problem`` — ``ProblemSpec``, ``Variable``, ``Objective``,
  ``Constraint``, ``KnowledgeItem``.
- ``chaosmind.core.analysis`` — validation, missing information,
  assumptions vs facts, uncertainty.
- ``chaosmind.core.hypotheses`` — candidate generation (random, grid, custom).
- ``chaosmind.core.experiments`` — experiment planning with cost and budget.
- ``chaosmind.core.execution`` — controlled evaluation with reproducibility.
- ``chaosmind.core.evidence`` — comparison, constraint verification,
  contradictions, uncertainty.
- ``chaosmind.core.explanation`` — final result, alternatives, trade-offs,
  abstention.
- ``chaosmind.core.interfaces`` — ``DomainModule`` protocol.

## Domain interface

A domain module implements ``DomainModule``:

- ``build_problem() -> ProblemSpec``
- ``evaluator() -> Callable[[dict], dict]`` returning objective, feasible,
  constraint_violations, cost.
- ``reference_solution() -> dict`` with ``values`` and ``objective``.
- ``baselines() -> list[str]``.

## Existing domains

- ``chaosmind.domains.engineering`` — constrained optimization.
- ``chaosmind.domains.scientific`` — parameter estimation.
- ``chaosmind.domains.software_debugging`` — static-only source/AST inspection
  through Evidence Layer V2. Caller-supplied target code is never imported or
  executed; dynamic target execution is explicitly unavailable.

## Trust and execution status

- External workload execution is disabled. See
  [TRUST_AND_EXECUTION_SECURITY.md](TRUST_AND_EXECUTION_SECURITY.md).
- Synthetic evidence never establishes production trust. Production
  authorization is disabled until an independent trust anchor exists.
- No verified OS isolation boundary exists. Manually constructed isolation
  reports remain unverified.
- Same-process checks are application safeguards, not a security boundary.
- The project is not production-ready.

## Adding a new domain

1. Create a package under ``chaosmind.domains.<name>``.
2. Implement ``DomainModule`` (or subclass ``DomainBase``).
3. Provide a demo under ``demos/<name>_demo/``.
4. Add tests under ``tests/``.

The core contains no software-debugging or engineering-specific assumptions.