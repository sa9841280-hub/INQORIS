"""Round 185 / INQORIS-CRISP-DESIGN-02 Cycle 4 focused tests.

Covers theme labels for all 3 choices, settings persistence across changed
sections, real package version exposure, auth pricing-link removal & centred
card layout, Home scope note placement, focus/reduced-motion/skeletons, and
an honest performance smoke check (not the 20-trial Playwright benchmark).
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"

from chaosmind import __version__  # noqa: E402
from chaosmind.collab.server import create_server  # noqa: E402


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class TestRound185Design02Cycle4(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="r185-c4-")
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp, "platform.db"),
            storage_dir=os.path.join(self.tmp, "uploads"),
            host="127.0.0.1",
            port=0,
        )
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        for fn in (self.httpd.shutdown, self.httpd.server_close, self.svc.close):
            try:
                fn()
            except Exception:
                pass
        self.thread.join(timeout=5)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _req(self, method: str, path: str, body=None, token=None, headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
            return resp.status, dict(resp.headers), (json.loads(raw.decode("utf-8")) if raw else None)

    def test_home_scope_note_moved_below_launcher_box(self):
        html = _read("index.html")
        launcher_start = html.index('id="home-launcher"')
        launcher_bottom = html.index('class="home-launcher-bottom"', launcher_start)
        quick_start = html.index('class="home-quick-actions"', launcher_start)
        bottom_block = html[launcher_bottom:quick_start]
        scope_pos = bottom_block.index('id="home-launcher-scope"')
        close_launcher_pos = bottom_block.index("</div>\n            </div>")
        self.assertGreater(scope_pos, close_launcher_pos, "scope note must sit under #home-launcher, outside its bottom row")
        self.assertIn('aria-describedby="home-launcher-scope"', html)

    def test_theme_labels_cover_light_dark_system_and_first_run(self):
        theme_js = _read("theme.js")
        self.assertIn('return "Theme: System (" + (active === "dark" ? "Dark" : "Light") + ")";', theme_js)
        self.assertIn('return theme === "dark" ? "Theme: Dark" : "Theme: Light";', theme_js)
        self.assertIn("prefers-color-scheme: dark", theme_js)
        settings_js = _read("settingsView.js")
        self.assertIn("function updateThemeResolvedLabel", settings_js)
        self.assertIn("following device", settings_js)
        app_js = _read("app.js")
        self.assertNotIn('if (value && value !== "system")', app_js)

    def test_auth_has_no_pricing_redirect_and_uses_single_centred_card(self):
        html = _read("index.html")
        auth_block = html[html.index('id="auth-screen"'):html.index('id="app-shell"')]
        self.assertNotIn("/pricing", auth_block)
        self.assertIn("auth-centered", auth_block)
        self.assertNotIn("auth-aside", auth_block)
        for fid in ("login-form", "register-form", "reset-password-form", "mfa-login-form", "verify-email-form", "first-run-panel"):
            self.assertIn(f'id="{fid}"', auth_block)
        app_js = _read("app.js")
        self.assertNotIn('"/pricing"', app_js)

    def test_settings_persistence_and_real_package_version(self):
        _, _, reg = self._req("POST", "/api/auth/register", {
            "username": "c4user",
            "email": "c4@example.com",
            "password": "StrongPassword123!",
            "display_name": "Cycle Four",
        })
        tok = reg["token"]

        _, _, health = self._req("GET", "/api/health")
        self.assertEqual(health["version"], __version__)

        self._req("POST", "/api/settings/profile", {
            "display_name": "Updated Name",
            "current_password": "StrongPassword123!",
        }, token=tok)
        self._req("POST", "/api/settings/appearance", {"theme": "dark"}, token=tok)
        custom_storage = os.path.join(self.tmp, "custom-storage")
        self._req("POST", "/api/settings/data/location", {
            "path": custom_storage,
            "current_password": "StrongPassword123!",
        }, token=tok)
        self._req("POST", "/api/settings/concurrency", {
            "value": 3,
            "current_password": "StrongPassword123!",
        }, token=tok)

        _, _, settings = self._req("GET", "/api/settings", token=tok)
        self.assertEqual(settings["user"]["display_name"], "Updated Name")
        self.assertEqual(settings["preferences"]["theme"], "dark")
        self.assertEqual(settings["storage_location"], custom_storage)
        self.assertEqual(settings["worker_concurrency"], 3)
        self.assertEqual(settings["app_version"], __version__)

        settings_js = _read("settingsView.js")
        for dead in ('$("save_2fa")', '$("create_key")', '$("key_list")'):
            self.assertNotIn(dead, settings_js)

    def test_focus_skeleton_and_reduced_motion_rules(self):
        css = _read("styles.css")
        self.assertNotRegex(css, r"#[0-9a-fA-F]{3,8}\b")
        self.assertIn(":focus-visible", css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertIn(".skeleton-stack", css)
        self.assertIn(".settings-shell-grid", css)
        state_js = _read("stateViews.js")
        self.assertIn("skeleton-stack", state_js)

    def test_static_etag_and_operations_smoke_check(self):
        # Honest smoke check only: verifies ETag/304 caching and single-call latency.
        # Full 20-trial browser measurements live in scripts/round185_perf.py.
        with urllib.request.urlopen(self.base + "/static/styles.css", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            etag = resp.headers.get("ETag")
            self.assertTrue(etag)
        req = urllib.request.Request(self.base + "/static/styles.css", headers={"If-None-Match": etag})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                self.fail(f"Expected 304 Not Modified, got {resp.status}")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 304)

        t0 = time.perf_counter()
        with urllib.request.urlopen(self.base + "/api/health", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(elapsed_ms, 500.0)


if __name__ == "__main__":
    unittest.main()
