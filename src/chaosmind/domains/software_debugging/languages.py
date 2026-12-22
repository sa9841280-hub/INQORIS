"""Extensible language-specific static analysis adapters.

Only analyzers that genuinely parse source are registered as supported
languages:
- Python uses the standard-library ``ast`` parser (and ``tokenize`` for
  comments).
- C uses ``pycparser`` only when that optional package is importable.  If it
  is not importable, C files fall back to the generic text scanner and C is
  not listed in ``registered_languages()``.

Unsupported files use an explicit generic text scanner.  That scanner is not
claimed as language support and is excluded from ``registered_languages()``.
"""

from __future__ import annotations

import ast
import io
import tokenize
from typing import Any, Dict, List, Protocol, runtime_checkable

try:  # optional dependency; the core never requires it
    import pycparser as _pycparser
    from pycparser import c_parser as _c_parser
    _HAS_PYCPARSER = True
except Exception:  # pragma: no cover - depends on optional install
    _pycparser = None
    _c_parser = None
    _HAS_PYCPARSER = False


@runtime_checkable
class LanguageAnalyzer(Protocol):
    name: str
    extensions: tuple
    fallback: bool

    def analyze(self, rel_path: str, text: str) -> Dict[str, Any]:
        ...


_PYTHON_FINDING_WEIGHTS = {
    "bare_except": 3.0,
    "broad_except": 1.0,
    "mutable_default": 2.0,
    "comparison_to_none": 0.5,
    "todo_marker": 2.0,
    "bug_marker": 3.0,
}

_C_UNSAFE_FUNCTIONS = {
    "gets": 4.0,
    "strcpy": 3.0,
    "strcat": 3.0,
    "sprintf": 3.0,
    "vsprintf": 3.0,
    "scanf": 2.0,
    "system": 3.0,
}


def _comment_markers(text: str) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return findings
    for token in tokens:
        if token.type != tokenize.COMMENT:
            continue
        comment = token.string
        upper = comment.upper()
        for marker in ("FIXME", "TODO", "BUG", "XXX"):
            if marker in upper:
                kind = "bug_marker" if marker in ("FIXME", "BUG") else "todo_marker"
                findings.append({
                    "kind": kind,
                    "line": token.start[0],
                    "marker": marker,
                    "detail": "comment marker " + marker,
                })
    return findings


def _mutable_default(node: ast.AST) -> bool:
    if isinstance(node, (ast.List, ast.Dict, ast.Set)):
        return True
    if isinstance(node, ast.Call):
        func = node.func
        name = func.id if isinstance(func, ast.Name) else (
            func.attr if isinstance(func, ast.Attribute) else "")
        return name in ("list", "dict", "set")
    return False


class PythonLanguageAnalyzer:
    name = "python"
    extensions = (".py",)
    fallback = False

    def analyze(self, rel_path: str, text: str) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "language": self.name,
            "path": rel_path,
            "parse_ok": False,
            "fallback": False,
            "functions": 0,
            "classes": 0,
            "markers": {},
            "findings": [],
            "finding_counts": {},
            "suspicious_score": 0.0,
        }
        findings: List[Dict[str, Any]] = _comment_markers(text)
        if not findings:
            # marker counts kept for compatibility with earlier output shape
            upper = text.upper()
            for marker in ("TODO", "FIXME", "BUG", "XXX"):
                count = upper.count(marker)
                if count:
                    findings.append({
                        "kind": "bug_marker" if marker in ("FIXME", "BUG") else "todo_marker",
                        "line": None,
                        "marker": marker,
                        "detail": "text marker " + marker + " (%d occurrence(s))" % count,
                        "count": count,
                    })
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            result["findings"] = findings
            result["syntax_error"] = {"line": exc.lineno, "message": exc.msg}
            result["suspicious_score"] = round(
                sum(_PYTHON_FINDING_WEIGHTS.get(f["kind"], 1.0)
                    * f.get("count", 1) for f in findings), 3)
            return result
        result["parse_ok"] = True
        result["functions"] = sum(
            1 for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))
        result["classes"] = sum(
            1 for node in ast.walk(tree) if isinstance(node, ast.ClassDef))
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                if node.type is None:
                    findings.append({
                        "kind": "bare_except",
                        "line": getattr(node, "lineno", None),
                        "detail": "except clause with no exception type catches everything",
                    })
                elif (isinstance(node.type, ast.Name)
                      and node.type.id in ("Exception", "BaseException")):
                    findings.append({
                        "kind": "broad_except",
                        "line": getattr(node, "lineno", None),
                        "detail": "broad %s handler" % node.type.id,
                    })
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for default in list(node.args.defaults) + [
                        d for d in node.args.kw_defaults if d is not None]:
                    if _mutable_default(default):
                        findings.append({
                            "kind": "mutable_default",
                            "line": getattr(default, "lineno", None),
                            "function": node.name,
                            "detail": "mutable default argument in function " + node.name,
                        })
            elif isinstance(node, ast.Compare):
                for op, comparator in zip(node.ops, node.comparators):
                    if (isinstance(op, (ast.Eq, ast.NotEq))
                            and isinstance(comparator, ast.Constant)
                            and comparator.value is None):
                        findings.append({
                            "kind": "comparison_to_none",
                            "line": getattr(node, "lineno", None),
                            "detail": "use 'is None' / 'is not None' for None comparisons",
                        })
        counts: Dict[str, int] = {}
        for finding in findings:
            kind = finding["kind"]
            counts[kind] = counts.get(kind, 0) + finding.get("count", 1)
        result["finding_counts"] = counts
        score = sum(_PYTHON_FINDING_WEIGHTS.get(f["kind"], 1.0)
                    * f.get("count", 1) for f in findings)
        result["suspicious_score"] = round(score, 3)
        result["findings"] = findings
        return result


