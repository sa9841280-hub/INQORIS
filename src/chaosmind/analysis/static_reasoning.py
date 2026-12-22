"""Generic static reasoning over Python source.

This module reads source text and parses it with ``ast``. It never imports or
executes project code, and it never reads benchmark ground truth. It emits
evidence about structural relationships that are worth checking. A suspicious
expression is not a confirmed defect.

Evidence classes:

* ``direct``: the source is internally inconsistent in a demonstrable way
  (for example, a call that cannot bind to the declared parameters).
* ``inferred``: a property follows from the structure but may be intentional
  (for example, a function that returns a value on one path and falls through).
* ``heuristic``: a weak suspicion that needs confirmation.

Ranking uses fixed weights and diminishing returns. No probability is claimed.
"""

from __future__ import annotations

import ast
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from chaosmind.analysis.safety import (LIMITS, MAX_TOTAL_BYTES, parse_source)
from chaosmind.paths import PathContractError, canonical_repo_path, resolve_in_root

DIRECT = "direct"
INFERRED = "inferred"
HEURISTIC = "heuristic"
WEIGHTS = {DIRECT: 3.0, INFERRED: 2.0, HEURISTIC: 1.0}
CLASS_ORDER = {DIRECT: 3, INFERRED: 2, HEURISTIC: 1}
CONFIDENCE = {
    DIRECT: "high: direct static inconsistency",
    INFERRED: "medium: inferred from source structure",
    HEURISTIC: "low: heuristic suspicion, not confirmed",
}
ALLOWED_INPUT_KEYS = frozenset({"case_id", "snapshot_root", "source_files"})
_NUMERIC_TYPES = {"int", "float", "complex", "bool"}
_TEXT_TYPES = {"str", "bytes"}
_CONTAINER_TYPES = {"list", "tuple", "dict", "set"}
_TERMINATORS = (ast.Return, ast.Raise, ast.Break, ast.Continue)
_SELF_COMPARE = (ast.Eq, ast.NotEq, ast.Lt, ast.Gt, ast.LtE, ast.GtE)
_SELF_BINOP = (ast.Sub, ast.Div, ast.FloorDiv, ast.Mod)


@dataclass(frozen=True)
class StaticEvidence:
    evidence_type: str
    path: str
    line_start: int
    line_end: int
    function: Optional[str]
    symbol: Optional[str]
    relationship: str
    relevance: str
    evidence_class: str
    detail: str
    chain: Tuple[Dict[str, Any], ...] = ()

    @property
    def weight(self) -> float:
        return WEIGHTS[self.evidence_class]

    @property
    def confidence(self) -> str:
        return CONFIDENCE[self.evidence_class]

    @property
    def component(self) -> str:
        return f"{self.path}::{self.function or '<module>'}"

    @property
    def evidence_id(self) -> str:
        return "|".join((self.evidence_type, self.path, str(self.line_start),
                         str(self.line_end), self.function or "",
                         self.detail))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "evidence_type": self.evidence_type,
            "path": self.path,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "function": self.function,
            "symbol": self.symbol,
            "relationship": self.relationship,
            "relevance": self.relevance,
            "confidence": self.confidence,
            "evidence_class": self.evidence_class,
            "detail": self.detail,
            "weight": self.weight,
            "direct": self.evidence_class == DIRECT,
            "evidence_id": self.evidence_id,
            "chain": [dict(step) for step in self.chain],
        }

    def to_record(self):
        from chaosmind.evidence_v2.evidence import EvidenceRecord
        return EvidenceRecord(
            source_type="static_reasoning",
            origin=self.evidence_type,
            subject="static",
            target=self.component,
            collection_method="ast_static_analysis",
            direct=self.evidence_class == DIRECT,
            known_limitations=[self.confidence],
            reproducibility="deterministic given source snapshot",
            weight=self.weight,
            raw={"evidence_id": self.evidence_id, "detail": self.detail,
                 "evidence_class": self.evidence_class,
                 "chain": [dict(step) for step in self.chain]},
            file_path=self.path,
            line_number=self.line_start,
            line_range=(self.line_start, self.line_end),
        )


