"""Round 192 / INQORIS DESIGN-03 Cycle 7: settings and appearance (reference 06)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chaosmind.collab.api import PlatformAPI  # noqa: E402
from chaosmind.collab.server import create_server  # noqa: E402
from chaosmind.collab.service import PlatformService  # noqa: E402

EVIDENCE = ROOT / "docs" / "evidence" / "design03" / "cycle7"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def _service(tmp: str) -> PlatformService:
    return PlatformService(
        db_path=os.path.join(tmp, "platform.db"),
        storage_dir=os.path.join(tmp, "uploads"),
    )


def _http(base: str, method: str, path: str, body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, (json.loads(raw) if raw else {})


class SettingsAppearanceCycle7Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="r192-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svc = _service(self.tmp.name)
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.api = PlatformAPI(self.svc)

    def _ctx(self, body=None):
        return {"actor_id": self.owner_id, "query": {}, "params": {}, "body": body or {}, "data": {}}

    # ---------- Markup: six tabs and reference 06 appearance ----------
    def test_cycle7_six_tabs_and_appearance_markup(self) -> None:
        html = _read("index.html")
        view = html[html.index('id="view-settings"') : html.index('id="view-security"')]
        for label in ("General", "Appearance", "Account", "Security", "Notifications", "Shortcuts"):
            self.assertIn(f'data-settings-tab="{label.lower()}"', view)
            self.assertRegex(view, r"data-settings-tab=\"" + label.lower() + r"\"[^>]*>" + label + "<")
        for tab in ("general", "appearance", "account", "security", "notifications", "shortcuts"):
            self.assertIn(f'data-settings-tab="{tab}"', html)
        appearance = html[html.index('id="settings-appearance"'):html.index('id="settings-apikeys"')]
        self.assertIn(">Appearance</h2>", appearance)
        self.assertIn("Theme", appearance)
        for tile in ("light", "dark", "system"):
            self.assertIn(f'data-theme-tile="{tile}"', appearance)
            self.assertIn(f'value="{tile}"', appearance)
        self.assertEqual(appearance.count('class="settings-v7-theme-tile"'), 3)
        self.assertIn("Text size", appearance)
        for choice in ("small", "standard", "large"):
            self.assertIn(f'data-text-size-choice="{choice}"', appearance)
        self.assertIn("Interface density", appearance)
        for choice in ("comfortable", "compact"):
            self.assertIn(f'data-density-choice="{choice}"', appearance)
        self.assertIn("Reduce motion", appearance)
        self.assertIn("Turn off transitions and animations.", appearance)
        self.assertIn('id="reduce_motion"', appearance)
        # Legacy save/cancel controls stay in the DOM for existing tests and are hidden.
        self.assertIn('<div class="row form-actions"><button id="save_theme"', appearance)
        self.assertIn('id="cancel_theme"', appearance)
        # Other tabs show real existing settings or honest informational states.
        self.assertIn('id="settings-notifications-panel"', view)
        self.assertIn("Email, push and per-event notification preferences do not exist in this release.", view)
        self.assertIn('id="settings-shortcuts-panel"', view)
        self.assertIn("Keyboard shortcuts are fixed in this release.", view)
        for shortcut in ("Ctrl", "K", "W", "O", "B", "F"):
            self.assertIn(shortcut, view[view.index('id="settings-shortcuts-panel"'):])
        # Existing settings sections remain in the DOM with their ids and keys.
        for key, name in (
            ("account", "settings-account"), ("security", "settings-security"), ("plan", "settings-plan"),
            ("appearance", "settings-appearance"), ("apikeys", "settings-apikeys"),
            ("members", "settings-members"), ("data", "settings-data"), ("concurrency", "settings-concurrency"),
        ):
            self.assertIn(f'id="{name}"', html)
            self.assertIn(f'data-settings-section="{key}"', html)

    def test_cycle7_appearance_css_contract(self) -> None:
        css = _read("styles.css")
        block = css[css.index("DESIGN-03 Cycle 7: settings tabs and appearance controls") :]
        for token in (
            'html { font-size: 16px; }',
            'html[data-text-size="small"] { font-size: 14px; }',
            'html[data-text-size="large"] { font-size: 18px; }',
            ".settings-v7-tabs",
            "border-bottom: 1px solid var(--color-border);",
            ".settings-v7-tab.active",
            "background: var(--color-surface-muted);",
            "font-weight: 500;",
            "color: var(--color-text-secondary);",
            ".settings-v7-theme-tile",
            "width: 212px;",
            "border-radius: 10px;",
            "background: var(--color-surface);",
            "border: 1px solid var(--color-border);",
            ".settings-v7-theme-tile.is-selected",
            "border: 2px solid var(--color-text);",
            'content: "\\2713";',
            ".settings-v7-row",
            "grid-template-columns: 250px minmax(0, 1fr);",
            "padding: 20px 0;",
            "border-bottom: 1px solid var(--color-border-subtle);",
            ".settings-v7-segmented",
            ".settings-v7-seg.active",
            "font-size: 32px;",
            ".recent-row",
            ".ops-row-v3",
            ".project-list-row",
            "min-height: var(--density-row-height);",
            "min-height: var(--density-ops-row-height);",
        ):
            self.assertIn(token, block)
        # No rounded container around the whole appearance group.
        self.assertIn("background: transparent;", block)
        tokens = _read("tokens.css")
        for token in (
            "--text-xs: 0.75rem;", "--text-base: 0.875rem;", "--text-lg: 1rem;", "--text-3xl: 1.75rem;",
            "--density-row-height: 56px;", "--density-ops-row-height: 72px;",
            'html[data-density="compact"]',
            "--density-row-height: 44px;", "--density-ops-row-height: 48px;",
            "--preview-light-bg: #FFFFFF;", "--preview-dark-bg: #3D3D3D;",
        ):
            self.assertIn(token, tokens)

    def test_cycle7_theme_js_applies_and_exports_preferences(self) -> None:
        js = _read("theme.js")
        for token in (
            'var TEXT_SIZE_KEY = "inqoris-text-size";',
            'var DENSITY_KEY = "inqoris-density";',
            'var REDUCE_MOTION_KEY = "inqoris-reduce-motion";',
            'root.setAttribute("data-text-size", value);',
            'root.setAttribute("data-density", value);',
            'root.classList.add("reduce-motion");',
            'root.classList.remove("reduce-motion");',
            "setTextSize: setTextSize",
            "setDensity: setDensity",
            "setReduceMotion: setReduceMotion",
            "getTextSize: function",
            "getDensity: function",
            "getReduceMotion: function",
        ):
            self.assertIn(token, js)
        self.assertNotIn("root.classList.toggle", js)
        script = r"""
