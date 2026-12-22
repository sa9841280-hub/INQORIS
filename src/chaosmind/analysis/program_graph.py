"""Program relationship graph for Python source snapshots.

The graph records modules, functions, calls, parameters, assignments, returns,
uses and import bindings. It is built from ``ast`` only: no project code is
imported or executed.

Every node and edge keeps a canonical source path and line. Relationships that
cannot be resolved are kept as explicit unresolved edges with a reason. Two
same-named symbols are never merged without an import binding or same-module
definition.
"""

from __future__ import annotations

import ast
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from chaosmind.analysis.safety import (MAX_TOTAL_BYTES, parse_source)
from chaosmind.analysis.static_reasoning import (_literal_group, _type_family,
                                                 _terminates)
from chaosmind.paths import PathContractError, resolve_in_root

MAX_NODES = 20000
MAX_EDGES = 50000
MAX_CYCLES = 20
MAX_CYCLE_STEPS = 50000


@dataclass
class ProgramGraph:
    nodes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    edges: List[Dict[str, Any]] = field(default_factory=list)
    unresolved: List[Dict[str, Any]] = field(default_factory=list)
    cycles: List[List[str]] = field(default_factory=list)
    module_names: Dict[str, str] = field(default_factory=dict)
    analysis: Dict[str, Any] = field(default_factory=dict)
    truncated: bool = False

    def add_node(self, node_id: str, kind: str, path: str, line: int,
                 end_line: int = 0, name: str = "", module: str = "",
                 data: Optional[Dict[str, Any]] = None) -> Optional[str]:
        if node_id in self.nodes:
            return node_id
        if len(self.nodes) >= MAX_NODES:
            self.truncated = True
            return None
        self.nodes[node_id] = {
            "id": node_id, "kind": kind, "path": path, "line": line,
            "end_line": end_line or line, "name": name, "module": module,
            "data": data or {},
        }
        return node_id

    def add_edge(self, kind: str, source: str, target: str, path: str,
                 line: int = 0, resolved: bool = True, reason: str = "",
                 data: Optional[Dict[str, Any]] = None) -> None:
        if len(self.edges) >= MAX_EDGES:
            self.truncated = True
            return
        edge = {"kind": kind, "source": source, "target": target,
                "path": path, "line": line, "resolved": resolved,
                "reason": reason, "data": data or {}}
        self.edges.append(edge)
        if not resolved:
            self.unresolved.append(edge)

    def stats(self) -> Dict[str, Any]:
        node_kinds: Dict[str, int] = {}
        for node in self.nodes.values():
            node_kinds[node["kind"]] = node_kinds.get(node["kind"], 0) + 1
        edge_kinds: Dict[str, int] = {}
        for edge in self.edges:
            edge_kinds[edge["kind"]] = edge_kinds.get(edge["kind"], 0) + 1
        return {
            "nodes": len(self.nodes),
            "edges": len(self.edges),
            "node_kinds": dict(sorted(node_kinds.items())),
            "edge_kinds": dict(sorted(edge_kinds.items())),
            "unresolved_edges": len(self.unresolved),
            "unresolved_imports": sum(1 for edge in self.unresolved
                                      if edge["kind"] == "imports"),
            "unresolved_calls": sum(1 for edge in self.unresolved
                                    if edge["kind"] == "calls"),
            "cycles": [list(cycle) for cycle in self.cycles],
            "truncated": self.truncated,
            "bounds": {"max_nodes": MAX_NODES, "max_edges": MAX_EDGES},
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "nodes": list(self.nodes.values()),
            "edges": list(self.edges),
            "unresolved": list(self.unresolved),
            "cycles": [list(cycle) for cycle in self.cycles],
            "stats": self.stats(),
        }


def _module_name(relative: str) -> str:
    path = relative[:-3] if relative.endswith(".py") else relative
    parts = path.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _enclosing_function(node, parents):
    current = parents.get(node)
    while current is not None:
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return current
        current = parents.get(current)
    return None