@dataclass
class StaticReasoningReport:
    source_files: List[str]
    evidence: List[StaticEvidence] = field(default_factory=list)
    parse_errors: List[Dict[str, Any]] = field(default_factory=list)
    functions_analyzed: int = 0
    candidates: List[Dict[str, Any]] = field(default_factory=list)
    file_ranking: List[str] = field(default_factory=list)
    abstain: bool = True
    reason: str = "no evidence"
    graph: Optional[Dict[str, Any]] = None
    chains: List[Dict[str, Any]] = field(default_factory=list)
    parse_statuses: Dict[str, str] = field(default_factory=dict)

    def evidence_records(self):
        return [item.to_record() for item in self.evidence]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_files": list(self.source_files),
            "abstain": self.abstain,
            "reason": self.reason,
            "candidates": self.candidates,
            "file_ranking": list(self.file_ranking),
            "evidence": [item.to_dict() for item in self.evidence],
            "parse_errors": list(self.parse_errors),
            "functions_analyzed": self.functions_analyzed,
            "graph": self.graph,
            "chains": list(self.chains),
            "parse_statuses": dict(self.parse_statuses),
            "analysis_limits": dict(LIMITS),
            "external_code_executed": False,
        }


class _NotConstant(Exception):
    pass


def _apply_binop(op, left, right):
    import operator
    table = {
        ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod, ast.Pow: operator.pow,
    }
    fn = table.get(type(op))
    if fn is None:
        raise _NotConstant()
    return fn(left, right)


def _apply_compare(op, left, right):
    import operator
    table = {
        ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
        ast.Gt: operator.gt, ast.LtE: operator.le, ast.GtE: operator.ge,
        ast.Is: operator.is_, ast.IsNot: operator.is_not,
    }
    fn = table.get(type(op))
    if fn is None:
        raise _NotConstant()
    return fn(left, right)


def _safe_eval(node) -> Tuple[bool, Any, Optional[str]]:
    """Evaluate a literal expression without calling project code.

    Returns ``(is_constant, value, error)``. ``error`` is set when the
    operands are constant but the operation raises at runtime.
    """
    try:
        value = _eval_node(node)
        return True, value, None
    except _NotConstant:
        return False, None, None
    except Exception as exc:
        return True, None, f"{type(exc).__name__}: {exc}"


def _eval_node(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Not, ast.USub, ast.UAdd)):
        value = _eval_node(node.operand)
        if isinstance(node.op, ast.Not):
            return not value
        if isinstance(node.op, ast.USub):
            return -value
        return +value
    if isinstance(node, ast.BoolOp):
        values = [_eval_node(value) for value in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        return any(values)
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval_node(comparator)
            if not _apply_compare(op, left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.BinOp):
        return _apply_binop(node.op, _eval_node(node.left), _eval_node(node.right))
    if isinstance(node, ast.IfExp):
        test = _eval_node(node.test)
        return _eval_node(node.body if test else node.orelse)
    raise _NotConstant()


def _literal_group(node) -> Optional[str]:
    if isinstance(node, ast.Constant):
        value = node.value
        if value is None:
            return "none"
        if isinstance(value, bool):
            return "bool"
        return type(value).__name__
    if isinstance(node, ast.JoinedStr):
        return "str"
    if isinstance(node, ast.List):
        return "list"
    if isinstance(node, ast.Tuple):
        return "tuple"
    if isinstance(node, ast.Dict):
        return "dict"
    if isinstance(node, ast.Set):
        return "set"
    return None


def _type_family(name: Optional[str]) -> Optional[str]:
    if name is None or name == "none":
        return None
    if name in _NUMERIC_TYPES:
        return "number"
    if name in _TEXT_TYPES:
        return "text"
    if name in _CONTAINER_TYPES:
        return "container"
    return name


def _own_nodes(node):
    """Yield nodes in a function body in source order.

    Nested function, lambda and class bodies are skipped.
    """
    collected = []
    stack = list(ast.iter_child_nodes(node))
    while stack:
        current = stack.pop()
        collected.append(current)
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                                ast.ClassDef)):
            continue
        stack.extend(ast.iter_child_nodes(current))
    collected.sort(key=lambda item: (getattr(item, "lineno", 0),
                                     getattr(item, "col_offset", 0)))
    return collected


def _terminates(statements: List[ast.stmt]) -> bool:
    if not statements:
        return False
    last = statements[-1]
    if isinstance(last, (ast.Return, ast.Raise)):
        return True
    if isinstance(last, ast.If):
        return bool(last.orelse) and _terminates(last.body) and _terminates(last.orelse)
    if isinstance(last, ast.Try):
        if last.finalbody and _terminates(last.finalbody):
            return True
        handlers_ok = all(_terminates(handler.body) for handler in last.handlers)
        return _terminates(last.body) and handlers_ok
    return False


