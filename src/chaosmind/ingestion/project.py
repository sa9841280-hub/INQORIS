"""Generic Python project ingestion.

Does not execute project configuration. Does not install dependencies.
"""

from __future__ import annotations

import os
import re
import configparser
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from chaosmind.analysis.safety import (MAX_FILE_BYTES, MAX_PROJECT_FILES,
                                       load_source)
from chaosmind.paths import PathContractError, canonical_repo_path

IGNORED_DIRS = {".git", ".hg", ".svn", "__pycache__", ".pytest_cache",
                ".mypy_cache", ".tox", "venv", ".venv", "env", "node_modules",
                "build", "dist", ".idea", ".vscode"}


@dataclass
class ProjectSpec:
    root: str
    name: Optional[str] = None
    version: Optional[str] = None
    language: str = "python"
    source_files: List[str] = field(default_factory=list)
    test_files: List[str] = field(default_factory=list)
    config_files: List[str] = field(default_factory=list)
    ignored_files: List[str] = field(default_factory=list)
    test_framework: Optional[str] = None
    dependencies: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    supported: bool = True

    def to_dict(self):
        return {
            "root": self.root,
            "name": self.name,
            "version": self.version,
            "language": self.language,
            "source_files": self.source_files,
            "test_files": self.test_files,
            "config_files": self.config_files,
            "ignored_files": self.ignored_files,
            "test_framework": self.test_framework,
            "dependencies": self.dependencies,
            "errors": self.errors,
            "warnings": self.warnings,
            "supported": self.supported,
        }


def _is_test_file(root: str, rel: str) -> bool:
    base = os.path.basename(rel)
    if base.startswith("test_") and base.endswith(".py"):
        return True
    if base.endswith("_test.py"):
        return True
    if base in ("tests.py", "test.py"):
        return True
    if "/tests/" in rel.replace("\\", "/") or rel.replace("\\", "/").startswith("tests/"):
        if base.endswith(".py"):
            return True
    # Content-based fallback, bounded: only if file defines tests and no
    # non-test functions.  Oversized/unreadable files are not loaded.
    read = load_source(root, rel, max_bytes=200_000, max_lines=5_000)
    if read.text is None:
        return False
    defs = re.findall(r"^def (\w+)", read.text, re.M)
    tests = [d for d in defs if d.startswith("test_")]
    others = [d for d in defs if not d.startswith("test_")]
    return bool(tests and not others)


def _parse_pyproject_minimal(text: str) -> dict:
    """Minimal stdlib fallback for Python 3.10 when tomllib/tomli are absent."""
    data: dict = {}
    section = ""
    in_deps = False
    deps: List[str] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if in_deps:
            for item in re.findall(r"""['"]([^'"]+)['"]""", line):
                deps.append(item)
            if "]" in line:
                in_deps = False
                data.setdefault("project", {})["dependencies"] = deps
            continue
        sec_match = re.match(r"^\[([^\]]+)\]$", line)
        if sec_match:
            section = sec_match.group(1).strip()
            if section == "tool.pytest" or section.startswith("tool.pytest."):
                data.setdefault("tool", {})["pytest"] = {}
            continue
        if section == "project" and "=" in line:
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if key in ("name", "version"):
                m = re.match(r"""^['"]([^'"]*)['"]$""", val)
                if m:
                    data.setdefault("project", {})[key] = m.group(1)
            elif key == "dependencies" and val.startswith("["):
                for item in re.findall(r"""['"]([^'"]+)['"]""", val):
                    deps.append(item)
                if "]" in val:
                    data.setdefault("project", {})["dependencies"] = deps
                else:
                    in_deps = True
    return data


def _read_text(root: str, rel: str) -> str:
    read = load_source(root, rel)
    return read.text if read.text is not None else ""