def _function_id(path: str, node) -> str:
    return f"func:{path}:{node.lineno}:{getattr(node, 'col_offset', 0)}"


def _call_name(node) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        value = node.func.value
        if isinstance(value, ast.Name):
            return f"{value.id}.{node.func.attr}"
        return f"? .{node.func.attr}"
    return "?"


def _own_returns(node):
    found = []
    stack = list(ast.iter_child_nodes(node))
    while stack:
        current = stack.pop()
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                                ast.ClassDef)):
            continue
        if isinstance(current, ast.Return):
            found.append(current)
        stack.extend(ast.iter_child_nodes(current))
    return sorted(found, key=lambda item: item.lineno)


class _Builder:
    def __init__(self, root: str, source_files: Iterable[str]) -> None:
        self.root = root
        self.source_files = sorted(source_files)
        self.graph = ProgramGraph()
        self.trees: Dict[str, Tuple[ast.Module, Dict[Any, Any]]] = {}
        self.module_names: Dict[str, str] = {}
        self.modules: Dict[str, str] = {}
        self.module_nodes: Dict[str, str] = {}
        self.module_functions: Dict[str, Dict[str, str]] = {}
        self.module_classes: Dict[str, Dict[str, str]] = {}
        self.module_vars: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        self.bindings: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self.functions: Dict[str, Dict[str, Any]] = {}
        self.calls: List[Dict[str, Any]] = []
        self.call_by_ast: Dict[int, str] = {}
        self.var_to_call: Dict[Tuple[str, str], str] = {}
        self.assigned: Dict[str, set] = {}
        self.import_var_uses: List[Dict[str, Any]] = []
        self.parse_errors: List[Dict[str, Any]] = []

    # ---------------------------------------------------------------- parse
    def parse(self) -> None:
        total_bytes = 0
        for relative in self.source_files:
            if total_bytes >= MAX_TOTAL_BYTES:
                self.graph.truncated = True
                self.parse_errors.append({"path": relative, "line": None,
                                          "message": "project total input limit reached",
                                          "status": "total_size_exceeded"})
                continue
            parsed = parse_source(self.root, relative)
            total_bytes += parsed.size_bytes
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
            self.trees[relative] = (tree, parents)
            module = _module_name(relative)
            self.module_names[relative] = module
            self.modules[module] = relative

    def add_modules_and_functions(self) -> None:
        for relative, (tree, parents) in self.trees.items():
            module = self.module_names[relative]
            module_node = self.graph.add_node(
                f"module:{relative}", "module", relative, 1, name=module,
                module=module, data={"source": relative})
            self.module_nodes[module] = module_node
            self.module_functions[module] = {}
            self.module_classes[module] = {}
            self.module_vars[module] = {}
            self.bindings[module] = {}

            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    class_id = self.graph.add_node(
                        f"class:{relative}:{node.lineno}", "class", relative,
                        node.lineno, getattr(node, "end_lineno", node.lineno),
                        name=node.name, module=module)
                    self.module_classes[module][node.name] = class_id
                    self.graph.add_edge("contains", module_node, class_id,
                                        relative, node.lineno)
                    for child in node.body:
                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            self._add_function(relative, module, child,
                                               class_id=class_id,
                                               qualname=f"{node.name}.{child.name}")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._add_function(relative, module, node)

            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            group = _type_family(_literal_group(node.value))
                            self.module_vars[module].setdefault(target.id, []).append({
                                "line": node.lineno, "family": group,
                                "family_raw": _literal_group(node.value)})

    def _add_function(self, relative: str, module: str, node,
                      class_id: Optional[str] = None,
                      qualname: Optional[str] = None) -> None:
        function_id = _function_id(relative, node)
        args = node.args
        data = {
            "id": function_id,
            "path": relative,
            "module": module,
            "name": qualname or node.name,
            "simple_name": node.name,
            "params": [arg.arg for arg in args.posonlyargs + args.args],
            "args": [arg.arg for arg in args.args],
            "posonly": [arg.arg for arg in args.posonlyargs],
            "kwonly": [arg.arg for arg in args.kwonlyargs],
            "defaults": len(args.defaults),
            "vararg": args.vararg is not None,
            "kwarg": args.kwarg is not None,
            "line": node.lineno,
            "end_line": getattr(node, "end_lineno", node.lineno) or node.lineno,
            "returns": [],
            "is_method": class_id is not None,
            "terminates": _terminates(node.body),
        }
        self.functions[function_id] = data
        node_id = self.graph.add_node(function_id, "function", relative,
                                      node.lineno, data["end_line"],
                                      name=data["name"], module=module,
                                      data=data)
        if class_id is None:
            self.module_functions[module].setdefault(node.name, function_id)
        self.graph.add_edge("contains", self.module_nodes[module], node_id,
                            relative, node.lineno,
                            data={"class": class_id or ""})

    # --------------------------------------------------------------- imports
    def resolve_imports(self) -> None:
        for relative, (tree, _) in self.trees.items():
            module = self.module_names[relative]
            module_node = self.module_nodes[module]
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self._resolve_import(relative, module, module_node,
                                             node, alias.name, None,
                                             alias.asname or alias.name.split(".")[0])
                elif isinstance(node, ast.ImportFrom):
                    source = self._resolve_from_module(module, node.module,
                                                       node.level)
                    for alias in node.names:
                        self._resolve_from(relative, module, module_node, node,
                                           source, alias.name,
                                           alias.asname or alias.name,
                                           node.level)

    @staticmethod
    def _resolve_from_module(current: str, name: Optional[str], level: int) -> str:
        if level == 0:
            return name or ""
        parts = current.split(".")
        base = parts[:-level] if level <= len(parts) else []
        if name:
            return ".".join(base + name.split("."))
        return ".".join(base)

    def _resolve_import(self, relative, module, module_node, node, name,
                        _symbol, binding_name) -> None:
        target_module = name if name in self.modules else self._prefix_module(name)
        binding = {"kind": "module", "target_module": target_module or name,
                   "target_name": "", "line": node.lineno, "imported": name}
        self.bindings[module][binding_name] = binding
        if target_module and target_module in self.modules:
            self.graph.add_edge("imports", module_node,
                                self.module_nodes[target_module], relative,
                                node.lineno,
                                data={"alias": binding_name, "imported": name})
        else:
            self.graph.add_edge("imports", module_node, "", relative,
                                node.lineno, resolved=False,
                                reason="module_not_found",
                                data={"alias": binding_name, "imported": name})

    def _resolve_from(self, relative, module, module_node, node, source,
                      symbol, binding_name, level) -> None:
        target_module = source if source in self.modules else None
        binding: Dict[str, Any] = {"kind": "unresolved",
                                   "target_module": source, "target_name": symbol,
                                   "line": node.lineno, "imported": symbol}
        self.bindings[module][binding_name] = binding
        if symbol == "*":
            binding["reason"] = "star_import"
            self.graph.add_edge("imports", module_node, "", relative,
                                node.lineno, resolved=False,
                                reason="star_import",
                                data={"imported": "*"})
            return
        if target_module is None:
            submodule = f"{source}.{symbol}" if source else symbol
            if submodule in self.modules:
                target_module = submodule
            else:
                self.graph.add_edge("imports", module_node, "", relative,
                                    node.lineno, resolved=False,
                                    reason="module_not_found",
                                    data={"imported": f"{source}.{symbol}"})
                return
        if target_module in self.modules and source in self.modules:
            self.graph.add_edge("imports", module_node,
                                self.module_nodes[target_module], relative,
                                node.lineno,
                                data={"alias": binding_name, "imported": symbol})
            modules_to_try = [target_module]
            if target_module != source:
                modules_to_try.insert(0, source)
        else:
            modules_to_try = [m for m in (target_module, source) if m in self.modules]
            if target_module in self.modules:
                self.graph.add_edge("imports", module_node,
                                    self.module_nodes[target_module], relative,
                                    node.lineno,
                                    data={"alias": binding_name, "imported": symbol})

        for candidate in modules_to_try:
            functions = self.module_functions.get(candidate, {})
            if symbol in functions:
                binding.update(kind="function", target_module=candidate,
                               target_name=symbol)
                self.graph.add_edge("imports_symbol", module_node,
                                    functions[symbol], relative, node.lineno,
                                    data={"alias": binding_name})
                return
            classes = self.module_classes.get(candidate, {})
            if symbol in classes:
                binding.update(kind="class", target_module=candidate,
                               target_name=symbol)
                self.graph.add_edge("imports_symbol", module_node,
                                    classes[symbol], relative, node.lineno,
                                    data={"alias": binding_name})
                return
            variables = self.module_vars.get(candidate, {})
            if symbol in variables:
                binding.update(kind="variable", target_module=candidate,
                               target_name=symbol)
                return
        binding["reason"] = "symbol_not_found"
        self.graph.add_edge("imports_symbol", module_node, "", relative,
                            node.lineno, resolved=False,
                            reason="symbol_not_found",
                            data={"alias": binding_name, "imported": symbol})

    def _prefix_module(self, name: str) -> Optional[str]:
        parts = name.split(".")
        while parts:
            candidate = ".".join(parts)
            if candidate in self.modules:
                return candidate
            parts.pop()
        return None

    # ----------------------------------------------------------------- calls
    def resolve_calls(self) -> None:
        for relative, (tree, parents) in self.trees.items():
            module = self.module_names[relative]
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                caller = _enclosing_function(node, parents)
                caller_id = _function_id(relative, caller) if caller else None
                call_id = f"call:{relative}:{node.lineno}:{node.col_offset}"
                callee_id, reason, candidates = self._resolve_callee(node, module)
                positional = [arg.id if isinstance(arg, ast.Name) else ""
                              for arg in node.args]
                keywords = [keyword.arg for keyword in node.keywords
                            if keyword.arg is not None]
                self.graph.add_node(call_id, "call", relative, node.lineno,
                                    getattr(node, "end_lineno", node.lineno),
                                    name=_call_name(node), module=module,
                                    data={"caller": caller_id, "callee": callee_id,
                                          "positional": positional,
                                          "keywords": keywords})
                problems: List[str] = []
                if callee_id:
                    problems = self._binding_problems(node, callee_id)
                    self.graph.add_edge("calls", call_id, callee_id, relative,
                                        node.lineno,
                                        data={"positional": positional,
                                              "keywords": keywords})
                    self._add_parameter_edges(call_id, node, callee_id, relative)
                else:
                    self.graph.add_edge("calls", call_id, "", relative,
                                        node.lineno, resolved=False,
                                        reason=reason,
                                        data={"candidates": candidates,
                                              "callee": _call_name(node)})
                self.call_by_ast[id(node)] = call_id
                self.calls.append({
                    "id": call_id, "path": relative, "line": node.lineno,
                    "module": module, "caller_id": caller_id,
                    "callee_id": callee_id, "callee_path":
                    self.functions[callee_id]["path"] if callee_id else "",
                    "callee_module": self.functions[callee_id]["module"]
                    if callee_id else "",
                    "callee_name": self.functions[callee_id]["simple_name"]
                    if callee_id else _call_name(node),
                    "positional": positional, "keywords": keywords,
                    "binding_problems": problems, "uses": [],
                })

    def _resolve_callee(self, node, module: str):
        if isinstance(node.func, ast.Name) and node.func.id == "__import__":
            return None, "dynamic_import", []
        if isinstance(node.func, ast.Attribute) \
                and isinstance(node.func.value, ast.Name) \
                and node.func.value.id == "importlib" \
                and node.func.attr == "import_module":
            return None, "dynamic_import", []
        if isinstance(node.func, ast.Name):
            name = node.func.id
            binding = self.bindings.get(module, {}).get(name)
            if binding:
                if binding["kind"] == "function":
                    target_module = binding["target_module"]
                    target = self.module_functions.get(target_module, {}).get(
                        binding["target_name"])
                    if target:
                        return target, "", []
                if binding["kind"] == "module":
                    return None, "module_call", []
                if binding["kind"] == "variable":
                    return None, "variable_call", []
                return None, "unresolved_symbol", []
            local = self.module_functions.get(module, {}).get(name)
            if local:
                return local, "", []
            elsewhere = [f for other, funcs in self.module_functions.items()
                         if other != module for f in funcs.values()
                         if self.functions[f]["simple_name"] == name]
            if elsewhere:
                return None, "ambiguous_target", elsewhere[:10]
            return None, "no_import_binding", []
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            base = node.func.value.id
            binding = self.bindings.get(module, {}).get(base)
            if binding and binding["kind"] == "module":
                target_module = binding["target_module"]
                target = self.module_functions.get(target_module, {}).get(
                    node.func.attr)
                if target:
                    return target, "", []
                return None, "missing_symbol", []
            return None, "attribute_call", []
        return None, "unsupported_call", []

    def _binding_problems(self, node, callee_id: str) -> List[str]:
        info = self.functions[callee_id]
        if any(isinstance(arg, ast.Starred) for arg in node.args):
            return []
        if any(keyword.arg is None for keyword in node.keywords):
            return []
        params = list(info["params"])
        bound = set(params[:len(node.args)])
        problems = []
        if len(node.args) > len(params) and not info["vararg"]:
            problems.append(f"{len(node.args)} positional arguments for "
                            f"{len(params)} parameters")
        keywords = {keyword.arg: keyword.value for keyword in node.keywords}
        for name in keywords:
            if name not in info["args"] + info["kwonly"] and not info["kwarg"]:
                problems.append(f"unexpected keyword '{name}'")
            if name in bound:
                problems.append(f"parameter '{name}' bound twice")
        required = params[:len(params) - info["defaults"]] if info["defaults"] else params
        for name in required:
            if name not in bound and name not in keywords \
                    and not info["vararg"] and not info["kwarg"]:
                problems.append(f"missing required argument '{name}'")
        return problems

    def _add_parameter_edges(self, call_id, node, callee_id, relative) -> None:
        params = self.functions[callee_id]["params"]
        for index, arg in enumerate(node.args):
            name = params[index] if index < len(params) else ""
            self.graph.add_edge("passes_argument", call_id,
                                callee_id, relative, node.lineno,
                                data={"index": index, "parameter": name,
                                      "argument": arg.id if isinstance(arg, ast.Name) else ""})
        for keyword in node.keywords:
            if keyword.arg:
                self.graph.add_edge("passes_argument", call_id, callee_id,
                                    relative, node.lineno,
                                    data={"index": None, "parameter": keyword.arg,
                                          "argument": keyword.value.id
                                          if isinstance(keyword.value, ast.Name) else ""})

    # ------------------------------------------------------- assignments etc.
    def resolve_assignments(self) -> None:
        for relative, (tree, parents) in self.trees.items():
            module = self.module_names[relative]
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                holder = _enclosing_function(node, parents)
                scope_id = _function_id(relative, holder) if holder else self.module_nodes[module]
                scope_name = holder.name if holder else "<module>"
                assign_id = f"assign:{relative}:{node.lineno}:{node.col_offset}"
                self.graph.add_node(assign_id, "assign", relative, node.lineno,
                                    name=", ".join(t.id for t in node.targets
                                                   if isinstance(t, ast.Name)),
                                    module=module,
                                    data={"scope": scope_id, "function": scope_name})
                for target in node.targets:
                    if not isinstance(target, ast.Name):
                        continue
                    self.assigned.setdefault(scope_id, set()).add(target.id)
                    var_id = f"var:{scope_id}:{target.id}"
                    self.graph.add_node(var_id, "variable", relative, node.lineno,
                                        name=target.id, module=module,
                                        data={"scope": scope_id,
                                              "function": scope_name})
                    self.graph.add_edge("writes", assign_id, var_id, relative,
                                        node.lineno)
                    if isinstance(node.value, ast.Call):
                        call_id = self.call_by_ast.get(id(node.value))
                        if call_id:
                            self.graph.add_edge("call_result", call_id,
                                                assign_id, relative, node.lineno)
                            self.var_to_call[(scope_id, target.id)] = call_id

    def resolve_returns(self) -> None:
        for relative, (tree, _) in self.trees.items():
            module = self.module_names[relative]
            for function_id, data in list(self.functions.items()):
                if data["path"] != relative:
                    continue
                node = None
                for candidate in ast.walk(tree):
                    if isinstance(candidate, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                            and _function_id(relative, candidate) == function_id:
                        node = candidate
                        break
                if node is None:
                    continue
                for index, ret in enumerate(_own_returns(node)):
                    ret_id = f"return:{relative}:{ret.lineno}:{ret.col_offset}"
                    family_raw = _literal_group(ret.value) if ret.value is not None else None
                    family = _type_family(family_raw)
                    self.graph.add_node(ret_id, "return", relative, ret.lineno,
                                        name=data["simple_name"], module=module,
                                        data={"family": family,
                                              "family_raw": family_raw})
                    self.graph.add_edge("returns", function_id, ret_id,
                                        relative, ret.lineno)
                    data["returns"].append({"line": ret.lineno, "family": family,
                                            "family_raw": family_raw})

    def resolve_uses(self) -> None:
        for relative, (tree, parents) in self.trees.items():
            module = self.module_names[relative]
            for node in ast.walk(tree):
                if not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load):
                    continue
                holder = _enclosing_function(node, parents)
                scope_id = _function_id(relative, holder) if holder else self.module_nodes[module]
                function_name = holder.name if holder else None
                if node.id not in self.assigned.get(scope_id, set()):
                    binding = self.bindings.get(module, {}).get(node.id)
                    if binding and binding["kind"] == "variable":
                        use_id = self._record_use(relative, node, function_name,
                                                  module, node.id, scope_id)
                        target_module = binding.get("target_module", "")
                        target_name = binding.get("target_name", "")
                        target_node = self.module_nodes.get(target_module)
                        var_id = f"var:{target_node}:{target_name}" if target_node else ""
                        if var_id in self.graph.nodes:
                            self.graph.add_edge("references", use_id, var_id,
                                                relative, node.lineno,
                                                data={"alias": node.id})
                    continue
                var_id = f"var:{scope_id}:{node.id}"
                if var_id in self.graph.nodes:
                    use_id = f"use:{relative}:{node.lineno}:{node.col_offset}:{node.id}"
                    self.graph.add_node(use_id, "use", relative, node.lineno,
                                        name=node.id, module=module,
                                        data={"function": function_name})
                    self.graph.add_edge("reads", use_id, var_id, relative,
                                        node.lineno)

    def _record_use(self, relative, node, function_name, module, name, scope_id) -> str:
        use_id = f"use:{relative}:{node.lineno}:{node.col_offset}:{name}"
        self.graph.add_node(use_id, "use", relative, node.lineno, name=name,
                            module=module, data={"function": function_name})
        self.import_var_uses.append({
            "path": relative, "line": node.lineno, "module": module,
            "function": function_name, "alias": name})
        return use_id

    def resolve_operations(self) -> None:
        for relative, (tree, parents) in self.trees.items():
            module = self.module_names[relative]
            for node in ast.walk(tree):
                if not isinstance(node, (ast.BinOp, ast.Compare)):
                    continue
                holder = _enclosing_function(node, parents)
                caller_id = _function_id(relative, holder) if holder else None
                scope_id = caller_id or self.module_nodes[module]
                pairs = []
                if isinstance(node, ast.BinOp):
                    pairs = [(node.left, node.right, node.right)]
                else:
                    operands = [node.left] + list(node.comparators)
                    for left, right in zip(operands, operands[1:]):
                        pairs.append((left, right, right))
                for operand, counterpart, _ in pairs:
                    literal = _type_family(_literal_group(counterpart))
                    if not literal:
                        continue
                    call_id = None
                    if isinstance(operand, ast.Call):
                        call_id = self.call_by_ast.get(id(operand))
                    elif isinstance(operand, ast.Name):
                        call_id = self.var_to_call.get((scope_id, operand.id))
                    if call_id:
                        for call in self.calls:
                            if call["id"] == call_id:
                                call["uses"].append({
                                    "path": relative, "line": node.lineno,
                                    "operator": type(node.op).__name__
                                    if isinstance(node, ast.BinOp) else "Compare",
                                    "literal_family": literal,
                                    "function": holder.name if holder else None})
                                break
                    if isinstance(operand, ast.Name):
                        binding = self.bindings.get(module, {}).get(operand.id)
                        if binding and binding["kind"] == "variable":
                            self.import_var_uses.append({
                                "path": relative, "line": node.lineno,
                                "module": module,
                                "function": holder.name if holder else None,
                                "alias": operand.id,
                                "literal_family": literal,
                                "operator": type(node.op).__name__
                                if isinstance(node, ast.BinOp) else "Compare"})

    # ------------------------------------------------------------- cycles
    def detect_cycles(self) -> None:
        adjacency: Dict[str, List[str]] = {}
        for edge in self.graph.edges:
            if edge["kind"] == "imports" and edge["resolved"]:
                adjacency.setdefault(edge["source"], []).append(edge["target"])
        color: Dict[str, int] = {}
        stack: List[Tuple[str, int]] = []
        steps = 0
        found = 0

        def visit(start: str) -> None:
            nonlocal steps, found
            stack.append(start)
            color[start] = 1
            for target in adjacency.get(start, []):
                steps += 1
                if steps > MAX_CYCLE_STEPS or found >= MAX_CYCLES:
                    break
                state = color.get(target, 0)
                if state == 0:
                    visit(target)
                elif state == 1:
                    try:
                        index = [item[0] for item in stack].index(target)
                    except ValueError:
                        index = 0
                    self.graph.cycles.append([item[0] for item in stack[index:]])
                    found += 1
            color[start] = 2
            stack.pop()

        for node_id in adjacency:
            if color.get(node_id, 0) == 0:
                visit(node_id)
        # Calls can also cycle; bound the walk and detect simple loops.
        call_adj: Dict[str, List[str]] = {}
        for edge in self.graph.edges:
            if edge["kind"] == "calls" and edge["resolved"]:
                call_adj.setdefault(edge["target"], []).append(edge["source"])
        for function_id in call_adj:
            if function_id in call_adj.get(function_id, []):
                self.graph.cycles.append([function_id])

    def build(self) -> ProgramGraph:
        self.parse()
        self.add_modules_and_functions()
        self.resolve_imports()
        self.resolve_calls()
        self.resolve_assignments()
        self.resolve_returns()
        self.resolve_uses()
        self.resolve_operations()
        self.detect_cycles()
        self.graph.module_names = dict(self.module_names)
        self.graph.analysis = {
            "modules": dict(self.module_names),
            "module_nodes": dict(self.module_nodes),
            "functions": self.functions,
            "calls": self.calls,
            "module_vars": self.module_vars,
            "import_bindings": self.bindings,
            "import_var_uses": self.import_var_uses,
            "parse_errors": self.parse_errors,
        }
        return self.graph


def build_program_graph(root: str, source_files: Iterable[str]) -> ProgramGraph:
    return _Builder(root, source_files).build()
