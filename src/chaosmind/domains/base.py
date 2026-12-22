"""Base class for domain modules."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List

from chaosmind.core.interfaces import (
    DomainModule,
    validate_domain,
    validate_evaluation_result,
)
from chaosmind.core.problem import ProblemSpec
from typing import Callable, List, Tuple


class DomainBase(ABC):
    name: str = "base"

    @abstractmethod
    def build_problem(self) -> ProblemSpec:
        ...

    @abstractmethod
    def evaluator(self) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
        ...

    @abstractmethod
    def reference_solution(self) -> Dict[str, Any]:
        ...

    @abstractmethod
    def baselines(self) -> List[str]:
        ...

    def validate_contract(self) -> list[str]:
        """Return domain-contract errors. An empty list means valid."""
        return validate_domain(self)

    def validate_evaluation_result(self, result) -> list[str]:
        """Return evaluator-output errors. An empty list means valid."""
        return validate_evaluation_result(result)

    def has_capability(self, name: str) -> bool:
        """True when an optional capability is available."""
        return callable(getattr(self, name, None))

    def adaptive_hypotheses(self):
        from chaosmind.core.domain_adaptive import adapt_domain
        hypotheses, _, _ = adapt_domain(self)
        return hypotheses

    def adaptive_experiments(self):
        from chaosmind.core.domain_adaptive import adapt_domain
        _, experiments, _ = adapt_domain(self)
        return experiments

    def adaptive_executor(self):
        from chaosmind.core.domain_adaptive import adapt_domain
        _, _, executor = adapt_domain(self)
        return executor