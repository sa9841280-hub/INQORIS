"""Bounded, path-contained source reading and AST parsing.

Static analysis must not load an unbounded target file or follow a symlink out
of the authorised project root.  Every reader returns an explicit status; a
failed or partial read is never reported as a clean analysis.
"""

from __future__ import annotations

import ast
import errno
import os
import stat
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from chaosmind.paths import PathContractError, resolve_in_root

MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 16_000_000
MAX_FILE_LINES = 50_000
MAX_AST_NODES = 200_000
MAX_AST_DEPTH = 200
MAX_PROJECT_FILES = 5_000
MAX_JSON_DEPTH = 32

LIMITS: Dict[str, int] = {
    "max_json_depth": MAX_JSON_DEPTH,
    "max_file_bytes": MAX_FILE_BYTES,
    "max_total_bytes": MAX_TOTAL_BYTES,
    "max_file_lines": MAX_FILE_LINES,
    "max_ast_nodes": MAX_AST_NODES,
    "max_ast_depth": MAX_AST_DEPTH,
    "max_project_files": MAX_PROJECT_FILES,
}


@dataclass(frozen=True)
class SourceRead:
    status: str
    text: Optional[str] = None
    size_bytes: int = 0
    line_count: int = 0
    message: str = ""


@dataclass(frozen=True)
class ParsedSource:
    status: str
    text: Optional[str] = None
    tree: Optional[ast.AST] = None
    size_bytes: int = 0
    line_count: int = 0
    message: str = ""


def _reject_path(relative: Any, exc: Exception) -> SourceRead:
    return SourceRead(status="path_rejected", message=str(exc))


def json_depth(value: Any) -> int:
    """Return the maximum nesting depth of a decoded JSON value."""
    maximum = 0
    stack = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > maximum:
            maximum = depth
        if isinstance(item, dict):
            for child in item.values():
                stack.append((child, depth + 1))
        elif isinstance(item, list):
            for child in item:
                stack.append((child, depth + 1))
    return maximum


def load_source(root: str, relative: str, *,
                max_bytes: int = MAX_FILE_BYTES,
                max_lines: int = MAX_FILE_LINES) -> SourceRead:
    """Read one UTF-8 source file inside ``root`` with explicit limits."""
    try:
        full = resolve_in_root(relative, root, must_exist=False,
                               check_symlinks=True)
    except PathContractError as exc:
        return _reject_path(relative, exc)
    except (OSError, ValueError, TypeError) as exc:
        return SourceRead(status="path_rejected",
                          message=f"{type(exc).__name__}: {exc}")

    # Re-check containment after the initial resolution. This does not make
    # file access race-free, but it avoids relying only on the earlier path
    # string and uses O_NOFOLLOW where the platform provides it.
    try:
        real_root = os.path.realpath(os.path.abspath(root))
        real_full = os.path.realpath(full)
        try:
            inside = os.path.commonpath([real_root, real_full]) == real_root
        except ValueError:
            inside = False
        if not inside:
            return SourceRead(status="path_rejected",
                              message="resolved path escapes the repository root")
    except (OSError, ValueError, TypeError) as exc:
        return SourceRead(status="path_rejected",
                          message=f"{type(exc).__name__}: {exc}")

    # On platforms without O_NONBLOCK, inspect the resolved target component
    # before opening so FIFOs and other special files do not block the reader.
    if not hasattr(os, "O_NONBLOCK"):
        try:
            pre_stat = os.lstat(real_full)
        except OSError as exc:
            if exc.errno == errno.ENOENT:
                return SourceRead(status="missing", message="file does not exist")
            return SourceRead(status="path_rejected",
                              message=f"{type(exc).__name__}: {exc}")
        if not stat.S_ISLNK(pre_stat.st_mode) and not stat.S_ISREG(pre_stat.st_mode):
            return SourceRead(status="not_a_file",
                              message="path is not a regular file")

    open_flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        open_flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        open_flags |= os.O_NONBLOCK
    try:
        fd = os.open(real_full, open_flags)
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            return SourceRead(status="missing", message="file does not exist")
        if exc.errno in (errno.ELOOP, errno.EMLINK, errno.ENOTDIR):
            return SourceRead(status="path_rejected",
                              message=f"{type(exc).__name__}: {exc}")
        return SourceRead(status="unreadable",
                          message=f"{type(exc).__name__}: {exc}")

    try:
        try:
            file_stat = os.fstat(fd)
        except OSError as exc:
            return SourceRead(status="unreadable",
                              message=f"{type(exc).__name__}: {exc}")
        if not stat.S_ISREG(file_stat.st_mode):
            return SourceRead(status="not_a_file",
                              message="path is not a regular file")
        chunks = []
        total = 0
        while True:
            try:
                chunk = os.read(fd, 65536)
            except OSError as exc:
                return SourceRead(status="unreadable",
                                  message=f"{type(exc).__name__}: {exc}")
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                return SourceRead(status="file_too_large",
                                  size_bytes=total,
                                  message=f"file exceeds {max_bytes} bytes")
            chunks.append(chunk)
        data = b"".join(chunks)
    finally:
        os.close(fd)

    size = len(data)
    if size > max_bytes:
        return SourceRead(status="file_too_large",
                          size_bytes=size,
                          message=f"file exceeds {max_bytes} bytes")
    if b"\x00" in data:
        return SourceRead(status="null_byte",
                          size_bytes=size,
                          message="file contains a null byte")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return SourceRead(status="invalid_utf8",
                          size_bytes=size,
                          message=f"invalid UTF-8 at byte {exc.start}")

    line_count = len(text.splitlines())
    if line_count > max_lines:
        return SourceRead(status="too_many_lines",
                          size_bytes=size, line_count=line_count,
                          message=f"file exceeds {max_lines} lines")
    if not text.strip():
        return SourceRead(status="empty", text=text,
                          size_bytes=size, line_count=line_count)
    return SourceRead(status="ok", text=text,
                      size_bytes=size, line_count=line_count)