def _enclosing_function(node, parents):
    current = parents.get(node)
    while current is not None:
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return current
        current = parents.get(current)
    return None


def _in_dead_constant_guard(node, parents: Dict[Any, Any]) -> bool:
    current = node
    while current in parents:
        parent = parents[current]
        if isinstance(parent, (ast.If, ast.While)):
            ok, value, error = _safe_eval(parent.test)
            if ok and error is None and not value:
                return True
        current = parent
    return False


def _is_union_annotation(node) -> bool:
    if node is None:
        return False
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return True
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) \
            and node.value.id in {"Union", "Optional"}:
        return True
    return False


class _FunctionInfo:
    def __init__(self, path: str, node) -> None:
        self.path = path
        self.node = node
        self.name = node.name
        self.posonly = [arg.arg for arg in node.args.posonlyargs]
        self.args = [arg.arg for arg in node.args.args]
        self.kwonly = [arg.arg for arg in node.args.kwonlyargs]
        self.defaults = len(node.args.defaults)
        self.kw_defaults = node.args.kw_defaults
        self.vararg = node.args.vararg is not None
        self.kwarg = node.args.kwarg is not None
        self.lineno = node.lineno
        self.end_lineno = getattr(node, "end_lineno", node.lineno) or node.lineno

    @property
    def positional_names(self) -> List[str]:
        return self.posonly + self.args

    @property
    def all_names(self) -> List[str]:
        return self.posonly + self.args + self.kwonly