const fs = require('fs');
const classes = new Set();
const root = {
  attrs: {},
  classList: {
    add(...names) { names.forEach(n => classes.add(n)); },
    remove(...names) { names.forEach(n => classes.delete(n)); },
    contains(n) { return classes.has(n); }
  },
  setAttribute(k, v) { this.attrs[k] = String(v); },
  getAttribute(k) { return this.attrs[k] === undefined ? null : this.attrs[k]; }
};
const store = {};
global.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const document = { documentElement: root, addEventListener() {}, getElementById() { return null; }, querySelectorAll() { return []; } };
const window = { matchMedia: () => ({ matches: false, addEventListener() {} }) };
eval(fs.readFileSync(process.argv[1], 'utf8'));
const api = window.InqorisTheme;
const initial = { text: api.getTextSize(), density: api.getDensity(), motion: api.getReduceMotion(), theme: api.get() };
api.set('dark', true);
api.setTextSize('large', true);
api.setDensity('compact', true);
api.setReduceMotion(true, true);
const applied = {
  theme: root.attrs['data-theme'], themeClass: classes.has('theme-dark'),
  text: root.attrs['data-text-size'], density: root.attrs['data-density'],
  motion: classes.has('reduce-motion'),
  stored: { text: store['inqoris-text-size'], density: store['inqoris-density'], motion: store['inqoris-reduce-motion'] }
};
api.setTextSize('small', false); api.setDensity('comfortable', false); api.setReduceMotion(false, false);
const reset = { text: root.attrs['data-text-size'], density: root.attrs['data-density'], motion: classes.has('reduce-motion') };
console.log(JSON.stringify({ initial, applied, reset }));
"""
        out = subprocess.check_output(
            ["node", "-e", script, str(STATIC / "theme.js")], text=True
        )
        res = json.loads(out)
        self.assertEqual(res["initial"], {"text": "standard", "density": "comfortable", "motion": False, "theme": "light"})
        self.assertEqual(res["applied"]["theme"], "dark")
        self.assertTrue(res["applied"]["themeClass"])
        self.assertEqual(res["applied"]["text"], "large")
        self.assertEqual(res["applied"]["density"], "compact")
        self.assertTrue(res["applied"]["motion"])
        self.assertEqual(res["applied"]["stored"], {"text": "large", "density": "compact", "motion": "1"})
        self.assertEqual(res["reset"], {"text": "small", "density": "comfortable", "motion": False})

    def test_cycle7_settings_view_wires_real_controls_and_tabs(self) -> None:
        js = _read("settingsView.js")
        for token in (
            'var TAB_KEYS = ["general", "appearance", "account", "security", "notifications", "shortcuts"];',
            "function normalizeSectionKey",
            "function applyThemeChoice",
            "function applyTextSizeChoice",
            "function applyDensityChoice",
            "function applyReduceMotionChoice",
            "function saveAppearance",
            'post("/api/settings/appearance", payload)',
            "saveAppearance({ theme: r.value })",
            "saveAppearance({ text_size: lastLoaded.text_size })",
            "saveAppearance({ density: lastLoaded.density })",
            "saveAppearance({ reduce_motion: on })",
            "prefs.text_size",
            "prefs.density",
            'prefs.reduce_motion === "1"',
            'document.querySelectorAll("[data-settings-tab]")',
            "data-text-size-choice",
            "data-density-choice",
            "data-theme-tile",
            "window.InqorisTheme.setTextSize(value, true)",
            "window.InqorisTheme.setDensity(value, true)",
            "window.InqorisTheme.setReduceMotion(!!on, true)",
            'if (window.InqorisTheme && window.InqorisTheme.set) window.InqorisTheme.set(value, true)',
        ):
            self.assertIn(token, js)
        for legacy in ("save_theme", "cancel_theme", "cancel_profile", "cancel_password", "cancel_storage", "cancel_concurrency"):
            self.assertIn(legacy, js)
        app = _read("app.js")
        for token in (
            'general: "General", appearance: "Appearance", account: "Account", security: "Security",',
            'notifications: "Notifications", shortcuts: "Shortcuts",',
            "window.location.hash === \"#security\"",
            "window.InqorisTheme.setTextSize(prefs.text_size || \"standard\", true)",
            "window.InqorisTheme.setDensity(prefs.density || \"comfortable\", true)",
            "window.InqorisTheme.setReduceMotion(",
        ):
            self.assertIn(token, app)

    # ---------- Backend: validated, persisted appearance preferences ----------
    def test_cycle7_appearance_all_fields_persist_across_service_rebuild(self) -> None:
        status, body = self.api._h_settings_appearance(self._ctx(body={
            "theme": "dark", "text_size": "large", "density": "compact", "reduce_motion": True,
        }))
        self.assertEqual(status, 200)
        self.assertEqual(body, {"theme": "dark", "text_size": "large", "density": "compact", "reduce_motion": True})
        # A fresh service over the same database keeps all four values.
        svc2 = _service(self.tmp.name)
        api2 = PlatformAPI(svc2)
        status2, body2 = api2._h_settings_get(self._ctx())
        self.assertEqual(status2, 200)
        prefs = body2["preferences"]
        self.assertEqual(prefs.get("theme"), "dark")
        self.assertEqual(prefs.get("text_size"), "large")
        self.assertEqual(prefs.get("density"), "compact")
        self.assertEqual(prefs.get("reduce_motion"), "1")
        # Partial updates keep the other stored values and change only the requested one.
        status3, _ = api2._h_settings_appearance(self._ctx(body={"reduce_motion": False}))
        self.assertEqual(status3, 200)
        status4, body4 = api2._h_settings_get(self._ctx())
        prefs4 = body4["preferences"]
        self.assertEqual(prefs4.get("theme"), "dark")
        self.assertEqual(prefs4.get("text_size"), "large")
        self.assertEqual(prefs4.get("density"), "compact")
        self.assertEqual(prefs4.get("reduce_motion"), "0")
        with svc2.db.transaction() as conn:
            actions = [r["action"] for r in conn.execute(
                "SELECT action FROM activity_events WHERE actor_id = ? ORDER BY created_at ASC", (self.owner_id,)
            ).fetchall()]
        self.assertIn("appearance.theme_changed", actions)
        self.assertIn("appearance.preferences_changed", actions)

    def test_cycle7_appearance_validation_rejects_bad_values_without_writes(self) -> None:
        status, body = self.api._h_settings_appearance(self._ctx(body={"theme": "blue"}))
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["message"], "theme must be light, dark or system")
        for payload, field in (
            ({"text_size": "huge"}, "text_size"),
            ({"density": "cozy"}, "density"),
            ({"reduce_motion": "maybe"}, "reduce_motion"),
        ):
            status, body = self.api._h_settings_appearance(self._ctx(body=payload))
            self.assertEqual(status, 400)
            self.assertIn(field, body["error"]["message"])
        # A mixed payload with one bad value writes nothing at all.
        status, _ = self.api._h_settings_appearance(self._ctx(body={
            "theme": "dark", "text_size": "large", "density": "tight",
        }))
        self.assertEqual(status, 400)
        status, body = self.api._h_settings_get(self._ctx())
        self.assertEqual(body["preferences"], {})
        status, _ = self.api._h_settings_appearance(self._ctx(body={}))
        self.assertEqual(status, 400)

    def test_cycle7_http_endpoints_require_authentication_and_persist(self) -> None:
        httpd, svc = create_server(
            db_path=str(Path(self.tmp.name) / "http.db"),
            storage_dir=str(Path(self.tmp.name) / "http_uploads"),
            host="127.0.0.1",
            port=0,
        )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            for method, path, payload in (
                ("GET", "/api/settings", None),
                ("POST", "/api/settings/appearance", {"theme": "dark"}),
            ):
                status, _ = _http(base, method, path, payload)
                self.assertEqual(status, 401, f"{method} {path} must require authentication")
            status, reg = _http(base, "POST", "/api/auth/register", {
                "username": "appearanceuser", "email": "appearance@example.com", "password": "password123",
            })
            self.assertEqual(status, 201)
            token = reg["token"]
            status, body = _http(base, "POST", "/api/settings/appearance", {
                "theme": "dark", "text_size": "large", "density": "compact", "reduce_motion": True,
            }, token=token)
            self.assertEqual(status, 200)
            self.assertEqual(body["text_size"], "large")
            status, settings = _http(base, "GET", "/api/settings", token=token)
            self.assertEqual(status, 200)
            prefs = settings["preferences"]
            self.assertEqual(prefs.get("theme"), "dark")
            self.assertEqual(prefs.get("text_size"), "large")
            self.assertEqual(prefs.get("density"), "compact")
            self.assertEqual(prefs.get("reduce_motion"), "1")
        finally:
            for fn in (httpd.shutdown, httpd.server_close, svc.close):
                try:
                    fn()
                except Exception:
                    pass
            thread.join(timeout=5)

    # ---------- Real-app capture evidence ----------
    def test_cycle7_capture_meta_proves_controls_and_persistence(self) -> None:
        meta_path = EVIDENCE / "CAPTURE_META.json"
        self.assertTrue(meta_path.exists(), "run scripts/round192_design03_cycle7.py first")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta.get("cycle"), "DESIGN-03 Cycle 7")
        self.assertEqual(meta.get("console_errors"), 0, meta.get("console_error_messages"))
        files = {item["file"].split("/")[-1] for item in meta["screenshots"]}
        for needed in (
            "appearance-light-1366.png", "appearance-light-1920.png",
            "general-1366.png", "account-1366.png", "security-1366.png",
            "notifications-1366.png", "shortcuts-1366.png",
            "appearance-dark-1366.png", "appearance-text-large-1366.png",
        ):
            self.assertIn(needed, files)
            self.assertTrue((EVIDENCE / needed).exists())
        for shot in meta["screenshots"]:
            self.assertEqual(shot["overflow_px"], 0, shot["file"])
        checks = meta["checks"]
        self.assertEqual(checks["theme"]["applied"], "dark")
        self.assertEqual(checks["theme"]["resolved"], "dark")
        self.assertIn("✓", checks["theme"]["check_mark"] or "")
        self.assertEqual(checks["text_size"]["standard_root_px"], "16px")
        self.assertEqual(checks["text_size"]["large_root_px"], "18px")
        self.assertEqual(checks["text_size"]["small_root_px"], "14px")
        self.assertEqual(checks["density"]["compact_density"], "compact")
        self.assertGreater(checks["density"]["home_comfortable_h"], checks["density"]["home_compact_h"])
        self.assertGreater(checks["density"]["operations_comfortable_h"], checks["density"]["operations_compact_h"])
        self.assertGreater(checks["density"]["projects_comfortable_h"], checks["density"]["projects_compact_h"])
        self.assertTrue(checks["reduce_motion"]["class_on"])
        self.assertFalse(checks["reduce_motion"]["class_off"])
        persisted = checks["reload_persistence"]
        self.assertEqual(persisted["theme"], "dark")
        self.assertEqual(persisted["resolved_theme"], "dark")
        self.assertEqual(persisted["text_size"], "large")
        self.assertEqual(persisted["root_font_px"], "18px")
        self.assertEqual(persisted["density"], "compact")
        self.assertTrue(persisted["reduce_motion_class"])
        self.assertTrue(persisted["reduce_motion_checked"])
        self.assertEqual(persisted["server_preferences"]["theme"], "dark")
        self.assertEqual(persisted["server_preferences"]["text_size"], "large")
        self.assertEqual(persisted["server_preferences"]["density"], "compact")
        self.assertEqual(persisted["server_preferences"]["reduce_motion"], "1")
        tabs = checks["tabs"]
        for tab in ("general", "appearance", "account", "security", "notifications", "shortcuts"):
            self.assertTrue(tabs[tab]["visible"], tab)
            self.assertTrue(tabs[tab]["tab_active"], tab)
        self.assertEqual(tabs["general"]["visible_sections"],
                         ["settings-plan", "settings-apikeys", "settings-members", "settings-data", "settings-concurrency"])


if __name__ == "__main__":
    unittest.main()