def ingest_project(path) -> ProjectSpec:
    spec = ProjectSpec(root=str(path))
    # resolve
    try:
        root = Path(path).resolve(strict=True)
    except Exception as e:
        spec.errors.append(f"invalid project path: {e}")
        spec.supported = False
        return spec
    if not root.is_dir():
        spec.errors.append("project path is not a directory")
        spec.supported = False
        return spec
    spec.root = str(root)

    # symlink notice
    if os.path.islink(path):
        spec.warnings.append("project path is a symlink; resolved to %s" % root)

    # walk (bounded, no symlink escapes)
    all_py = []
    source_exts = (".py", ".c", ".h")
    visited = 0
    skipped_links = 0
    total_entries = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        for fn in sorted(filenames):
            if total_entries >= MAX_PROJECT_FILES:
                spec.warnings.append(
                    "project file limit reached (%d); ingestion is partial"
                    % MAX_PROJECT_FILES)
                break
            total_entries += 1
            full = os.path.join(dirpath, fn)
            try:
                rel = canonical_repo_path(full, root, check_symlinks=True)
            except PathContractError:
                skipped_links += 1
                continue
            if fn.endswith(source_exts):
                visited += 1
                if fn.endswith(".py") and _is_test_file(str(root), rel):
                    spec.test_files.append(rel)
                else:
                    all_py.append(rel)
            # config files
            if fn in ("pyproject.toml", "setup.cfg", "setup.py", "requirements.txt",
                       "pytest.ini", "tox.ini", "conftest.py"):
                spec.config_files.append(rel)
                if fn == "conftest.py":
                    spec.test_files.append(rel) if rel not in spec.test_files else None
        if total_entries >= MAX_PROJECT_FILES:
            break
    if skipped_links:
        spec.warnings.append(
            "%d file(s) skipped because they escape the project root"
            % skipped_links)
    spec.source_files = sorted(all_py)
    spec.test_files = sorted(set(spec.test_files))
    spec.config_files = sorted(set(spec.config_files))

    # ignored files count (non-py, non-config), bounded and contained
    ignored = 0
    seen_ignored = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        for fn in filenames:
            if seen_ignored >= MAX_PROJECT_FILES:
                break
            seen_ignored += 1
            full = os.path.join(dirpath, fn)
            try:
                canonical_repo_path(full, root, check_symlinks=True)
            except PathContractError:
                continue
            if not (fn.endswith(source_exts) or fn in ("pyproject.toml", "setup.cfg", "setup.py",
                                                 "requirements.txt", "pytest.ini", "tox.ini",
                                                 "conftest.py")):
                ignored += 1
        if seen_ignored >= MAX_PROJECT_FILES:
            break
    spec.ignored_files = [f"{ignored} non-Python/non-config files ignored"]

    # metadata from pyproject.toml
    pyproject = root / "pyproject.toml"
    if pyproject.exists():
        try:
            read = load_source(str(root), "pyproject.toml",
                               max_bytes=MAX_FILE_BYTES)
            if read.text is None:
                raise ValueError(read.status + ": " + read.message)
            try:
                import tomllib as _toml
                data = _toml.loads(read.text)
            except ImportError:  # Python 3.10 has no stdlib tomllib
                try:
                    import tomli as _toml  # type: ignore[no-redef]
                    data = _toml.loads(read.text)
                except ImportError:
                    data = _parse_pyproject_minimal(read.text)
            proj = data.get("project", {})
            spec.name = proj.get("name", spec.name)
            spec.version = proj.get("version", spec.version)
            deps = proj.get("dependencies", [])
            spec.dependencies = list(deps)
            # pytest config
            if "tool" in data and "pytest" in data["tool"]:
                spec.test_framework = spec.test_framework or "pytest"
        except Exception as e:
            spec.warnings.append(f"could not parse pyproject.toml: {e}")

    setup_cfg = root / "setup.cfg"
    if setup_cfg.exists():
        try:
            cp = configparser.ConfigParser()
            read_cfg = load_source(str(root), "setup.cfg",
                                   max_bytes=MAX_FILE_BYTES)
            if read_cfg.text is None:
                raise ValueError(read_cfg.status + ": " + read_cfg.message)
            cp.read_string(read_cfg.text)
            if cp.has_section("metadata"):
                spec.name = cp.get("metadata", "name", fallback=spec.name)
                spec.version = cp.get("metadata", "version", fallback=spec.version)
            if cp.has_section("options"):
                reqs = cp.get("options", "install_requires", fallback="")
                for line in reqs.splitlines():
                    line = line.strip()
                    if line:
                        spec.dependencies.append(line)
            if cp.has_section("tool:pytest"):
                spec.test_framework = spec.test_framework or "pytest"
        except Exception as e:
            spec.warnings.append(f"could not parse setup.cfg: {e}")

    # requirements.txt
    req = root / "requirements.txt"
    if req.exists():
        for line in _read_text(str(root), "requirements.txt").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                spec.dependencies.append(line)

    # detect test framework from content (bounded, symlink-contained)
    if spec.test_framework is None:
        for tf in spec.test_files:
            content = _read_text(str(root), tf)
            if not content:
                continue
            if "import pytest" in content or "pytest" in content:
                spec.test_framework = "pytest"
                break
            if "import unittest" in content or "unittest" in content:
                spec.test_framework = "unittest"
                break

    # supported?
    if not spec.source_files and not spec.test_files:
        spec.errors.append("no supported source or test files found")
        spec.supported = False
    if not spec.test_files:
        spec.warnings.append("no test files discovered")

    return spec