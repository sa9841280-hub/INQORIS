"""Trusted harness to execute repository-owned benchmark fixtures.

Only paths under tests/benchmarks are permitted. Runs test functions in-process
with traceback capture. This is NOT a general execution mechanism.
"""

from __future__ import annotations

import os
import sys
import traceback
import unittest
import importlib.util

ALLOWED_ROOTS = [
    os.path.abspath(os.path.join(os.path.dirname(__file__), "benchmarks")),
    os.path.abspath(os.path.join(os.path.dirname(__file__), "holdout_benchmarks")),
]


def _allowed_root(project_dir):
    root = os.path.abspath(project_dir)
    for allowed in ALLOWED_ROOTS:
        if root == allowed or root.startswith(allowed + os.sep):
            return allowed
    return None


def _is_project_source(filename, root):
    try:
        rel = os.path.relpath(filename, root)
    except ValueError:
        return False
    if rel.startswith(".."):
        return False
    base = os.path.basename(filename)
    if base.startswith("test_"):
        return False
    return base.endswith(".py")


def run_fixture(project_dir: str, timeout: int = 60) -> str:
    output, _ = run_fixture_with_coverage(project_dir, timeout=timeout)
    return output


def run_fixture_with_coverage(project_dir: str, timeout: int = 60):
    """Return (text output, coverage dict).

    Requires the explicit test-only opt-in environment variable.  This helper
    executes repository-owned target fixtures and is not an execution-free
    test utility.  Coverage maps test name -> set of component ids
    (relative/path.py::func) observed during execution. No ground truth is
    used.
    """
    if os.environ.get("CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS") != "1":
        raise RuntimeError(
            "dynamic fixture execution is disabled by default; set "
            "CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=1 for the explicit "
            "test-only dynamic category")
    root = os.path.abspath(project_dir)
    if _allowed_root(root) is None:
        raise ValueError("project not under an allowed benchmarks root")
    if not os.path.isdir(root):
        raise ValueError("not a directory")
    if os.path.realpath(root) != root:
        raise ValueError("symlink path rejected")
    sys.path.insert(0, root)
    # Remove cached modules from this root so repeated runs are isolated.
    for modname, module in list(sys.modules.items()):
        modfile = getattr(module, "__file__", None)
        if modfile and os.path.abspath(modfile).startswith(root + os.sep):
            sys.modules.pop(modname, None)
    lines = []
    passed = 0
    failed = 0
    coverage = {}
    test_files = []
    for dirpath, _, filenames in os.walk(root):
        for filename in filenames:
            if filename.startswith("test_") and filename.endswith(".py"):
                test_files.append(os.path.join(dirpath, filename))
    test_files.sort()
    try:
        for test_path in test_files:
            rel_test = os.path.relpath(test_path, root).replace("\\", "/")
            modname = rel_test.replace("/", "_").replace("\\", "_")[:-3]
            spec = importlib.util.spec_from_file_location(modname, test_path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            for name in sorted(dir(mod)):
                if not name.startswith("test_"):
                    continue
                attr = getattr(mod, name)
                if not callable(attr):
                    continue
                test_id = f"{rel_test}::{name}"
                observed = set()
                def tracer(frame, event, arg):
                    if event == "call":
                        code = frame.f_code
                        if _is_project_source(code.co_filename, root):
                            rel = os.path.relpath(code.co_filename, root).replace("\\", "/")
                            observed.add(f"{rel}::{code.co_name}")
                    return tracer
                old = sys.gettrace()
                sys.settrace(tracer)
                try:
                    attr()
                    lines.append(f"{rel_test}::{name} PASSED")
                    passed += 1
                except Exception:
                    tb = traceback.format_exc()
                    lines.append(f"FAILED {rel_test}::{name} - {tb.splitlines()[-1]}")
                    lines.append(tb)
                    failed += 1
                finally:
                    sys.settrace(old)
                coverage[test_id] = observed

            for cls_name in sorted(dir(mod)):
                cls = getattr(mod, cls_name)
                if not (isinstance(cls, type) and issubclass(cls, unittest.TestCase)):
                    continue
                for method_name in sorted(dir(cls)):
                    if not method_name.startswith("test_"):
                        continue
                    method = getattr(cls, method_name)
                    if not callable(method):
                        continue
                    test_id = f"{rel_test}::{cls_name}.{method_name}"
                    observed = set()
                    def tracer(frame, event, arg):
                        if event == "call":
                            code = frame.f_code
                            if _is_project_source(code.co_filename, root):
                                rel = os.path.relpath(code.co_filename, root).replace("\\", "/")
                                observed.add(f"{rel}::{code.co_name}")
                        return tracer
                    old = sys.gettrace()
                    sys.settrace(tracer)
                    try:
                        instance = cls()
                        if hasattr(instance, "setUp"):
                            instance.setUp()
                        method(instance)
                        if hasattr(instance, "tearDown"):
                            instance.tearDown()
                        lines.append(f"{rel_test}::{cls_name}.{method_name} PASSED")
                        passed += 1
                    except Exception:
                        tb = traceback.format_exc()
                        lines.append(f"FAILED {rel_test}::{cls_name}.{method_name} - {tb.splitlines()[-1]}")
                        lines.append(tb)
                        failed += 1
                    finally:
                        sys.settrace(old)
                    coverage[test_id] = observed
    finally:
        for modname, module in list(sys.modules.items()):
            modfile = getattr(module, "__file__", None)
            if modfile and os.path.abspath(modfile).startswith(root + os.sep):
                sys.modules.pop(modname, None)
        if root in sys.path:
            sys.path.remove(root)
    lines.append(f"{passed} passed, {failed} failed")
    lines.append(f"Ran {passed+failed} tests")
    if failed == 0:
        lines.append("OK")
    else:
        lines.append("FAILED")
    return "\n".join(lines), coverage