def ast_size(tree: ast.AST,
             max_nodes: int = MAX_AST_NODES,
             max_depth: int = MAX_AST_DEPTH) -> Tuple[str, int, int]:
    """Return ``(status, node_count, max_depth)`` without recursion."""
    count = 0
    depth_max = 0
    stack = [(tree, 1)]
    while stack:
        node, depth = stack.pop()
        count += 1
        if depth > depth_max:
            depth_max = depth
        if count > max_nodes:
            return "too_many_ast_nodes", count, depth_max
        if depth > max_depth:
            return "ast_too_deep", count, depth_max
        for child in ast.iter_child_nodes(node):
            stack.append((child, depth + 1))
    return "ok", count, depth_max


def parse_source(root: str, relative: str, *,
                 max_bytes: int = MAX_FILE_BYTES,
                 max_lines: int = MAX_FILE_LINES,
                 max_nodes: int = MAX_AST_NODES,
                 max_depth: int = MAX_AST_DEPTH) -> ParsedSource:
    """Read and parse a source file.  All failures return explicit statuses."""
    read = load_source(root, relative, max_bytes=max_bytes,
                       max_lines=max_lines)
    if read.status not in ("ok", "empty"):
        return ParsedSource(status=read.status, size_bytes=read.size_bytes,
                            line_count=read.line_count,
                            message=read.message)
    text = read.text or ""
    try:
        tree = ast.parse(text, filename=str(relative))
    except SyntaxError as exc:
        return ParsedSource(
            status="syntax_error", text=None, tree=None,
            size_bytes=read.size_bytes, line_count=read.line_count,
            message=(f"line {exc.lineno}: {exc.msg}"
                     if exc.lineno is not None else str(exc.msg)))
    except ValueError as exc:
        return ParsedSource(status="parse_error", size_bytes=read.size_bytes,
                            line_count=read.line_count,
                            message=f"ValueError: {exc}")
    except RecursionError:
        return ParsedSource(status="parser_recursion",
                            size_bytes=read.size_bytes,
                            line_count=read.line_count,
                            message="parser recursion limit reached")
    except MemoryError:
        return ParsedSource(status="resource_limit",
                            size_bytes=read.size_bytes,
                            line_count=read.line_count,
                            message="parser memory limit reached")
    except (OverflowError, TypeError) as exc:
        return ParsedSource(status="parse_error", size_bytes=read.size_bytes,
                            line_count=read.line_count,
                            message=f"{type(exc).__name__}: {exc}")

    status, _count, _depth = ast_size(tree, max_nodes=max_nodes,
                                      max_depth=max_depth)
    if status != "ok":
        return ParsedSource(status=status, size_bytes=read.size_bytes,
                            line_count=read.line_count,
                            message="AST limit exceeded")
    return ParsedSource(status=read.status, text=text, tree=tree,
                        size_bytes=read.size_bytes,
                        line_count=read.line_count)
