"""Static source analysis for Python projects using AST.

Does not execute modules.  Reading and parsing are bounded by
``chaosmind.analysis.safety`` and every failure has an explicit status.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any, Dict, List, Set

from chaosmind.analysis.safety import (MAX_TOTAL_BYTES, parse_source)
from chaosmind.paths import to_posix


@dataclass
class FunctionInfo:
    name: str
    file: str
    lineno: int
    end_lineno: int = 0
    calls: List[str] = field(default_factory=list)


@dataclass
class ModuleInfo:
    path: str
    functions: List[FunctionInfo] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    classes: List[str] = field(default_factory=list)


@dataclass
class SourceAnalysis:
    modules: List[ModuleInfo] = field(default_factory=list)
    # test module path -> set of referenced source module/function names
    test_references: Dict[str, Set[str]] = field(default_factory=dict)
    # source component id (file::func) -> set of test files that reference it
    component_tests: Dict[str, Set[str]] = field(default_factory=dict)
    # Explicit per-file parse status and diagnostics (never hidden).
    parse_status: Dict[str, str] = field(default_factory=dict)
    diagnostics: List[Dict[str, Any]] = field(default_factory=list)

    def all_components(self) -> List[str]:
        out = []
        for m in self.modules:
            for f in m.functions:
                out.append(f"{m.path}::{f.name}")
        return out


def _analyze_file(root: str, rel: str) -> ModuleInfo:
    rel = to_posix(rel)
    mi = ModuleInfo(path=rel)
    parsed = parse_source(root, rel)
    tree = parsed.tree
    if tree is None:
        return mi
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for n in node.names:
                mi.imports.append(n.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mi.imports.append(node.module)
        elif isinstance(node, ast.ClassDef):
            mi.classes.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            calls = []
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    fn = None
                    if isinstance(sub.func, ast.Name):
                        fn = sub.func.id
                    elif isinstance(sub.func, ast.Attribute):
                        fn = sub.func.attr
                    if fn:
                        calls.append(fn)
            mi.functions.append(FunctionInfo(
                name=node.name, file=rel, lineno=node.lineno,
                end_lineno=getattr(node, "end_lineno", node.lineno) or node.lineno,
                calls=calls))
    return mi


def _record_diag(sa: SourceAnalysis, rel: str, parsed) -> None:
    sa.parse_status[rel] = parsed.status
    if parsed.status not in ("ok", "empty"):
        sa.diagnostics.append({
            "path": rel, "status": parsed.status,
            "message": parsed.message or parsed.status,
            "line": None,
        })


def analyze_project(root: str, source_files: List[str],
                    test_files: List[str]) -> SourceAnalysis:
    sa = SourceAnalysis()
    source_files = [to_posix(rel) for rel in source_files]
    test_files = [to_posix(rel) for rel in test_files]
    total_bytes = 0

    for rel in source_files:
        if total_bytes >= MAX_TOTAL_BYTES:
            sa.parse_status[rel] = "total_size_exceeded"
            sa.diagnostics.append({
                "path": rel, "status": "total_size_exceeded",
                "message": "project total input limit reached", "line": None})
            sa.modules.append(ModuleInfo(path=rel))
            continue
        parsed = parse_source(root, rel)
        total_bytes += parsed.size_bytes
        _record_diag(sa, rel, parsed)
        sa.modules.append(_module_from_parsed(rel, parsed.tree))

    source_func_names = set()
    for m in sa.modules:
        for f in m.functions:
            source_func_names.add(f.name)

    test_trees: Dict[str, ast.AST] = {}
    for tf in test_files:
        if total_bytes >= MAX_TOTAL_BYTES:
            sa.parse_status[tf] = "total_size_exceeded"
            sa.diagnostics.append({
                "path": tf, "status": "total_size_exceeded",
                "message": "project total input limit reached", "line": None})
            sa.test_references[tf] = set()
            continue
        parsed = parse_source(root, tf)
        total_bytes += parsed.size_bytes
        _record_diag(sa, tf, parsed)
        if parsed.tree is None:
            sa.test_references[tf] = set()
            continue
        test_trees[tf] = parsed.tree
        refs = set()
        for node in ast.walk(parsed.tree):
            if isinstance(node, ast.Call):
                fn = None
                if isinstance(node.func, ast.Name):
                    fn = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    fn = node.func.attr
                if fn and fn in source_func_names:
                    refs.add(fn)
            if isinstance(node, ast.Name) and node.id in source_func_names:
                refs.add(node.id)
        sa.test_references[tf] = refs

    for comp_name in source_func_names:
        tests = set()
        for tf, refs in sa.test_references.items():
            if comp_name in refs:
                tests.add(tf)
        for m in sa.modules:
            for f in m.functions:
                if f.name == comp_name:
                    cid = f"{m.path}::{f.name}"
                    sa.component_tests[cid] = tests
    return sa


def _module_from_parsed(rel: str, tree):
    rel = to_posix(rel)
    mi = ModuleInfo(path=rel)
    if tree is None:
        return mi
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for n in node.names:
                mi.imports.append(n.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mi.imports.append(node.module)
        elif isinstance(node, ast.ClassDef):
            mi.classes.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            calls = []
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    fn = None
                    if isinstance(sub.func, ast.Name):
                        fn = sub.func.id
                    elif isinstance(sub.func, ast.Attribute):
                        fn = sub.func.attr
                    if fn:
                        calls.append(fn)
            mi.functions.append(FunctionInfo(
                name=node.name, file=rel, lineno=node.lineno,
                end_lineno=getattr(node, "end_lineno", node.lineno) or node.lineno,
                calls=calls))
    return mi
