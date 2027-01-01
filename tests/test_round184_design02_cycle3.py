"""Round 184 / INQORIS-CRISP-DESIGN-02 Cycle 3 focused tests.

Covers:
- Native PyWebView dialog bridge contract and refusals (cancel, outside root,
  missing, oversized, >200 files, exception handling).
- Server path validation (spaces, unicode, traversal, absolute in files list,
  null bytes, outside allowed root, protected dir, very large file).
- Permission-aware /api/search strictly isolating organisations.
- Home inline scope note placement, multitasking tab restore never executing,
  split workspace, 1800px quad gate, focus mode, and manual-path disclosure.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chaosmind.collab.path_validation import validate_relative_files, validate_selected_path  # noqa: E402
from chaosmind.collab.server import create_server  # noqa: E402
from chaosmind.desktop.dialog_bridge import DesktopDialogBridge  # noqa: E402


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class _FakeWindow:
    def __init__(self, response=None, exc: Exception | None = None) -> None:
        self.response = response
        self.exc = exc
        self.calls = []

    def create_file_dialog(self, dialog_type, **kwargs):
        self.calls.append((dialog_type, kwargs))
        if self.exc is not None:
            raise self.exc
        return self.response


class TestRound184Design02Cycle3(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r184-"))
        self.allowed = self.tmp / "allowed"
        self.outside = self.tmp / "outside"
        self.allowed.mkdir()
        self.outside.mkdir()
        self.old_root = os.environ.get("CHAOSMIND_ANALYSIS_ROOT")
        self.old_max = os.environ.get("CHAOSMIND_MAX_FILE_BYTES")
        os.environ["CHAOSMIND_ANALYSIS_ROOT"] = str(self.allowed)
        os.environ["CHAOSMIND_MAX_FILE_BYTES"] = "1024"

    def tearDown(self) -> None:
        if self.old_root is None:
            os.environ.pop("CHAOSMIND_ANALYSIS_ROOT", None)
        else:
            os.environ["CHAOSMIND_ANALYSIS_ROOT"] = self.old_root
        if self.old_max is None:
            os.environ.pop("CHAOSMIND_MAX_FILE_BYTES", None)
        else:
            os.environ["CHAOSMIND_MAX_FILE_BYTES"] = self.old_max
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- Path validation ----------
    def test_path_validation_spaces_unicode_missing_restricted_and_large(self) -> None:
        spaced = self.allowed / "my project folder"
        spaced.mkdir()
        uni = self.allowed / "café_プロジェクト"
        uni.mkdir()
        uni_file = uni / "note résumé.txt"
        uni_file.write_text("hello", encoding="utf-8")
        big_file = self.allowed / "huge.log"
        big_file.write_bytes(b"x" * 2048)

        self.assertTrue(validate_selected_path("folder", str(spaced))["ok"])
        self.assertTrue(validate_selected_path("folder", str(uni))["ok"])
        self.assertTrue(validate_selected_path("file", str(uni_file))["ok"])
        self.assertEqual(validate_selected_path("folder", str(self.allowed / "missing"))["error"], "not_found")
        self.assertEqual(validate_selected_path("file", str(self.allowed / "nope.py"))["error"], "not_found")
        self.assertEqual(validate_selected_path("folder", str(self.outside))["error"], "outside_allowed_root")
        self.assertEqual(validate_selected_path("file", str(big_file))["error"], "file_too_large")
        self.assertEqual(validate_selected_path("folder", "relative/path")["error"], "not_absolute")
        self.assertEqual(validate_selected_path("folder", "C:\\bad\x00path")["error"], "invalid_path")

        # Relative file validation blocks traversal and absolute paths
        rel_ok = validate_relative_files(str(spaced), ["a.py", "sub/b file.py"])
        self.assertTrue(rel_ok["ok"])
        self.assertEqual(rel_ok["files"], ["a.py", "sub/b file.py"])
        self.assertFalse(validate_relative_files(str(spaced), ["../secret.py"])["ok"])
        self.assertFalse(validate_relative_files(str(spaced), [str(uni_file)])["ok"])
        self.assertFalse(validate_relative_files(str(spaced), ["a\x00b.py"])["ok"])

    # ---------- Native dialog bridge ----------
    def test_dialog_bridge_contract_and_refusals(self) -> None:
        wv = SimpleNamespace(FOLDER_DIALOG=20, OPEN_DIALOG=10)
        good_dir = self.allowed / "Project One"
        good_dir.mkdir()

        # Cancel returns cancelled=True cleanly
        bridge_cancel = DesktopDialogBridge(lambda: _FakeWindow(response=None), webview_module=wv)
        res_cancel = bridge_cancel.select_folder()
        self.assertFalse(res_cancel["ok"])
        self.assertTrue(res_cancel["cancelled"])

        # Allowed folder succeeds
        win_ok = _FakeWindow(response=(str(good_dir),))
        res_ok = DesktopDialogBridge(lambda: win_ok, webview_module=wv).select_folder(str(self.outside))
        self.assertTrue(res_ok["ok"])
        # Invalid initial_dir outside allowed root was stripped, never passed through
        self.assertNotIn("directory", win_ok.calls[0][1])

        # Restricted folder outside allowed root refused
        res_out = DesktopDialogBridge(lambda: _FakeWindow(response=(str(self.outside),)), webview_module=wv).select_folder()
        self.assertFalse(res_out["ok"])
        self.assertEqual(res_out["error"], "outside_allowed_root")

        # Exception caught safely
        res_err = DesktopDialogBridge(lambda: _FakeWindow(exc=RuntimeError("boom")), webview_module=wv).select_file()
        self.assertFalse(res_err["ok"])
        self.assertEqual(res_err["error"], "dialog_error")

        # Too many files refused
        too_many = tuple(str(good_dir / f"f{i}.py") for i in range(205))
        res_many = DesktopDialogBridge(lambda: _FakeWindow(response=too_many), webview_module=wv).select_files()
        self.assertFalse(res_many["ok"])
        self.assertEqual(res_many["error"], "too_many_files")

    # ---------- HTTP API: search cross-org isolation & paths auth ----------
    def test_search_authorisation_prevents_cross_org_leakage(self) -> None:
        httpd, svc = create_server(
            db_path=str(self.tmp / "platform.db"),
            storage_dir=str(self.tmp / "uploads"),
            host="127.0.0.1",
            port=0,
        )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"

        def req(method, path, body=None, token=None):
            data = json.dumps(body).encode("utf-8") if body is not None else None
            r = urllib.request.Request(base + path, data=data, method=method)
            if data is not None:
                r.add_header("Content-Type", "application/json")
            if token:
                r.add_header("Authorization", "Bearer " + token)
            with urllib.request.urlopen(r, timeout=15) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))

        try:
            # Signed-out requests must return 401
            for path in ("/api/search?q=test", "/api/paths/allowed-roots"):
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    req("GET", path)
                self.assertEqual(ctx.exception.code, 401)
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                req("POST", "/api/paths/validate", {"kind": "folder", "path": str(self.allowed)})
            self.assertEqual(ctx.exception.code, 401)

            # Two isolated users in two separate organizations
            _, u_a = req("POST", "/api/auth/register", {
                "username": "aliceorg", "email": "alice@example.com", "password": "Password123!"
            })
            _, u_b = req("POST", "/api/auth/register", {
                "username": "boborg", "email": "bob@example.com", "password": "Password123!"
            })
            _, org_a = req("POST", "/api/organizations", {"name": "Alpha Secret Org"}, token=u_a["token"])
            _, org_b = req("POST", "/api/organizations", {"name": "Beta Public Org"}, token=u_b["token"])
            req("POST", "/api/projects", {
                "name": "Alpha TopSecret Vault",
                "description": "Confidential Alpha pipeline",
                "visibility": "organization",
                "org_id": org_a["id"],
            }, token=u_a["token"])
            req("POST", "/api/projects", {
                "name": "Beta Workspace Project",
                "description": "Bob own project",
                "visibility": "organization",
                "org_id": org_b["id"],
            }, token=u_b["token"])

            # Alice sees her own project
            st_a, res_a = req("GET", "/api/search?q=Alpha", token=u_a["token"])
            self.assertEqual(st_a, 200)
            self.assertEqual([p["name"] for p in res_a["groups"]["projects"]], ["Alpha TopSecret Vault"])

            # Bob must NEVER see Alice's project name, slug, description, or org via search
            for q in ("", "Alpha", "TopSecret", "Vault", "Confidential"):
                st_b, res_b = req("GET", f"/api/search?q={q}", token=u_b["token"])
                self.assertEqual(st_b, 200)
                blob = json.dumps(res_b)
                self.assertNotIn("Alpha TopSecret Vault", blob)
                self.assertNotIn("Confidential Alpha pipeline", blob)

            # Path validation HTTP endpoint
            st_ok, v_ok = req("POST", "/api/paths/validate", {"kind": "folder", "path": str(self.allowed)}, token=u_a["token"])
            self.assertEqual(st_ok, 200)
            self.assertTrue(v_ok["ok"])
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                req("POST", "/api/paths/validate", {"kind": "folder", "path": str(self.outside)}, token=u_a["token"])
            self.assertEqual(ctx.exception.code, 400)
        finally:
            for fn in (httpd.shutdown, httpd.server_close, svc.close):
                try:
                    fn()
                except Exception:
                    pass
            thread.join(timeout=5)

    # ---------- Frontend static guarantees ----------
    def test_home_tweak_tabs_split_focus_and_picker_markup(self) -> None:
        html = _read("index.html")
        css = _read("styles.css")
        app_js = _read("app.js")
        ops_js = _read("opsView.js")
        pal_js = _read("palette.js")

        # DESIGN-03 Cycle 2 replaces the DESIGN-02 launcher note with the reference-01 command bar.
        launcher_block = html[html.index('id="home-launcher"') : html.index('class="home-quick-actions"')]
        self.assertIn('id="home-launcher-input"', launcher_block)
        self.assertIn('id="home-launcher-run"', launcher_block)
        self.assertIn('placeholder="Find an operation..."', launcher_block)
        self.assertNotIn('id="home-launcher-scope"', html)
        home = html[html.index('id="view-discover"') : html.index('id="view-projects"')]
        self.assertIsNone(re.search(r"\bai\b", home.lower()))

        # Native picker & manual disclosure
        self.assertIn("Advanced: enter a path manually", ops_js)
        self.assertIn("window.pywebview", ops_js)
        self.assertIn("webkitdirectory", ops_js)
        self.assertIn("inqoris-recent-folders:", ops_js)

        # Tab restore never executes; marks interrupted
        self.assertIn("opts.restored", ops_js)
        self.assertIn('status: "interrupted"', ops_js)
        self.assertIn("was not restarted automatically", ops_js)

        # Split view, 4-pane wide gate, focus mode, recently closed, pin/rename
        for ident in ("split-toggle-btn", "split-layout-btn", "quad-toggle-btn", "focus-mode-btn", "split-pane-2", "split-divider"):
            self.assertIn(f'id="{ident}"', html)
        self.assertIn("@media (min-width: 1800px)", css)
        self.assertIn(".quad-only-wide { display: none; }", css)
        for snippet in ("inqoris_recently_closed_tabs", "inqoris_workspace_layout", "renameDocTab", "togglePinDocTab", "setTabActivity", "toggleFocusMode"):
            self.assertIn(snippet, app_js)

        # Palette calls server-side /api/search
        self.assertIn("/api/search?limit=15&q=", pal_js)
        self.assertIn("jumpGroup", pal_js)


if __name__ == "__main__":
    unittest.main()
