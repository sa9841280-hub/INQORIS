"""PyWebView JS-API bridge for explicit native file and folder dialogs.

Security contract:
- Only invoked when the user explicitly clicks Browse / Select files.
- Uses ``window.create_file_dialog`` directly (never guesses paths, never reads
  directory listings, never widens ``CHAOSMIND_ANALYSIS_ROOT``).
- Every returned path is validated by ``chaosmind.collab.path_validation``
  before being returned to the front end.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional, Sequence

from chaosmind.collab.path_validation import validate_selected_path


def _max_files() -> int:
    from chaosmind.collab import operations  # noqa: F401
    from chaosmind.collab.operations_code_review import MAX_FILES

    return MAX_FILES


class DesktopDialogBridge:
    """Exposed as ``window.pywebview.api`` inside the INQORIS desktop window."""

    def __init__(
        self,
        window_getter: Callable[[], Any],
        webview_module: Any = None,
    ) -> None:
        self._window_getter = window_getter
        self._webview = webview_module

    def _wv(self) -> Any:
        if self._webview is not None:
            return self._webview
        import webview

        return webview

    def _normalize_initial_dir(self, initial_dir: Optional[str]) -> str:
        if isinstance(initial_dir, str) and initial_dir.strip():
            check = validate_selected_path("folder", initial_dir.strip())
            if check.get("ok"):
                return str(check["path"])
        return ""

    def _dialog_const(self, wv: Any, enum_name: str, legacy_name: str) -> Any:
        fd = getattr(wv, "FileDialog", None)
        if fd is not None and hasattr(fd, enum_name):
            return getattr(fd, enum_name)
        return getattr(wv, legacy_name)

    def _call_dialog(self, dialog_type: Any, allow_multiple: bool = False,
                     directory: str = "", file_types: Sequence[str] = ()) -> Optional[List[str]]:
        window = self._window_getter()
        if window is None:
            raise RuntimeError("No active desktop window is available.")
        kwargs: Dict[str, Any] = {"allow_multiple": bool(allow_multiple)}
        if directory:
            kwargs["directory"] = directory
        if file_types:
            kwargs["file_types"] = tuple(file_types)
        chosen = window.create_file_dialog(dialog_type, **kwargs)
        if not chosen:
            return None
        if isinstance(chosen, str):
            return [chosen]
        return [str(item) for item in chosen if item]

    def select_folder(self, initial_dir: Optional[str] = None) -> Dict[str, Any]:
        """Open a native folder picker and validate the chosen directory."""
        try:
            wv = self._wv()
            selected = self._call_dialog(
                self._dialog_const(wv, "FOLDER", "FOLDER_DIALOG"),
                allow_multiple=False,
                directory=self._normalize_initial_dir(initial_dir),
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "cancelled": False, "error": "dialog_error", "message": f"Could not open folder dialog: {exc}"}
        if not selected:
            return {"ok": False, "cancelled": True, "error": "cancelled", "message": "Selection cancelled."}
        result = validate_selected_path("folder", selected[0])
        result["cancelled"] = False
        return result

    def select_file(self, initial_dir: Optional[str] = None,
                    file_types: Optional[Sequence[str]] = None) -> Dict[str, Any]:
        """Open a native single-file picker and validate the chosen file."""
        try:
            wv = self._wv()
            selected = self._call_dialog(
                self._dialog_const(wv, "OPEN", "OPEN_DIALOG"),
                allow_multiple=False,
                directory=self._normalize_initial_dir(initial_dir),
                file_types=tuple(file_types or ()),
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "cancelled": False, "error": "dialog_error", "message": f"Could not open file dialog: {exc}"}
        if not selected:
            return {"ok": False, "cancelled": True, "error": "cancelled", "message": "Selection cancelled."}
        result = validate_selected_path("file", selected[0])
        result["cancelled"] = False
        return result

    def select_files(self, initial_dir: Optional[str] = None,
                     file_types: Optional[Sequence[str]] = None) -> Dict[str, Any]:
        """Open a native multi-file picker and validate every selected file."""
        try:
            wv = self._wv()
            selected = self._call_dialog(
                self._dialog_const(wv, "OPEN", "OPEN_DIALOG"),
                allow_multiple=True,
                directory=self._normalize_initial_dir(initial_dir),
                file_types=tuple(file_types or ()),
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "cancelled": False, "error": "dialog_error", "message": f"Could not open file dialog: {exc}"}
        if not selected:
            return {"ok": False, "cancelled": True, "error": "cancelled", "message": "Selection cancelled."}
        max_files = _max_files()
        if len(selected) > max_files:
            return {
                "ok": False,
                "cancelled": False,
                "error": "too_many_files",
                "message": f"Select at most {max_files} files at once.",
            }
        accepted: List[Dict[str, Any]] = []
        rejected: List[Dict[str, str]] = []
        for raw in selected:
            check = validate_selected_path("file", raw)
            if check.get("ok"):
                accepted.append(check)
            else:
                rejected.append({
                    "name": os.path.basename(str(raw)) or str(raw),
                    "reason": str(check.get("message") or "Invalid file."),
                })
        return {
            "ok": len(rejected) == 0 and len(accepted) > 0,
            "cancelled": False,
            "kind": "files",
            "files": accepted,
            "rejected": rejected,
            "message": (
                f"{len(accepted)} file(s) selected."
                if not rejected
                else f"{len(rejected)} file(s) refused: {rejected[0]['reason']}"
            ),
        }