class _Analyzer:
    def __init__(self, root: str, source_files: Iterable[str]) -> None:
        self.root = root
        self.source_files = sorted(source_files)
        self.evidence: List[StaticEvidence] = []
        self._seen = set()
        self.parse_errors: List[Dict[str, Any]] = []
        self.functions = 0
        self.trees: List[Tuple[str, ast.Module, Dict[Any, Any]]] = []
        self.function_infos: List[_FunctionInfo] = []
        self.by_name: Dict[str, List[_FunctionInfo]] = {}
        self.parse_statuses: Dict[str, str] = {}

    def add(self, item: StaticEvidence) -> None:
        if item.evidence_id in self._seen:
            return
        self._seen.add(item.evidence_id)
        self.evidence.append(item)

    def parse(self) -> None:
        total_bytes = 0
        for relative in self.source_files:
            if total_bytes >= MAX_TOTAL_BYTES:
                self.parse_statuses[relative] = "total_size_exceeded"
                self.parse_errors.append({"path": relative, "line": None,
                                          "message": "project total input limit reached",
                                          "status": "total_size_exceeded"})
                continue
            parsed = parse_source(self.root, relative)
            total_bytes += parsed.size_bytes
            self.parse_statuses[relative] = parsed.status
            if parsed.tree is None:
                self.parse_errors.append({"path": relative, "line": None,
                                          "message": parsed.message or parsed.status,
                                          "status": parsed.status})
                continue
            tree = parsed.tree
            parents: Dict[Any, Any] = {}
            for parent in ast.walk(tree):
                for child in ast.iter_child_nodes(parent):
                    parents[child] = parent
            self.trees.append((relative, tree, parents))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    info = _FunctionInfo(relative, node)
                    self.function_infos.append(info)
                    self.by_name.setdefault(info.name, []).append(info)
        self.functions = len(self.function_infos)

    def run(self) -> None:
        self.parse()
        for relative, tree, parents in self.trees:
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    self._check_call(node, relative, parents)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._check_function(relative, node)

    # -- calls ---------------------------------------------------------
    def _caller_name(self, node, parents) -> Optional[str]:
        holder = _enclosing_function(node, parents)
        return holder.name if holder is not None else None

    def _check_call(self, node, relative, parents) -> None:
        if not isinstance(node.func, ast.Name):
            return
        infos = self.by_name.get(node.func.id)
        if not infos or len(infos) != 1:
            return
        info = infos[0]
        if info.path != relative:
            return
        if any(isinstance(arg, ast.Starred) for arg in node.args):
            return
        if any(keyword.arg is None for keyword in node.keywords):
            return
        caller = self._caller_name(node, parents)
        positional = list(node.args)
        keywords = {keyword.arg: keyword.value for keyword in node.keywords}
        positional_names = info.positional_names

        problems: List[str] = []
        bound = set(positional_names[:len(positional)])
        if len(positional) > len(positional_names) and not info.vararg:
            problems.append(f"{len(positional)} positional arguments for "
                            f"{len(positional_names)} parameters")
        for name in keywords:
            if name not in info.args + info.kwonly and not info.kwarg:
                problems.append(f"unexpected keyword '{name}'")
            if name in bound:
                problems.append(f"parameter '{name}' bound twice")
        required = positional_names[:len(positional_names) - info.defaults] \
            if info.defaults else positional_names
        for name in required:
            if name not in bound and name not in keywords \
                    and not info.vararg and not info.kwarg:
                problems.append(f"missing required argument '{name}'")
        for name, default in zip(info.kwonly, info.kw_defaults):
            if default is None and name not in keywords and not info.kwarg:
                problems.append(f"missing required keyword-only argument '{name}'")
        if problems:
            self.add(StaticEvidence(
                evidence_type="call_binding_mismatch",
                path=relative, line_start=node.lineno,
                line_end=getattr(node, "end_lineno", node.lineno) or node.lineno,
                function=caller, symbol=info.name,
                relationship=f"call to '{info.name}' cannot bind to its signature",
                relevance="the call is inconsistent with the declared parameters",
                evidence_class=DIRECT,
                detail="; ".join(problems)))

        if keywords or len(positional) != len(positional_names) or len(positional) < 2:
            return
        simple = [arg.id for arg in positional if isinstance(arg, ast.Name)]
        if len(simple) != len(positional):
            return
        mismatches = [(index, name, positional_names[index])
                      for index, name in enumerate(simple)
                      if name in positional_names and name != positional_names[index]]
        if len(mismatches) >= 2:
            mapping = ", ".join(f"position {index + 1}: '{name}' "
                                f"matches parameter '{parameter}'"
                                for index, name, parameter in mismatches)
            self.add(StaticEvidence(
                evidence_type="argument_swap_suspicion",
                path=relative, line_start=node.lineno,
                line_end=getattr(node, "end_lineno", node.lineno) or node.lineno,
                function=caller, symbol=info.name,
                relationship=f"argument names map to other parameters of '{info.name}'",
                relevance="arguments may be passed in the wrong order",
                evidence_class=HEURISTIC,
                detail=mapping))

    # -- functions -----------------------------------------------------
    def _check_function(self, relative: str, node) -> None:
        name = node.name
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        own = list(_own_nodes(node))
        parents: Dict[Any, Any] = {}
        for parent in ast.walk(node):
            for descendant in ast.iter_child_nodes(parent):
                parents[descendant] = parent

        for child in own:
            if isinstance(child, (ast.If, ast.While)):
                if isinstance(child.test, ast.Constant):
                    continue
                ok, value, error = _safe_eval(child.test)
                if ok and error is None:
                    self.add(StaticEvidence(
                        evidence_type="constant_condition",
                        path=relative, line_start=child.test.lineno,
                        line_end=getattr(child.test, "end_lineno",
                                         child.test.lineno) or child.test.lineno,
                        function=name, symbol=None,
                        relationship=f"{type(child).__name__.lower()} condition is constant",
                        relevance="the branch cannot change at runtime",
                        evidence_class=DIRECT,
                        detail=f"condition evaluates to {value!r}"))

            if isinstance(child, (ast.BinOp, ast.Compare)):
                if _in_dead_constant_guard(child, parents):
                    continue
                ok, value, error = _safe_eval(child)
                if ok and error is not None:
                    self.add(StaticEvidence(
                        evidence_type="constant_expression_error",
                        path=relative, line_start=child.lineno,
                        line_end=getattr(child, "end_lineno", child.lineno) or child.lineno,
                        function=name, symbol=None,
                        relationship="constant operands raise at runtime",
                        relevance="the expression cannot produce a value",
                        evidence_class=DIRECT,
                        detail=error))

            if isinstance(child, ast.If) and child.orelse:
                body_dump = [ast.dump(item) for item in child.body]
                else_dump = [ast.dump(item) for item in child.orelse]
                if body_dump == else_dump:
                    self.add(StaticEvidence(
                        evidence_type="duplicate_branch",
                        path=relative, line_start=child.lineno,
                        line_end=getattr(child, "end_lineno", child.lineno) or child.lineno,
                        function=name, symbol=None,
                        relationship="both branches have the same body",
                        relevance="the condition has no effect",
                        evidence_class=HEURISTIC,
                        detail="if and else bodies are structurally identical"))

            if isinstance(child, ast.BinOp) and isinstance(child.op, _SELF_BINOP):
                if ast.dump(child.left) == ast.dump(child.right):
                    self.add(StaticEvidence(
                        evidence_type="self_operation",
                        path=relative, line_start=child.lineno,
                        line_end=getattr(child, "end_lineno", child.lineno) or child.lineno,
                        function=name, symbol=None,
                        relationship="both operands of the operation are the same",
                        relevance="the result is constant for most values",
                        evidence_class=HEURISTIC,
                        detail=f"same expression on both sides of {type(child.op).__name__}"))
            if isinstance(child, ast.Compare) and len(child.ops) == 1 \
                    and isinstance(child.ops[0], _SELF_COMPARE):
                if ast.dump(child.left) == ast.dump(child.comparators[0]):
                    self.add(StaticEvidence(
                        evidence_type="self_comparison",
                        path=relative, line_start=child.lineno,
                        line_end=getattr(child, "end_lineno", child.lineno) or child.lineno,
                        function=name, symbol=None,
                        relationship="both sides of the comparison are the same",
                        relevance="the comparison has a fixed result",
                        evidence_class=HEURISTIC,
                        detail=f"same expression on both sides of "
                               f"{type(child.ops[0]).__name__}"))

            for block in self._statement_blocks(child) + [node.body]:
                for index in range(len(block) - 1):
                    if isinstance(block[index], _TERMINATORS):
                        following = block[index + 1]
                        if isinstance(following, (ast.Return, ast.Raise)):
                            continue
                        self.add(StaticEvidence(
                            evidence_type="unreachable_statement",
                            path=relative,
                            line_start=following.lineno,
                            line_end=getattr(following, "end_lineno",
                                             following.lineno) or following.lineno,
                            function=name, symbol=None,
                            relationship="statement follows an unconditional exit",
                            relevance="the statement cannot run",
                            evidence_class=DIRECT,
                            detail=f"unreachable after "
                                   f"{type(block[index]).__name__.lower()}"))

        returns = [child for child in own if isinstance(child, ast.Return)]
        value_returns = [item for item in returns if item.value is not None]
        is_generator = any(isinstance(child, (ast.Yield, ast.YieldFrom))
                           for child in own)
        if value_returns and not is_generator and not _terminates(node.body):
            self.add(StaticEvidence(
                evidence_type="missing_return_path",
                path=relative, line_start=end, line_end=end,
                function=name, symbol=name,
                relationship="a value is returned on some paths only",
                relevance="another path falls through and returns None",
                evidence_class=HEURISTIC,
                detail="function end is reachable without a return value"))

        if not _is_union_annotation(node.returns):
            groups = {}
            for item in value_returns:
                group = _type_family(_literal_group(item.value))
                if group is None:
                    continue
                groups.setdefault(group, []).append(item)
            if len(groups) >= 2:
                first = min((items[0] for items in groups.values()),
                            key=lambda item: item.lineno)
                second = max((items[-1] for items in groups.values()),
                             key=lambda item: item.lineno)
                self.add(StaticEvidence(
                    evidence_type="return_type_conflict",
                    path=relative, line_start=first.lineno,
                    line_end=getattr(second, "end_lineno", second.lineno) or second.lineno,
                    function=name, symbol=name,
                    relationship="return expressions have different literal types",
                    relevance="the function returns inconsistent value types",
                    evidence_class=HEURISTIC,
                    detail="types: " + ", ".join(sorted(groups))))

        assigned: Dict[str, Tuple[str, int]] = {}
        for child in own:
            if not isinstance(child, ast.Assign):
                continue
            group = _type_family(_literal_group(child.value))
            if group is None:
                continue
            for target in child.targets:
                if not isinstance(target, ast.Name):
                    continue
                previous = assigned.get(target.id)
                if previous is None:
                    assigned[target.id] = (group, child.lineno)
                elif previous[0] != group:
                    self.add(StaticEvidence(
                        evidence_type="reassignment_type_conflict",
                        path=relative, line_start=child.lineno,
                        line_end=getattr(child, "end_lineno", child.lineno) or child.lineno,
                        function=name, symbol=target.id,
                        relationship=f"'{target.id}' is assigned a different type family",
                        relevance="the variable changes meaning within the function",
                        evidence_class=INFERRED,
                        detail=f"{previous[0]} at line {previous[1]}, "
                               f"then {group} at line {child.lineno}"))
                    assigned[target.id] = (group, child.lineno)

    @staticmethod
    def _statement_blocks(node) -> List[List[ast.stmt]]:
        blocks = []
        for attribute in ("body", "orelse", "finalbody"):
            value = getattr(node, attribute, None)
            if isinstance(value, list) and value and isinstance(value[0], ast.stmt):
                blocks.append(value)
        for handler in getattr(node, "handlers", []) or []:
            blocks.append(handler.body)
        return blocks