class CLanguageAnalyzer:
    """Optional C static analyzer backed by pycparser (when installed)."""

    name = "c"
    extensions = (".c", ".h")
    fallback = False

    def analyze(self, rel_path: str, text: str) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "language": self.name,
            "path": rel_path,
            "parse_ok": False,
            "fallback": False,
            "functions": 0,
            "classes": 0,
            "markers": {},
            "findings": [],
            "finding_counts": {},
            "suspicious_score": 0.0,
        }
        findings: List[Dict[str, Any]] = []
        upper = text.upper()
        for marker in ("TODO", "FIXME", "BUG", "XXX"):
            count = upper.count(marker)
            if count:
                findings.append({
                    "kind": "bug_marker" if marker in ("FIXME", "BUG") else "todo_marker",
                    "line": None,
                    "marker": marker,
                    "detail": "text marker " + marker + " (%d occurrence(s))" % count,
                    "count": count,
                })
        if not _HAS_PYCPARSER:
            result["parse_error"] = "pycparser is not installed"
            result["findings"] = findings
            result["suspicious_score"] = round(
                sum(_PYTHON_FINDING_WEIGHTS.get(f["kind"], 1.0)
                    * f.get("count", 1) for f in findings), 3)
            return result
        # Remove preprocessor lines so the standalone parser can read simple
        # translation units without running an external preprocessor.
        stripped_lines = []
        line_map = []
        for lineno, line in enumerate(text.splitlines(), start=1):
            if line.lstrip().startswith("#"):
                continue
            stripped_lines.append(line)
            line_map.append(lineno)
        stripped = "\n".join(stripped_lines)
        parser = _c_parser.CParser()
        try:
            ast_node = parser.parse(stripped, filename=rel_path)
        except Exception as exc:  # pycparser raises several parse error types
            result["parse_error"] = str(exc)[:500]
            result["findings"] = findings
            result["suspicious_score"] = round(
                sum(_PYTHON_FINDING_WEIGHTS.get(f["kind"], 1.0)
                    * f.get("count", 1) for f in findings), 3)
            return result
        result["parse_ok"] = True
        functions = 0
        for node in _walk_c(ast_node):
            class_name = node.__class__.__name__
            if class_name == "FuncDef":
                functions += 1
            elif class_name == "FuncCall":
                name_node = getattr(node, "name", None)
                name = getattr(name_node, "name", None) if name_node is not None else None
                if name in _C_UNSAFE_FUNCTIONS:
                    findings.append({
                        "kind": "unsafe_function_call",
                        "line": getattr(getattr(node, "coord", None), "line", None),
                        "function": name,
                        "detail": "potentially unsafe C function call: " + name,
                    })
        result["functions"] = functions
        counts: Dict[str, int] = {}
        for finding in findings:
            kind = finding["kind"]
            counts[kind] = counts.get(kind, 0) + finding.get("count", 1)
        result["finding_counts"] = counts
        score = sum(_PYTHON_FINDING_WEIGHTS.get(f["kind"], 1.0)
                    * f.get("count", 1) for f in findings)
        for f in findings:
            if f["kind"] == "unsafe_function_call":
                score += _C_UNSAFE_FUNCTIONS.get(f.get("function", ""), 0.0)
        result["suspicious_score"] = round(score, 3)
        result["findings"] = findings
        return result


def _walk_c(root: Any):
    """Iterative walk over pycparser nodes using the node children API."""
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        children = getattr(node, "children", None)
        if not callable(children):
            continue
        try:
            pairs = list(children())
        except Exception:
            continue
        for _name, child in pairs:
            if hasattr(child, "children"):
                stack.append(child)


class GenericTextAnalyzer:
    name = "generic-text"
    extensions = ()
    fallback = True

    def analyze(self, rel_path: str, text: str) -> Dict[str, Any]:
        upper = text.upper()
        markers = {}
        for marker in ("TODO", "FIXME", "BUG", "XXX"):
            count = upper.count(marker)
            if count:
                markers[marker] = count
        score = (2.0 * (markers.get("TODO", 0) + markers.get("FIXME", 0))
                 + 3.0 * markers.get("BUG", 0) + 1.0 * markers.get("XXX", 0))
        return {
            "language": self.name,
            "path": rel_path,
            "parse_ok": True,
            "fallback": True,
            "functions": 0,
            "classes": 0,
            "markers": markers,
            "findings": [],
            "finding_counts": {},
            "suspicious_score": round(score, 3),
        }


_ANALYZERS: List[LanguageAnalyzer] = [PythonLanguageAnalyzer()]
if _HAS_PYCPARSER:
    _ANALYZERS.append(CLanguageAnalyzer())
_ANALYZERS.append(GenericTextAnalyzer())


def registered_languages() -> List[str]:
    """Languages with a real parser. Generic text fallback is excluded."""
    return [analyzer.name for analyzer in _ANALYZERS if not analyzer.fallback]


def analyzer_for_path(rel_path: str) -> LanguageAnalyzer:
    lower = rel_path.lower()
    for analyzer in _ANALYZERS:
        if any(lower.endswith(ext) for ext in analyzer.extensions):
            return analyzer
    return _ANALYZERS[-1]


def analyze_source_text(rel_path: str, text: str) -> Dict[str, Any]:
    return analyzer_for_path(rel_path).analyze(rel_path, text)
