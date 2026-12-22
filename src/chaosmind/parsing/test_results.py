"""Parse pytest/unittest output into structured results."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class TestFailure:
    test_name: str
    file_path: Optional[str] = None
    line_number: Optional[int] = None
    function_name: Optional[str] = None
    exception_type: Optional[str] = None
    message: Optional[str] = None
    traceback: List[str] = field(default_factory=list)


@dataclass
class TestResult:
    framework: str = "unknown"
    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    failures: List[TestFailure] = field(default_factory=list)
    crashed: bool = False
    raw: str = ""
    parse_ok: bool = True


def parse_test_output(output: str, framework: str = "auto") -> TestResult:
    res = TestResult(raw=output)
    if not output or not output.strip():
        res.parse_ok = False
        res.crashed = True
        return res
    # detect framework
    if framework == "auto":
        if "pytest" in output.lower() or "::" in output:
            framework = "pytest"
        elif "FAIL:" in output or "Ran " in output:
            framework = "unittest"
        else:
            framework = "unknown"
    res.framework = framework

    # pytest summary line: "X passed, Y failed in Zs"
    m = re.search(r"(\d+)\s+passed", output)
    if m:
        res.passed = int(m.group(1))
    m = re.search(r"(\d+)\s+failed", output)
    if m:
        res.failed = int(m.group(1))
    m = re.search(r"(\d+)\s+error", output)
    if m:
        res.errors = int(m.group(1))
    m = re.search(r"(\d+)\s+skipped", output)
    if m:
        res.skipped = int(m.group(1))
    res.total = res.passed + res.failed + res.errors + res.skipped

    # pytest failure blocks: "FAILED test_foo.py::test_bar - AssertionError: msg"
    for m in re.finditer(r"FAILED\s+(\S+)\s*-?\s*(.*)", output):
        name = m.group(1)
        msg = m.group(2).strip()
        tf = TestFailure(test_name=name, message=msg or None)
        res.failures.append(tf)

    # pytest traceback frames: "file.py:10: in func" or "file.py:10: AssertionError"
    for f in res.failures:
        # find frames in output near test name
        pass

    # parse traceback frames globally: pattern path:line: in name
    frames = re.findall(r"([\w./\\-]+\.py):(\d+):\s*(?:in\s+(\w+))?", output)
    # Python traceback frames: File "path", line N, in func
    tb_frames = re.findall(r'File "([^"]+)", line (\d+), in (\w+)', output)
    frames = frames + tb_frames
    # also capture function names from "in funcname" frames
    func_frames = re.findall(r"([\w./\\-]+\.py):(\d+):\s*in\s+(\w+)", output)
    if frames and res.failures:
        fp, ln, fn = frames[0]
        if res.failures[0].file_path is None:
            res.failures[0].file_path = fp
            res.failures[0].line_number = int(ln)
        if fn and res.failures[0].function_name is None:
            res.failures[0].function_name = fn
    # if multiple failures, distribute func_frames
    if func_frames and len(res.failures) > 1:
        for i, (fp, ln, fn) in enumerate(func_frames):
            if i < len(res.failures):
                if res.failures[i].file_path is None:
                    res.failures[i].file_path = fp
                if res.failures[i].line_number is None:
                    res.failures[i].line_number = int(ln)
                if res.failures[i].function_name is None:
                    res.failures[i].function_name = fn

    # exception type from traceback: last "XError:" or "XException:"
    excs = re.findall(r"(\w+(?:Error|Exception)):\s*(.*)", output)
    if excs and res.failures:
        et, msg = excs[-1]
        if res.failures[-1].exception_type is None:
            res.failures[-1].exception_type = et
        if res.failures[-1].message is None:
            res.failures[-1].message = msg.strip() or None

    # unittest summary: "Ran N tests in ... OK/FAILED"
    m = re.search(r"Ran\s+(\d+)\s+tests?", output)
    if m and res.total == 0:
        res.total = int(m.group(1))
    if "OK" in output and res.failed == 0 and res.errors == 0:
        if res.total > 0 and res.passed == 0:
            res.passed = res.total

    # unittest failure: "FAIL: test_name (module.Class)"
    for m in re.finditer(r"FAIL:\s*(\S+)", output):
        name = m.group(1)
        if not any(f.test_name == name for f in res.failures):
            res.failures.append(TestFailure(test_name=name))
    for m in re.finditer(r"ERROR:\s*(\S+)", output):
        name = m.group(1)
        if not any(f.test_name == name for f in res.failures):
            res.failures.append(TestFailure(test_name=name))

    # crash detection
    if "Traceback (most recent call last)" in output and res.total == 0:
        res.crashed = True
        res.parse_ok = False

    if res.total == 0 and (res.failed > 0 or res.errors > 0):
        res.total = res.failed + res.errors

    return res