def rank_report(report: StaticReasoningReport) -> StaticReasoningReport:
    by_component: Dict[str, List[StaticEvidence]] = {}
    for item in report.evidence:
        by_component.setdefault(item.component, []).append(item)

    candidates = []
    for component, items in by_component.items():
        unique = {}
        for item in items:
            unique[item.evidence_id] = item
        ordered = sorted(unique.values(), key=lambda item: -item.weight)
        score = sum(item.weight / (index + 1) for index, item in enumerate(ordered))
        path, function = component.rsplit("::", 1)
        classes = sorted({item.evidence_class for item in unique.values()},
                         key=lambda name: -CLASS_ORDER[name])
        candidates.append({
            "component": component,
            "file": path,
            "function": None if function == "<module>" else function,
            "score": round(score, 9),
            "strongest_class": classes[0],
            "evidence_types": sorted({item.evidence_type for item in unique.values()}),
            "explanation": (
                f"{len(unique)} unique evidence item(s); strongest class "
                f"{classes[0]}; score {score:.3f}"),
            "evidence": [item.to_dict() for item in ordered],
        })
    candidates.sort(key=lambda item: (-item["score"], item["component"]))
    report.candidates = candidates

    files: Dict[str, float] = {}
    for candidate in candidates:
        files[candidate["file"]] = max(files.get(candidate["file"], 0.0),
                                       candidate["score"])
    report.file_ranking = [name for name, _ in
                           sorted(files.items(), key=lambda pair: (-pair[1], pair[0]))]

    if not candidates:
        report.abstain = True
        report.reason = "no static evidence found"
        return report
    top = candidates[0]
    tied = [item for item in candidates
            if abs(item["score"] - top["score"]) < 1e-9]
    if len(tied) > 1:
        report.abstain = True
        report.reason = (f"multiple candidates tied at score {top['score']:.3f}; "
                         "insufficient evidence to distinguish")
        return report
    report.abstain = False
    report.reason = f"ranked {len(candidates)} candidate(s) from static evidence"
    return report


