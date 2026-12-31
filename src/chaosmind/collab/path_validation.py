"""Shared server-side validation for user-selected folders and files.

Reuses the existing analysis-root restriction rules from
``operations_code_review.py`` and never widens the allowed roots, never reads
directory listings, and never executes code.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

def _review_helpers():
    """Import path restriction helpers lazily to avoid circular imports."""
    from . import operations  # noqa: F401
    from .operations_code_review import (
        MAX_FILES,
        _allowed_roots,
        _root_contains_protected_path,
        _within_allowed_base,
    )

    return MAX_FILES, _allowed_roots, _root_contains_protected_path, _within_allowed_base


DEFAULT_MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MiB per selected file
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400


def max_file_bytes() -> int:
    raw = os.environ.get("CHAOSMIND_MAX_FILE_BYTES", "").strip()
    if raw:
        try:
            value = int(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return DEFAULT_MAX_FILE_BYTES


def _is_symlink_or_reparse(path: str) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if os.path.islink(path):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)


def _has_reparse_component(abs_path: str) -> bool:
    """Detect symlink or Windows reparse-point components inside ``abs_path``."""
    cur = os.path.abspath(abs_path)
    seen = set()
    while cur and cur not in seen:
        seen.add(cur)
        if _is_symlink_or_reparse(cur):
            return True
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return False


def _allowed_roots_summary() -> List[str]:
    _, _allowed_roots, _, _ = _review_helpers()
    return list(_allowed_roots())


def validate_selected_path(
    kind: str,
    raw_path: Any,
    *,
    allow_reparse_target: bool = False,
) -> Dict[str, Any]:
    """Validate a single user-selected folder or file path.

    Returns a structured dict suitable for JSON responses:
    - On success: ``{"ok": True, "kind": ..., "path": real_path, "name": ..., ...}``
    - On refusal: ``{"ok": False, "error": code, "message": human_reason}``
    """
    if kind not in ("folder", "file"):
        return {"ok": False, "error": "invalid_kind", "message": "Selection type must be folder or file."}

    if not isinstance(raw_path, str) or not raw_path.strip():
        return {"ok": False, "error": "empty_path", "message": "No path was selected."}

    text = raw_path.strip()
    if "\x00" in text:
        return {"ok": False, "error": "invalid_path", "message": "The selected path contains invalid characters."}

    if not os.path.isabs(text):
        return {"ok": False, "error": "not_absolute", "message": "Choose a full absolute path inside the allowed workspace folders."}

    abs_path = os.path.abspath(text)
    _, _, _root_contains_protected_path, _within_allowed_base = _review_helpers()
    if not allow_reparse_target and _has_reparse_component(abs_path):
        real_check = os.path.realpath(abs_path)
        if not _within_allowed_base(real_check):
            return {
                "ok": False,
                "error": "reparse_outside_root",
                "message": "The selected link points outside the allowed workspace folders.",
            }

    real_path = os.path.realpath(abs_path)

    if not os.path.exists(real_path):
        label = "folder" if kind == "folder" else "file"
        return {"ok": False, "error": "not_found", "message": f"The selected {label} does not exist."}

    if kind == "folder" and not os.path.isdir(real_path):
        return {"ok": False, "error": "not_a_directory", "message": "The selected path is not a folder."}
    if kind == "file" and not os.path.isfile(real_path):
        return {"ok": False, "error": "not_a_file", "message": "The selected path is not a file."}

    if not _within_allowed_base(real_path):
        return {
            "ok": False,
            "error": "outside_allowed_root",
            "message": (
                "This location is outside the allowed workspace folders. "
                "INQORIS cannot automatically widen allowed roots; pick a location inside your configured workspace."
            ),
        }

    if _root_contains_protected_path(real_path):
        return {
            "ok": False,
            "error": "protected_path",
            "message": "This location contains the INQORIS database or key folder and cannot be selected.",
        }

    result: Dict[str, Any] = {
        "ok": True,
        "kind": kind,
        "path": real_path,
        "name": os.path.basename(real_path) or real_path,
    }

    if kind == "file":
        try:
            size_bytes = os.path.getsize(real_path)
        except OSError:
            return {"ok": False, "error": "unreadable", "message": "The selected file could not be read."}
        limit = max_file_bytes()
        if size_bytes > limit:
            mb_limit = max(1, limit // (1024 * 1024))
            return {
                "ok": False,
                "error": "file_too_large",
                "message": f"The selected file exceeds the {mb_limit} MB size limit.",
                "size_bytes": size_bytes,
                "max_bytes": limit,
            }
        result["size_bytes"] = size_bytes

    return result


def validate_relative_files(
    root_path: Optional[str],
    files: Any,
) -> Dict[str, Any]:
    """Validate browser-selected relative file paths safely."""
    MAX_FILES, _, _, _ = _review_helpers()
    if not isinstance(files, list):
        return {"ok": False, "error": "invalid_files", "message": "Selected files must be a list."}
    if len(files) > MAX_FILES:
        return {
            "ok": False,
            "error": "too_many_files",
            "message": f"Select at most {MAX_FILES} files at once.",
        }

    root_real: Optional[str] = None
    if root_path is not None and str(root_path).strip():
        root_check = validate_selected_path("folder", root_path)
        if not root_check["ok"]:
            return root_check
        root_real = root_check["path"]

    accepted: List[str] = []
    rejected: List[Dict[str, str]] = []
    for item in files:
        if not isinstance(item, str) or not item.strip():
            rejected.append({"path": str(item), "reason": "File name is empty."})
            continue
        norm = item.strip().replace("\\", "/")
        if "\x00" in norm:
            rejected.append({"path": item, "reason": "File name contains invalid characters."})
            continue
        if os.path.isabs(item) or norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":"):
            rejected.append({"path": item, "reason": "Use a relative file path inside the project folder."})
            continue
        parts = [p for p in norm.split("/") if p]
        if any(p == ".." for p in parts):
            rejected.append({"path": item, "reason": "Parent directory traversal ('..') is not allowed."})
            continue
        clean = "/".join(parts)
        if root_real is not None:
            joined = os.path.realpath(os.path.join(root_real, *parts))
            try:
                if os.path.commonpath([os.path.normcase(root_real), os.path.normcase(joined)]) != os.path.normcase(root_real):
                    rejected.append({"path": clean, "reason": "Resolves outside the selected project folder."})
                    continue
            except ValueError:
                rejected.append({"path": clean, "reason": "Resolves outside the selected project folder."})
                continue
        accepted.append(clean)

    return {
        "ok": len(rejected) == 0,
        "kind": "files",
        "files": accepted,
        "rejected": rejected,
        "message": (
            f"{len(accepted)} file(s) validated."
            if not rejected
            else f"{len(rejected)} file(s) rejected: {rejected[0]['reason']}"
        ),
    }


def allowed_roots_info() -> Dict[str, Any]:
    """Return safe summary of configured analysis roots for user guidance."""
    MAX_FILES, _, _, _ = _review_helpers()
    roots = _allowed_roots_summary()
    return {
        "count": len(roots),
        "roots": roots,
        "max_files": MAX_FILES,
        "max_file_bytes": max_file_bytes(),
    }
