"""Execution adapter contract and registry for Phase 14.

Adapters are registered explicitly at the bottom of this module. There is no
filesystem scan and no import-time discovery. There is no external adapter.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from chaosmind.benchmark.generator import FAMILIES, make_task
from chaosmind.core.experiments import plan_experiments
from chaosmind.core.workflow import solve_problem
from chaosmind.experiments.environment import SyntheticEnvironment
from chaosmind.reproducibility.seeding import derive_seed
from chaosmind.unified.registry import get_domain, list_domains

from .errors import PlatformError, ValidationError

DEFAULT_TIMEOUT_SECONDS = 30
MAX_TIMEOUT_SECONDS = 300
MAX_INPUT_BYTES = 64 * 1024
DEFAULT_SIMULATION_BUDGET = 100.0

_FAMILY_BY_NAME = {family.name: family for family in FAMILIES}


class ExecutionError(PlatformError):
    status = 500
    code = "execution_error"


class AdapterNotFoundError(PlatformError):
    status = 404
    code = "adapter_not_found"


@dataclass
class ExecutionRequest:
    experiment_id: str
    inputs: Dict[str, Any] = field(default_factory=dict)
    parameters: Dict[str, Any] = field(default_factory=dict)
    metrics: List[Any] = field(default_factory=list)
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    seed: int = 0
    execution_mode: str = "simulated"


@dataclass
class ExecutionOutcome:
    status: str = "failed"
    output: Dict[str, Any] = field(default_factory=dict)
    metrics: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    error: Optional[Dict[str, Any]] = None
    adapter_id: str = ""
    adapter_version: str = "1"
    duration_ms: int = 0
    deterministic: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "output": self.output,
            "metrics": self.metrics,
            "warnings": list(self.warnings),
            "error": self.error,
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "duration_ms": self.duration_ms,
            "deterministic": self.deterministic,
        }


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(
            value, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "execution request contains non-serialisable JSON data: "
            + str(exc)) from exc


def _number(value: Any, field_name: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(field_name + " must be a number")
    number = float(value)
    if not math.isfinite(number) or number < 0.0 or (
            positive and number <= 0.0):
        raise ValidationError(
            field_name + (" must be a positive number" if positive
                          else " must be a finite non-negative number"))
    return number


def _parse_strategy(value: Any) -> str:
    if value is None:
        return "all"
    if not isinstance(value, str):
        raise ValidationError("parameters.strategy must be a string")
    strategy = value.strip()
    if strategy == "all":
        return strategy
    for prefix in ("first_k:", "random_k:"):
        if strategy.startswith(prefix):
            tail = strategy[len(prefix):]
            if tail.isdigit() and int(tail) >= 1:
                return strategy
    raise ValidationError(
        "parameters.strategy must be 'all', 'first_k:k' or 'random_k:k' "
        "with k >= 1")


class ExecutionAdapter:
    adapter_id = "base"
    adapter_version = "1"
    supported_modes: Tuple[str, ...] = ()

    def capabilities(self) -> Dict[str, Any]:
        raise NotImplementedError

    def validate_inputs(self, request: ExecutionRequest) -> None:
        raise NotImplementedError

    def execute(self, request: ExecutionRequest) -> ExecutionOutcome:
        raise NotImplementedError

    def _validate_common(self, request: ExecutionRequest, mode: str) -> None:
        if not isinstance(request, ExecutionRequest):
            raise ValidationError("request must be an ExecutionRequest")
        if request.execution_mode != mode:
            raise ValidationError(
                "adapter %s supports execution_mode %r, got %r"
                % (self.adapter_id, mode, request.execution_mode))
        if not isinstance(request.inputs, dict):
            raise ValidationError("inputs must be a JSON object")
        if not isinstance(request.parameters, dict):
            raise ValidationError("parameters must be a JSON object")
        if not isinstance(request.metrics, list):
            raise ValidationError("metrics must be a JSON array")
        if isinstance(request.seed, bool) or not isinstance(request.seed, int):
            raise ValidationError("seed must be an integer")
        _canonical_json(request.inputs)
        _canonical_json(request.parameters)
        _canonical_json(request.metrics)

    def _failed_outcome(self, error: Dict[str, Any],
                        duration_ms: int) -> ExecutionOutcome:
        try:
            deterministic = bool(self.capabilities().get("deterministic", False))
        except Exception:
            deterministic = False
        return ExecutionOutcome(
            status="failed", output={}, metrics={}, warnings=[],
            error=error, adapter_id=self.adapter_id,
            adapter_version=self.adapter_version, duration_ms=duration_ms,
            deterministic=deterministic)


class DeterministicSimulationAdapter(ExecutionAdapter):
    """Deterministic synthetic simulation using SyntheticEnvironment."""

    adapter_id = "deterministic_simulation"
    adapter_version = "1"
    supported_modes = ("simulated",)

    def capabilities(self) -> Dict[str, Any]:
        return {
            "deterministic": True,
            "supported_modes": list(self.supported_modes),
            "families": sorted(_FAMILY_BY_NAME),
            "strategies": ["all", "first_k:k", "random_k:k"],
            "max_timeout_seconds": MAX_TIMEOUT_SECONDS,
            "max_input_bytes": MAX_INPUT_BYTES,
            "real_world_validation": False,
        }

    def validate_inputs(self, request: ExecutionRequest) -> None:
        self._validate_common(request, "simulated")
        parameters = request.parameters
        family = parameters.get("family", "easy")
        if not isinstance(family, str) or family not in _FAMILY_BY_NAME:
            raise ValidationError(
                "parameters.family must be one of: "
                + ", ".join(sorted(_FAMILY_BY_NAME)))
        _parse_strategy(parameters.get("strategy"))
        _number(parameters.get("budget", DEFAULT_SIMULATION_BUDGET),
                "parameters.budget")
        _number(parameters.get("cost_per_eval", 1.0),
                "parameters.cost_per_eval", positive=True)

    def execute(self, request: ExecutionRequest) -> ExecutionOutcome:
        started = time.perf_counter()
        try:
            self.validate_inputs(request)
        except ValidationError as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            return self._failed_outcome(
                {"code": exc.code, "type": "ValidationError",
                 "message": exc.message}, elapsed)
        parameters = request.parameters
        family_name = parameters.get("family", "easy")
        strategy = _parse_strategy(parameters.get("strategy"))
        budget = float(parameters.get("budget", DEFAULT_SIMULATION_BUDGET))
        cost_per_eval = float(parameters.get("cost_per_eval", 1.0))
        inputs_text = _canonical_json(request.inputs)
        parameters_text = _canonical_json(request.parameters)
        run_seed = derive_seed(
            "deterministic_simulation", request.seed, inputs_text,
            parameters_text)
        task = make_task(_FAMILY_BY_NAME[family_name], "simulated", 0,
                         run_seed)
        rng = random.Random(run_seed)
        environment = SyntheticEnvironment(task)
        experiment_ids = [experiment.id for experiment in task.view.experiments]
        plan = plan_experiments(
            experiment_ids, cost_per_eval=cost_per_eval, budget=budget,
            strategy=strategy)
        outcomes = []
        total_cost = 0.0
        for experiment_id in plan.candidate_ids:
            execution = environment.execute(experiment_id, rng)
            outcomes.append({
                "experiment_id": execution.experiment_id,
                "outcome": execution.outcome,
                "outcome_index": execution.outcome_index,
                "cost": execution.cost,
            })
            total_cost += execution.cost
        digest_payload = {
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "seed": request.seed,
            "inputs": request.inputs,
            "parameters": request.parameters,
            "family": family_name,
            "strategy": plan.strategy,
            "outcomes": outcomes,
        }
        digest = hashlib.sha256(
            _canonical_json(digest_payload).encode("utf-8")).hexdigest()
        output = {
            "execution_mode": "simulated",
            "evidence_label": "SIMULATED",
            "real_world_validation": False,
            "digest": digest,
            "seed": request.seed,
            "task_id": task.task_id,
            "family": family_name,
            "strategy": plan.strategy,
            "planned": list(plan.candidate_ids),
            "outcomes": outcomes,
        }
        metrics = {
            "n_experiments": len(outcomes),
            "total_cost": round(total_cost, 9),
            "digest": digest,
        }
        elapsed = int((time.perf_counter() - started) * 1000)
        return ExecutionOutcome(
            status="completed", output=output, metrics=metrics, warnings=[],
            error=None, adapter_id=self.adapter_id,
            adapter_version=self.adapter_version, duration_ms=elapsed,
            deterministic=True)


class SolverWorkflowAdapter(ExecutionAdapter):
    """Runs the existing solve_problem workflow on a registered domain."""

    adapter_id = "solver_workflow"
    adapter_version = "1"
    supported_modes = ("automated",)

    def capabilities(self) -> Dict[str, Any]:
        return {
            "deterministic": True,
            "supported_modes": list(self.supported_modes),
            "domains": sorted(d["name"] for d in list_domains()),
            "max_timeout_seconds": MAX_TIMEOUT_SECONDS,
            "max_input_bytes": MAX_INPUT_BYTES,
            "real_world_validation": False,
        }

    def validate_inputs(self, request: ExecutionRequest) -> None:
        self._validate_common(request, "automated")
        domain = request.inputs.get("domain")
        known = sorted(d["name"] for d in list_domains())
        if not isinstance(domain, str) or domain not in known:
            raise ValidationError(
                "inputs.domain must be one of: " + ", ".join(known))
        parameters = request.parameters
        if "n_candidates" in parameters:
            value = parameters["n_candidates"]
            if (isinstance(value, bool) or not isinstance(value, int)
                    or value < 1 or value > 500):
                raise ValidationError(
                    "parameters.n_candidates must be an integer between "
                    "1 and 500")
        if "budget" in parameters:
            _number(parameters["budget"], "parameters.budget")
        if "tolerance" in parameters:
            value = parameters["tolerance"]
            if (isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(float(value))
                    or float(value) < 0.0):
                raise ValidationError(
                    "parameters.tolerance must be a finite non-negative "
                    "number")
        if "strategy" in parameters:
            _parse_strategy(parameters["strategy"])

    def execute(self, request: ExecutionRequest) -> ExecutionOutcome:
        started = time.perf_counter()
        try:
            self.validate_inputs(request)
        except ValidationError as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            return self._failed_outcome(
                {"code": exc.code, "type": "ValidationError",
                 "message": exc.message}, elapsed)
        domain_name = request.inputs["domain"]
        parameters = request.parameters
        try:
            domain = get_domain(domain_name)
            problem = domain.build_problem()
            evaluator = domain.evaluator()
            result = solve_problem(
                problem, evaluator, seed=request.seed,
                n_candidates=parameters.get("n_candidates"),
                budget=parameters.get("budget"),
                tolerance=parameters.get("tolerance"),
                strategy=parameters.get("strategy", "all"))
        except Exception as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            return self._failed_outcome(
                {"code": "solver_error", "type": type(exc).__name__,
                 "message": str(exc)}, elapsed)
        final = result.get("final") or {}
        summary = {
            "execution_mode": "automated",
            "real_world_validation": False,
            "problem_name": result.get("problem_name"),
            "problem_fingerprint": result.get("problem_fingerprint"),
            "best": final.get("best"),
            "abstain": final.get("abstain"),
            "reason": final.get("reason"),
            "n_candidates": len(result.get("candidates") or []),
            "n_records": len(result.get("records") or []),
            "n_contradictions": len(result.get("contradictions") or []),
        }
        digest_payload = {
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "seed": request.seed,
            "inputs": request.inputs,
            "parameters": request.parameters,
            "problem_fingerprint": summary["problem_fingerprint"],
            "final": final,
        }
        digest = hashlib.sha256(
            _canonical_json(digest_payload).encode("utf-8")).hexdigest()
        output = dict(summary)
        output["digest"] = digest
        output["seed"] = request.seed
        metrics = {
            "n_candidates": summary["n_candidates"],
            "n_records": summary["n_records"],
            "n_contradictions": summary["n_contradictions"],
            "digest": digest,
        }
        elapsed = int((time.perf_counter() - started) * 1000)
        return ExecutionOutcome(
            status="completed", output=output, metrics=metrics, warnings=[],
            error=None, adapter_id=self.adapter_id,
            adapter_version=self.adapter_version, duration_ms=elapsed,
            deterministic=True)


# ----------------------------------------------------------------------
# Registry: explicit registration only, no filesystem scan
# ----------------------------------------------------------------------
_VALID_MODES = ("simulated", "automated", "external")
_ADAPTERS: Dict[str, ExecutionAdapter] = {}


def register_adapter(adapter: ExecutionAdapter) -> ExecutionAdapter:
    if not isinstance(adapter, ExecutionAdapter):
        raise ValidationError("adapter must be an ExecutionAdapter")
    adapter_id = getattr(adapter, "adapter_id", None)
    if not isinstance(adapter_id, str) or not adapter_id.strip():
        raise ValidationError("adapter_id is required")
    modes = getattr(adapter, "supported_modes", None)
    if not isinstance(modes, tuple) or not modes:
        raise ValidationError("supported_modes must be a non-empty tuple")
    for mode in modes:
        if not isinstance(mode, str) or mode not in _VALID_MODES:
            raise ValidationError(
                "unsupported execution mode declared: %r" % (mode,))
    # "external" is accepted only when the adapter declares it in
    # supported_modes. No installed adapter declares it.
    if adapter_id in _ADAPTERS:
        raise ValidationError(
            "execution adapter is already registered: " + adapter_id)
    _ADAPTERS[adapter_id] = adapter
    return adapter


def get_adapter(adapter_id: str) -> ExecutionAdapter:
    adapter = _ADAPTERS.get(adapter_id)
    if adapter is None:
        raise AdapterNotFoundError(
            "execution adapter not found: " + str(adapter_id))
    return adapter


def list_adapters() -> List[Dict[str, Any]]:
    return [{
        "adapter_id": adapter.adapter_id,
        "adapter_version": adapter.adapter_version,
        "supported_modes": list(adapter.supported_modes),
        "capabilities": adapter.capabilities(),
    } for _, adapter in sorted(_ADAPTERS.items())]


register_adapter(DeterministicSimulationAdapter())
register_adapter(SolverWorkflowAdapter())
