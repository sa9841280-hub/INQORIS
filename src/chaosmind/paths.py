"""Canonical repository-relative path contract.

Rules (deterministic for a given input and platform):

* ``\\`` and ``/`` are both treated as separators.  On POSIX this means a
  literal backslash cannot be part of a repository path.
* Duplicate separators and ``.`` components are removed.
* ``..`` is resolved lexically.  A path that climbs above the repository
  root is rejected with :class:`PathContractError`.
* Absolute paths are accepted only when they are inside the root.
* A drive-qualified path (``C:/...``) is accepted only when the root has the
  same drive.  Drive-relative paths (``C:foo``) and UNC paths are rejected.
* Case is preserved.  Containment checks follow platform rules (Windows is
  case-insensitive, POSIX is case-sensitive).  Comparisons between canonical
  paths are exact unless ``case_sensitive=False`` is requested.
* Symlinks are optional checked.  The canonical relative path stays lexical;
  the absolute path and the symlink flag are kept in :class:`PathIdentity`
  for reporting and provenance.

The canonical form is always repository-relative and uses ``/`` separators.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Optional, Tuple

_DRIVE_RE = re.compile(r"^([A-Za-z]):(.*)$")


class PathContractError(ValueError):
    """A path violates the repository path contract."""


@dataclass(frozen=True)
class PathIdentity:
    """Canonical identity plus the original path, kept for reporting."""

    original: str
    relative: str
    absolute: str
    is_symlink: bool = False


def to_posix(path: str) -> str:
    """Return a path with ``/`` separators.  Does not resolve anything."""
    return str(path).replace("\\", "/")


def _split_drive(path: str) -> Tuple[Optional[str], str]:
    match = _DRIVE_RE.match(path)
    if not match:
        return None, path
    return match.group(1).upper(), match.group(2)


def _root_parts(root: str) -> Tuple[Optional[str], list]:
    root_abs = to_posix(os.path.abspath(root))
    drive, rest = _split_drive(root_abs)
    parts = [p for p in rest.split("/") if p and p != "."]
    return drive, parts


def _same_component(a: str, b: str) -> bool:
    if os.name == "nt":
        return a.casefold() == b.casefold()
    return a == b


def _relative_from_absolute(rest: str, root_parts: list) -> str:
    parts = [p for p in rest.split("/") if p and p != "."]
    if len(parts) < len(root_parts):
        raise PathContractError("absolute path is outside the repository root")
    for candidate, root_part in zip(parts, root_parts):
        if not _same_component(candidate, root_part):
            raise PathContractError("absolute path is outside the repository root")
    return "/".join(parts[len(root_parts):])


def _normalize_relative(relative: str) -> str:
    out = []
    for part in relative.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not out:
                raise PathContractError("path escapes the repository root")
            out.pop()
            continue
        out.append(part)
    return "/".join(out)


def canonical_repo_path(path: str, root: str, *,
                        check_symlinks: bool = False) -> str:
    """Return the repository-relative canonical form of ``path``.

    ``path`` may be relative to ``root`` or absolute.  Raises
    :class:`PathContractError` if the path escapes the root or uses an
    unsupported form.
    """
    if not isinstance(path, str) or not path.strip():
        raise PathContractError("path must be a non-empty string")
    if "\x00" in path:
        raise PathContractError("path contains a null byte")

    normalized = to_posix(path)
    if normalized.startswith("//"):
        raise PathContractError("UNC paths are not supported")

    drive, rest = _split_drive(normalized)
    root_drive, root_parts = _root_parts(root)
    absolute = rest.startswith("/")

    if drive is not None:
        if not absolute:
            raise PathContractError("drive-relative paths are not supported")
        if root_drive is None:
            raise PathContractError("drive-qualified path does not match a POSIX root")
        if drive != root_drive:
            raise PathContractError("path is on a different drive than the root")
        relative = _normalize_relative(_relative_from_absolute(rest, root_parts))
    elif absolute:
        relative = _normalize_relative(_relative_from_absolute(rest, root_parts))
    else:
        relative = _normalize_relative(rest)

    absolute_path = os.path.join(os.path.abspath(root), *relative.split("/")) \
        if relative else os.path.abspath(root)

    if check_symlinks:
        real_root = os.path.realpath(os.path.abspath(root))
        real_path = os.path.realpath(absolute_path)
        try:
            inside = os.path.commonpath([real_root, real_path]) == real_root
        except ValueError:
            inside = False
        if not inside:
            raise PathContractError("resolved symlink escapes the repository root")

    return relative


def path_identity(path: str, root: str, *,
                  check_symlinks: bool = False) -> PathIdentity:
    """Return canonical identity and keep the original path."""
    relative = canonical_repo_path(path, root, check_symlinks=check_symlinks)
    absolute = resolve_in_root(relative, root, check_symlinks=check_symlinks)
    return PathIdentity(original=path, relative=relative, absolute=absolute,
                        is_symlink=os.path.islink(absolute))


def resolve_in_root(relative: str, root: str, *,
                    must_exist: bool = False,
                    check_symlinks: bool = True) -> str:
    """Return the host path for a canonical relative path, checked for escape."""
    canonical = canonical_repo_path(relative, root)
    absolute = os.path.join(os.path.abspath(root), *canonical.split("/")) \
        if canonical else os.path.abspath(root)
    if check_symlinks:
        real_root = os.path.realpath(os.path.abspath(root))
        real_path = os.path.realpath(absolute)
        try:
            inside = os.path.commonpath([real_root, real_path]) == real_root
        except ValueError:
            inside = False
        if not inside:
            raise PathContractError("resolved path escapes the repository root")
    if must_exist and not os.path.exists(absolute):
        raise PathContractError("path does not exist: %s" % canonical)
    return absolute


def is_within_root(path: str, root: str) -> bool:
    """Return True if ``path`` is inside ``root`` after symlink resolution."""
    try:
        canonical_repo_path(path, root)
        return True
    except PathContractError:
        return False


def paths_equal(a: str, b: str, *, case_sensitive: bool = True) -> bool:
    """Compare two canonical repository paths."""
    if case_sensitive:
        return a == b
    return a.casefold() == b.casefold()


def component_id(relative_path: str, function: str) -> str:
    """Build a ``path::function`` identity from a canonical path."""
    canonical = canonical_repo_path(relative_path, "/")
    if not canonical:
        raise PathContractError("component path must not be empty")
    if not function or "::" in function:
        raise PathContractError("function name must be non-empty and contain no '::'")
    return f"{canonical}::{function}"


def split_component_id(cid: str) -> Tuple[str, str]:
    """Split ``path::function`` and normalize the path part."""
    if "::" not in cid:
        raise PathContractError("component id must contain '::'")
    path, function = cid.rsplit("::", 1)
    return canonical_repo_path(path, "/"), function


def normalize_component_id(cid: str) -> str:
    """Return a canonical component id.  Does not add a repository root."""
    path, function = split_component_id(cid)
    return f"{path}::{function}"


def component_matches(component: str, defect_file: str,
                      defect_function: Optional[str] = None) -> bool:
    """Evaluator-side match of an engine component id against ground truth.

    Both sides are normalized to repository-relative form.  Paths are
    compared exactly; the caller must not pass ground truth to the engine.
    """
    try:
        path, function = split_component_id(component)
        truth_path = canonical_repo_path(defect_file, "/")
    except PathContractError:
        return False
    if path != truth_path:
        return False
    if defect_function is not None and function != defect_function:
        return False
    return True


def to_native(relative: str) -> str:
    """Convert a canonical relative path to the host separator."""
    return relative.replace("/", os.sep)
