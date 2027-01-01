#!/usr/bin/env python3
"""Round 192 / INQORIS DESIGN-03 Cycle 7 real-app captures (reference 06 settings and appearance)."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from playwright.sync_api import sync_playwright  # noqa: E402
from chaosmind.collab.server import create_server  # noqa: E402

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle7"
DEMO_USER = "demoowner"
DEMO_PASS = "DemoPassword123!"

SOURCE_TEXT = (
    "from payments import charge\n"
    "\n"
    "def checkout(amount: int, user_id: str) -> dict:\n"
    "    if amount <= 0\n"
    "        raise ValueError(\"Amount must be positive\")\n"
    "\n"
    "    result = charge(user_id, amount)\n"
    "    return {\"status\": \"ok\", \"id\": result.id}\n"
)


def api(base: str, method: str, path: str, body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def png_size(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    w, h = struct.unpack(">II", raw[16:24])
    return int(w), int(h)


def record(page, name: str, caption: str) -> dict:
    page.mouse.move(0, 0)
    page.wait_for_timeout(200)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=False)
    w, h = png_size(out)
    overflow = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
    sha = hashlib.sha256(out.read_bytes()).hexdigest()[:12]
    print(f"captured {out.name}: {w}x{h} overflow={overflow}px sha={sha}")
    return {
        "file": f"docs/evidence/design03/cycle7/{out.name}",
        "caption": caption,
        "width": w,
        "height": h,
        "overflow_px": int(overflow),
        "sha256_12": sha,
    }


def open_settings(page, tab: str = "appearance") -> None:
    if not page.locator("#view-settings:not(.hidden)").count():
        page.click('a.nav-item[href="/settings"]')
    page.wait_for_selector(".settings-v7-tabs", timeout=10000)
    page.wait_for_selector("#view-settings:not(.hidden)", timeout=10000)
    page.click(f'[data-settings-tab="{tab}"]')
    page.wait_for_timeout(250)
    if tab == "appearance":
        page.wait_for_selector("#settings-appearance:not(.hidden)", timeout=10000)
        page.wait_for_selector("#settings-loading.hidden", state="attached", timeout=10000)


def tabs_check(page) -> dict:
    return page.evaluate("""() => {
      const active = document.querySelector('.settings-v7-tab.active');
      const visibleSections = Array.from(document.querySelectorAll('#settings-content .settings-section'))
        .filter(s => !s.classList.contains('hidden')).map(s => s.id);
      const panels = {
        general: !document.getElementById('settings-general-head').classList.contains('hidden'),
        appearance: !document.getElementById('settings-appearance').classList.contains('hidden'),
        account: !document.getElementById('settings-account').classList.contains('hidden'),
        security: !document.getElementById('settings-security').classList.contains('hidden'),
        notifications: !document.getElementById('settings-notifications-panel').classList.contains('hidden'),
        shortcuts: !document.getElementById('settings-shortcuts-panel').classList.contains('hidden')
      };
      const current = active ? active.getAttribute('data-settings-tab') : null;
      const visible = Object.keys(panels).some(k => panels[k]);
      return {
        tab_active: !!active,
        active_tab: current,
        visible_sections: visibleSections,
        panels,
        active: {visible, tab_active: !!active},
        hash: location.hash,
        breadcrumb: document.getElementById('breadcrumb') ? document.getElementById('breadcrumb').innerText.replace(/\\n+/g, ' ') : ''
      };
    }""")


def appearance_check(page) -> dict:
    return page.evaluate("""() => {
      const cs = (el, pseudo) => el ? getComputedStyle(el, pseudo || null) : null;
      const rect = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height)}; };
      const root = document.documentElement;
      const heading = document.querySelector('#settings-appearance > h2');
      const tabsRow = document.querySelector('.settings-v7-tabs');
      const activeTab = document.querySelector('.settings-v7-tab.active');
      const inactiveTab = document.querySelector('.settings-v7-tab:not(.active)');
      const tiles = Array.from(document.querySelectorAll('[data-theme-tile]')).map(t => {
        const radio = t.querySelector('.settings-v7-radio');
        return {
          theme: t.getAttribute('data-theme-tile'),
          selected: t.classList.contains('is-selected'),
          checked: t.querySelector('input[name="theme"]').checked,
          rect: rect(t),
          border: cs(t).borderTopWidth + ' ' + cs(t).borderTopStyle + ' ' + cs(t).borderTopColor,
          radius: cs(t).borderTopLeftRadius,
          bg: cs(t).backgroundColor,
          preview: t.querySelector('.settings-v7-preview') ? {
            rect: rect(t.querySelector('.settings-v7-preview')),
            bg: cs(t.querySelector('.settings-v7-preview')).backgroundColor,
            border: cs(t.querySelector('.settings-v7-preview')).borderTopWidth + ' ' + cs(t.querySelector('.settings-v7-preview')).borderTopColor
          } : null,
          check: radio ? cs(radio, '::after').content : null,
          radioBg: radio ? cs(radio).backgroundColor : null
        };
      });
      const rows = Array.from(document.querySelectorAll('#settings-appearance .settings-v7-row')).map(r => ({
        label: r.querySelector('.settings-v7-row-label') ? r.querySelector('.settings-v7-row-label').textContent : '',
        rect: rect(r),
        padTop: cs(r).paddingTop,
        padBottom: cs(r).paddingBottom,
        borderBottom: cs(r).borderBottomWidth + ' ' + cs(r).borderBottomColor,
        cols: cs(r).gridTemplateColumns
      }));
      const panel = document.getElementById('appearance');
      const segs = (attr) => Array.from(document.querySelectorAll('[' + attr + ']')).map(b => ({
        value: b.getAttribute(attr),
        active: b.classList.contains('active'),
        checked: b.getAttribute('aria-checked')
      }));
      const switchEl = document.querySelector('.settings-v7-row-motion .switch-track');
      return {
        hash: location.hash,
        breadcrumb: document.getElementById('breadcrumb') ? document.getElementById('breadcrumb').innerText.replace(/\\n+/g, ' ') : '',
        viewVisible: !document.getElementById('view-settings').classList.contains('hidden'),
        heading: heading ? {text: heading.textContent, font: cs(heading).fontSize + ' / ' + cs(heading).fontWeight} : null,
        tabsRow: tabsRow ? {borderBottom: cs(tabsRow).borderBottomWidth + ' ' + cs(tabsRow).borderBottomColor, rect: rect(tabsRow)} : null,
        tabActive: activeTab ? {label: activeTab.textContent, bg: cs(activeTab).backgroundColor, radius: cs(activeTab).borderTopLeftRadius, font: cs(activeTab).fontSize + ' / ' + cs(activeTab).fontWeight, color: cs(activeTab).color, underline: cs(activeTab).borderBottomWidth} : null,
        tabInactive: inactiveTab ? {label: inactiveTab.textContent, bg: cs(inactiveTab).backgroundColor, font: cs(inactiveTab).fontSize + ' / ' + cs(inactiveTab).fontWeight, color: cs(inactiveTab).color} : null,
        panel: panel ? {bg: cs(panel).backgroundColor, border: cs(panel).borderTopWidth + ' ' + cs(panel).borderTopStyle, radius: cs(panel).borderTopLeftRadius, padding: cs(panel).paddingTop + ' ' + cs(panel).paddingLeft} : null,
        tiles,
        rows,
        textSize: segs('data-text-size-choice'),
        density: segs('data-density-choice'),
        reduceMotion: {
          checked: document.getElementById('reduce_motion').checked,
          classOn: root.classList.contains('reduce-motion'),
          switchRect: rect(switchEl),
          switchBg: switchEl ? cs(switchEl).backgroundColor : null
        },
        root: {
          theme: root.getAttribute('data-theme'),
          resolved: root.getAttribute('data-theme-resolved'),
          textSize: root.getAttribute('data-text-size'),
          density: root.getAttribute('data-density'),
          fontPx: cs(root).fontSize,
          reduceMotion: root.classList.contains('reduce-motion'),
          bodyBg: cs(document.body).backgroundColor,
          bodyColor: cs(document.body).color
        },
        overflowPx: Math.max(0, root.scrollWidth - window.innerWidth)
      };
    }""")


def measure_rows(page) -> dict:
    return page.evaluate("""() => {
      const cs = (el) => el ? getComputedStyle(el) : null;
      const m = (sel) => {
        const el = document.querySelector(sel);
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return {h: Math.round(r.height * 100) / 100, padTop: cs(el).paddingTop, padBottom: cs(el).paddingBottom, padLeft: cs(el).paddingLeft, minHeight: cs(el).minHeight};
      };
      return {
        density: document.documentElement.getAttribute('data-density'),
        recent: m('.recent-row'),
        ops: m('.ops-row-v3'),
        project: m('.project-list-row'),
        overflowPx: Math.max(0, document.documentElement.scrollWidth - window.innerWidth)
      };
    }""")


def goto_home(page) -> None:
    page.click('.sidebar .nav-item[data-view="discover"]')
    page.wait_for_selector("#home-workspace", timeout=10000)
    page.wait_for_selector(".recent-row", timeout=10000)
    page.wait_for_timeout(250)


def goto_operations(page) -> None:
    page.click('.sidebar .nav-item[data-view="operations"]:not([data-preset-operation])')
    page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000)
    page.wait_for_selector(".ops-row-v3", timeout=10000)
    page.wait_for_timeout(250)


def goto_projects(page) -> None:
    page.click('.sidebar .nav-item[data-view="projects"]')
    page.wait_for_selector("#view-projects:not(.hidden)", timeout=10000)
    page.wait_for_selector(".project-list-row", timeout=10000)
    page.wait_for_timeout(250)


def density_measurements(page) -> dict:
    goto_home(page)
    home = measure_rows(page)
    goto_operations(page)
    ops = measure_rows(page)
    goto_projects(page)
    projects = measure_rows(page)
    return {
        "density": home["density"],
        "home_h": home["recent"]["h"] if home["recent"] else None,
        "home_pad_top": home["recent"]["padTop"] if home["recent"] else None,
        "home_pad_left": home["recent"]["padLeft"] if home["recent"] else None,
        "operations_h": ops["ops"]["h"] if ops["ops"] else None,
        "operations_pad_top": ops["ops"]["padTop"] if ops["ops"] else None,
        "projects_h": projects["project"]["h"] if projects["project"] else None,
        "projects_pad_top": projects["project"]["padTop"] if projects["project"] else None,
        "projects_pad_left": projects["project"]["padLeft"] if projects["project"] else None,
        "overflow_px": max(home["overflowPx"], ops["overflowPx"], projects["overflowPx"]),
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c7-"))
    workspace = tmp / "workspace"
    proj_dir = workspace / "checkout"
    proj_dir.mkdir(parents=True)
    (proj_dir / "checkout.py").write_text(SOURCE_TEXT, encoding="utf-8")

    os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
    os.environ["CHAOSMIND_ANALYSIS_ROOT"] = str(workspace)

    httpd, svc = create_server(
        db_path=str(tmp / "platform.db"),
        storage_dir=str(tmp / "uploads"),
        host="127.0.0.1",
        port=0,
    )
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    console_errors: list[str] = []
    captures: list[dict] = []
    checks: dict = {}

    try:
        reg = api(base, "POST", "/api/auth/register", {
            "username": DEMO_USER,
            "email": "demo@example.com",
            "display_name": "Jordan Lee",
            "password": DEMO_PASS,
        })
        tok = reg["token"]
        project = api(base, "POST", "/api/projects", {
            "name": "Checkout service",
            "description": "Order calculation, tax rules and validation service.",
            "visibility": "private",
        }, token=tok)
        ex = api(base, "POST", f"/api/projects/{project['id']}/executions", {
            "domain": "software_debugging",
            "operation": "project.diagnostics",
            "request": {"root": str(proj_dir)},
            "idempotency_key": "d03-c7-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{ex['id']}/run", {}, token=tok)
        checks["real_data"] = {
            "project": project["name"],
            "execution_id": ex["id"],
            "operation": "project.diagnostics",
        }

        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="light")
            page = context.new_page()
            page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
            page.on("console", lambda m: console_errors.append(f"console: {m.text}") if m.type == "error" else None)

            page.goto(base + "/", wait_until="networkidle")
            page.fill('#login-form input[name="identifier"]', DEMO_USER)
            page.fill('#login-form input[name="password"]', DEMO_PASS)
            page.click("#login-submit")
            page.wait_for_selector("#home-workspace", timeout=15000)

            # ---------- 1366x768 Appearance (Light / Standard / Comfortable) ----------
            open_settings(page, "appearance")
            page.wait_for_function("() => document.documentElement.getAttribute('data-text-size') === 'standard'", timeout=10000)
            page.wait_for_timeout(250)
            checks["appearance_1366"] = appearance_check(page)
            checks["tabs"] = {}
            initial_tabs = tabs_check(page)
            checks["tabs"]["appearance"] = {
                "visible": initial_tabs["panels"]["appearance"],
                "tab_active": initial_tabs["active_tab"] == "appearance",
                "active_tab": initial_tabs["active_tab"],
                "visible_sections": initial_tabs["visible_sections"],
                "panels": initial_tabs["panels"],
                "hash": initial_tabs["hash"],
                "breadcrumb": initial_tabs["breadcrumb"],
            }
            captures.append(record(page, "appearance-light-1366",
                                   "Settings / Appearance, Light theme, Standard text size, Comfortable density, 1366x768"))

            # ---------- Other five tabs at 1366x768 ----------
            for tab, caption in (
                ("general", "Settings / General: real plan, API keys, members, data and worker settings, 1366x768"),
                ("account", "Settings / Account: real profile and application version, 1366x768"),
                ("security", "Settings / Security: real password and two-factor controls, 1366x768"),
                ("notifications", "Settings / Notifications: honest informational state with link to the real Notifications view, 1366x768"),
                ("shortcuts", "Settings / Shortcuts: real fixed keyboard shortcuts, 1366x768"),
            ):
                open_settings(page, tab)
                info = tabs_check(page)
                checks["tabs"][tab] = {
                    "visible": info["panels"][tab],
                    "tab_active": info["active_tab"] == tab,
                    "active_tab": info["active_tab"],
                    "visible_sections": info["visible_sections"],
                    "panels": info["panels"],
                    "hash": info["hash"],
                    "breadcrumb": info["breadcrumb"],
                }
                captures.append(record(page, f"{tab}-1366", caption))

            # ---------- 1920x1080 Appearance ----------
            open_settings(page, "appearance")
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.wait_for_timeout(300)
            checks["appearance_1920"] = appearance_check(page)
            captures.append(record(page, "appearance-light-1920",
                                   "Settings / Appearance, Light theme, Standard text size, Comfortable density, 1920x1080"))

            # ---------- 1366x768 Dark theme ----------
            page.set_viewport_size({"width": 1366, "height": 768})
            page.wait_for_timeout(250)
            page.click('[data-theme-tile="dark"]')
            page.wait_for_function("() => document.documentElement.getAttribute('data-theme') === 'dark'", timeout=10000)
            page.wait_for_timeout(4300)
            dark_appearance = appearance_check(page)
            checks["theme"] = {
                "applied": dark_appearance["root"]["theme"],
                "resolved": dark_appearance["root"]["resolved"],
                "body_bg": dark_appearance["root"]["bodyBg"],
                "selected_tile": next((t["theme"] for t in dark_appearance["tiles"] if t["selected"]), None),
                "selected_border": next((t["border"] for t in dark_appearance["tiles"] if t["selected"]), None),
                "check_mark": next((t["check"] for t in dark_appearance["tiles"] if t["selected"]), None),
                "server_theme": api(base, "GET", "/api/settings", token=tok)["preferences"].get("theme"),
            }
            checks["appearance_dark_1366"] = dark_appearance
            captures.append(record(page, "appearance-dark-1366",
                                   "Settings / Appearance with the real Dark theme selected, 1366x768"))

            # ---------- 1366x768 Large text size ----------
            page.click('[data-text-size-choice="large"]')
            page.wait_for_function("() => document.documentElement.getAttribute('data-text-size') === 'large'", timeout=10000)
            page.wait_for_timeout(4300)
            large_appearance = appearance_check(page)
            checks["text_size"] = {
                "standard_root_px": checks["appearance_1366"]["root"]["fontPx"],
                "large_root_px": large_appearance["root"]["fontPx"],
                "large_active": next((s["active"] for s in large_appearance["textSize"] if s["value"] == "large"), False),
                "server_text_size": api(base, "GET", "/api/settings", token=tok)["preferences"].get("text_size"),
            }
            checks["appearance_text_large_1366"] = large_appearance
            captures.append(record(page, "appearance-text-large-1366",
                                   "Settings / Appearance with Large text size applied (root 18px), 1366x768"))

            # Small text size works too, then return to Standard for density measurements.
            page.click('[data-text-size-choice="small"]')
            page.wait_for_function("() => document.documentElement.getAttribute('data-text-size') === 'small'", timeout=10000)
            small_px = page.evaluate("() => getComputedStyle(document.documentElement).fontSize")
            checks["text_size"]["small_root_px"] = small_px
            page.click('[data-text-size-choice="standard"]')
            page.wait_for_function("() => document.documentElement.getAttribute('data-text-size') === 'standard'", timeout=10000)
            page.click('[data-theme-tile="light"]')
            page.wait_for_function("() => document.documentElement.getAttribute('data-theme') === 'light'", timeout=10000)
            page.wait_for_timeout(400)

            # ---------- Density: measure Home, Operations and Projects in Comfortable ----------
            comfortable = density_measurements(page)
            open_settings(page, "appearance")
            page.click('[data-density-choice="compact"]')
            page.wait_for_function("() => document.documentElement.getAttribute('data-density') === 'compact'", timeout=10000)
            page.wait_for_timeout(400)
            compact = density_measurements(page)
            checks["density"] = {
                "comfortable_density": comfortable["density"],
                "compact_density": compact["density"],
                "home_comfortable_h": comfortable["home_h"],
                "home_compact_h": compact["home_h"],
                "home_pad_top_comfortable": comfortable["home_pad_top"],
                "home_pad_top_compact": compact["home_pad_top"],
                "operations_comfortable_h": comfortable["operations_h"],
                "operations_compact_h": compact["operations_h"],
                "operations_pad_top_comfortable": comfortable["operations_pad_top"],
                "operations_pad_top_compact": compact["operations_pad_top"],
                "projects_comfortable_h": comfortable["projects_h"],
                "projects_compact_h": compact["projects_h"],
                "projects_pad_top_comfortable": comfortable["projects_pad_top"],
                "projects_pad_top_compact": compact["projects_pad_top"],
                "overflow_px": max(comfortable["overflow_px"], compact["overflow_px"]),
                "server_density": api(base, "GET", "/api/settings", token=tok)["preferences"].get("density"),
            }

            # ---------- Reduce motion: on, off, then back on for persistence ----------
            open_settings(page, "appearance")
            page.click(".settings-v7-row-motion .switch")
            page.wait_for_function("() => document.documentElement.classList.contains('reduce-motion')", timeout=10000)
            page.wait_for_timeout(350)
            on_state = page.evaluate("""() => ({
              class_on: document.documentElement.classList.contains('reduce-motion'),
              checked: document.getElementById('reduce_motion').checked,
              server_reduce_motion: null
            })""")
            page.click(".settings-v7-row-motion .switch")
            page.wait_for_function("() => !document.documentElement.classList.contains('reduce-motion')", timeout=10000)
            page.wait_for_timeout(350)
            off_state = page.evaluate("""() => ({
              class_on: document.documentElement.classList.contains('reduce-motion'),
              checked: document.getElementById('reduce_motion').checked
            })""")
            page.click(".settings-v7-row-motion .switch")
            page.wait_for_function("() => document.documentElement.classList.contains('reduce-motion')", timeout=10000)
            page.wait_for_timeout(350)
            checks["reduce_motion"] = {
                "class_on": on_state["class_on"],
                "checked_on": on_state["checked"],
                "class_off": off_state["class_on"],
                "checked_off": off_state["checked"],
                "on_again": page.evaluate("() => document.documentElement.classList.contains('reduce-motion')"),
                "server_reduce_motion": api(base, "GET", "/api/settings", token=tok)["preferences"].get("reduce_motion"),
            }

            # ---------- Set Dark + Large + Compact + Reduce motion, reload, confirm all four survive ----------
            page.click('[data-theme-tile="dark"]')
            page.wait_for_function("() => document.documentElement.getAttribute('data-theme') === 'dark'", timeout=10000)
            page.click('[data-text-size-choice="large"]')
            page.wait_for_function("() => document.documentElement.getAttribute('data-text-size') === 'large'", timeout=10000)
            page.wait_for_timeout(600)
            pre_reload = page.evaluate("() => ({url: location.href})")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
            page.wait_for_selector(".settings-v7-tabs", timeout=10000)
            page.wait_for_function(
                "() => document.documentElement.getAttribute('data-text-size') === 'large' && document.documentElement.getAttribute('data-density') === 'compact' && document.documentElement.getAttribute('data-theme') === 'dark' && document.documentElement.classList.contains('reduce-motion')",
                timeout=15000,
            )
            page.wait_for_timeout(350)
            after = appearance_check(page)
            server_prefs = api(base, "GET", "/api/settings", token=tok)["preferences"]
            checks["reload_persistence"] = {
                "url_before": pre_reload["url"],
                "url_after": page.url,
                "theme": after["root"]["theme"],
                "resolved_theme": after["root"]["resolved"],
                "text_size": after["root"]["textSize"],
                "root_font_px": after["root"]["fontPx"],
                "density": after["root"]["density"],
                "reduce_motion_class": after["root"]["reduceMotion"],
                "reduce_motion_checked": after["reduceMotion"]["checked"],
                "selected_tile": next((t["theme"] for t in after["tiles"] if t["selected"]), None),
                "active_text_size": next((s["value"] for s in after["textSize"] if s["active"]), None),
                "active_density": next((s["value"] for s in after["density"] if s["active"]), None),
                "active_tab": after["tabActive"]["label"] if after["tabActive"] else None,
                "overflow_px": after["overflowPx"],
                "server_preferences": {
                    "theme": server_prefs.get("theme"),
                    "text_size": server_prefs.get("text_size"),
                    "density": server_prefs.get("density"),
                    "reduce_motion": server_prefs.get("reduce_motion"),
                },
            }

            context.close()
            browser.close()
    finally:
        for fn in (httpd.shutdown, httpd.server_close, svc.close):
            try:
                fn()
            except Exception:
                pass
        thread.join(timeout=5)

    meta = {
        "round": 192,
        "cycle": "DESIGN-03 Cycle 7",
        "mission": "INQORIS DESIGN-03",
        "console_errors": len(console_errors),
        "console_error_messages": console_errors,
        "checks": checks,
        "screenshots": captures,
    }
    (OUT_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("CHECKS=" + json.dumps(checks))
    print(f"CONSOLE_ERRORS={len(console_errors)}")
    for err in console_errors:
        print("ERR:", err)
    return 1 if console_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