def analyze_tree(root: str, source_files: Iterable[str]) -> StaticReasoningReport:
    files = sorted(source_files)
    analyzer = _Analyzer(root, files)
    analyzer.run()
    report = StaticReasoningReport(source_files=files,
                                   evidence=analyzer.evidence,
                                   parse_errors=analyzer.parse_errors,
                                   functions_analyzed=analyzer.functions,
                                   parse_statuses=analyzer.parse_statuses)
    return rank_report(report)


def validate_engine_input(payload: Dict[str, Any]) -> None:
    if not isinstance(payload, dict):
        raise ValueError("engine input must be an object")
    extra = sorted(set(payload) - ALLOWED_INPUT_KEYS)
    if extra:
        raise ValueError("engine input contains forbidden keys: " + ", ".join(extra))
    missing = sorted(ALLOWED_INPUT_KEYS - set(payload))
    if missing:
        raise ValueError("engine input is missing keys: " + ", ".join(missing))
    if not isinstance(payload["case_id"], str) or not payload["case_id"].strip():
        raise ValueError("case_id must be a non-empty string")
    root = payload["snapshot_root"]
    if not isinstance(root, str) or not os.path.isdir(root):
        raise ValueError("snapshot_root is not a directory")
    files = payload["source_files"]
    if not isinstance(files, list) or not files:
        raise ValueError("source_files must be a non-empty list")
    for relative in files:
        if not isinstance(relative, str) or not relative.strip():
            raise ValueError("source_files must contain non-empty strings")
        if canonical_repo_path(relative, root) != relative:
            raise ValueError(f"source path is not canonical: {relative}")
        resolve_in_root(relative, root, must_exist=True)


def diagnose(payload: Dict[str, Any]) -> Dict[str, Any]:
    validate_engine_input(payload)
    report = analyze_tree(payload["snapshot_root"], payload["source_files"])
    result = report.to_dict()
    result["case_id"] = payload["case_id"]
    return result


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: python -m chaosmind.analysis.static_reasoning INPUT OUTPUT",
              file=sys.stderr)
        return 2
    with open(argv[0], "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    try:
        result = diagnose(payload)
    except (ValueError, PathContractError) as exc:
        print(f"engine input rejected: {exc}", file=sys.stderr)
        return 2
    with open(argv[1], "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
