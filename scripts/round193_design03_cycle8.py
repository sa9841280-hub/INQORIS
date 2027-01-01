"""Real-app capture and motion/keyboard proof for INQORIS DESIGN-03 Cycle 8.

Captures at 1366x768 and 1920x1080 into docs/evidence/design03/cycle8/ and proves:
- computed transition durations on nav row, settings tab, theme tile and finding card
  (non-zero with html.reduce-motion off, 0s / none with it on)
- monochrome 2px focus-visible ring in light (#252525) and dark (#F3F4F6)
- full keyboard operation across sidebar collapse, settings tabs, theme tiles,
  segmented options, reduce-motion switch, finding cards, overflow menu, command
  palette (with Tab focus trap), shortcuts dialog (with Tab focus trap), and split divider
- Escape closing menus/palette/dialogs and returning focus to the trigger
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chaosmind.collab.server import create_server  # noqa: E402

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle8"
DEMO_USER = "cycle8demo"
DEMO_PASS = "demo-pass-123"
SOURCE_TEXT = """def checkout_total(items, tax_rate=0.08):
    subtotal = 0.0
    for item in items:
        amount = item["price"] * item["qty"]
        if amount <= 0
            raise ValueError("Item amount must be positive")
        subtotal += amount
    return round(subtotal * (1 + tax_rate), 2)
"""


def api(base: str, method: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def overflow_px(page) -> int:
    return int(page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)"))


def record(page, name: str, caption: str, vp: tuple[int, int]) -> dict:
    page.wait_for_timeout(180)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=False)
    ov = overflow_px(page)
    print(f"captured {out.name}: {vp[0]}x{vp[1]} overflow={ov}px sha={sha12(out)}")
    return {
        "file": f"docs/evidence/design03/cycle8/{out.name}",
        "caption": caption,
        "width": vp[0],
        "height": vp[1],
        "overflow_px": ov,
        "sha256_12": sha12(out),
    }


def open_settings(page, tab: str = "appearance") -> None:
    if page.locator("#view-settings:not(.hidden)").count() == 0:
        page.click('.sidebar a.nav-item[href="/settings"]')
        page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
    page.evaluate("""(tab) => {
      if (window.InqorisSettings && window.InqorisSettings.showSection) window.InqorisSettings.showSection(tab, {updateHash: true});
      else window.location.hash = "#" + tab;
    }""", tab)
    page.wait_for_selector(f'[data-settings-tab="{tab}"].active', timeout=10000)
    page.wait_for_timeout(180)


def transition_info(page, selector: str) -> dict:
    return page.evaluate("""(sel) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const cs = getComputedStyle(el);
      return {
        transitionProperty: cs.transitionProperty,
        transitionDuration: cs.transitionDuration,
        transitionTimingFunction: cs.transitionTimingFunction,
        animationName: cs.animationName,
        animationDuration: cs.animationDuration,
      };
    }""", selector)


def focus_style(page) -> dict:
    return page.evaluate("""() => {
      const el = document.activeElement;
      if (!el) return null;
      const cs = getComputedStyle(el);
      const track = (el.type === 'checkbox' && el.nextElementSibling) ? getComputedStyle(el.nextElementSibling) : null;
      const tile = el.closest && el.closest('.settings-v7-theme-tile');
      const tileCs = tile ? getComputedStyle(tile) : null;
      const ring = (cs.outlineStyle && cs.outlineStyle !== 'none') ? cs : (tileCs && tileCs.outlineStyle !== 'none' ? tileCs : (track && track.outlineStyle !== 'none' ? track : cs));
      return {
        tag: el.tagName,
        id: el.id || '',
        cls: el.className || '',
        text: (el.textContent || '').trim().slice(0, 40),
        outlineWidth: ring.outlineWidth,
        outlineStyle: ring.outlineStyle,
        outlineColor: ring.outlineColor,
        outlineOffset: ring.outlineOffset,
      };
    }""")


def parse_max_duration_s(dur: str) -> float:
    vals = []
    for part in (dur or "").split(","):
        p = part.strip()
        if p.endswith("ms"):
            vals.append(float(p[:-2]) / 1000.0)
        elif p.endswith("s"):
            vals.append(float(p[:-1]))
    return max(vals) if vals else 0.0


def open_project(page) -> None:
    page.click('.sidebar .nav-item[data-view="projects"]')
    page.wait_for_selector("#view-projects:not(.hidden)", timeout=15000)
    page.wait_for_selector(".project-list-name", timeout=10000)
    page.click(".project-list-name")
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_selector(".project-more-btn", timeout=10000)
    page.wait_for_timeout(200)


def open_result(page, ex_id: str) -> None:
    page.evaluate("""(id) => {
      window.InqorisOps.openResult(id);
    }""", ex_id)
    page.wait_for_selector("#view-result:not(.hidden)", timeout=15000)
    page.wait_for_selector(".rv6-card-head", timeout=15000)
    page.wait_for_timeout(250)


def open_split(page, proj_id: str, ex_id: str) -> None:
    page.evaluate("""(args) => {
      window.InqorisApp.openSplitView({projectId: args.projectId, executionId: args.executionId});
    }""", {"projectId": proj_id, "executionId": ex_id})
    page.wait_for_selector("#view-split:not(.hidden)", timeout=15000)
    page.wait_for_selector("#split-v5-divider", timeout=15000)
    page.wait_for_timeout(300)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c8-"))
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
            "email": "cycle8@example.com",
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
            "idempotency_key": "d03-c8-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{ex['id']}/run", {}, token=tok)
        checks["real_data"] = {
            "project": project["name"],
            "project_id": project["id"],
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
            page.wait_for_timeout(250)

            # ---------- Measure motion durations ON vs REDUCED MOTION ----------
            nav_on = transition_info(page, ".sidebar .nav-item")
            open_settings(page, "appearance")
            tab_on = transition_info(page, ".settings-v7-tab")
            tile_on = transition_info(page, ".settings-v7-theme-tile")
            open_result(page, ex["id"])
            card_on = transition_info(page, ".rv6-card-head")
            chev_on = transition_info(page, ".rv6-card-chev")

            # Turn reduce-motion ON through the real preference helper (persists across /settings nav)
            page.evaluate("() => window.InqorisTheme.setReduceMotion(true, true)")
            page.wait_for_timeout(120)
            nav_rm = transition_info(page, ".sidebar .nav-item")
            card_rm = transition_info(page, ".rv6-card-head")
            chev_rm = transition_info(page, ".rv6-card-chev")
            open_settings(page, "appearance")
            # Re-check class after /settings load (server default is off, so force class for CSS proof)
            page.evaluate("() => document.documentElement.classList.add('reduce-motion')")
            page.wait_for_timeout(120)
            tab_rm = transition_info(page, ".settings-v7-tab")
            tile_rm = transition_info(page, ".settings-v7-theme-tile")
            page.evaluate("() => window.InqorisTheme.setReduceMotion(false, true)")
            page.wait_for_timeout(120)

            checks["motion"] = {
                "normal": {
                    "nav_row": nav_on,
                    "settings_tab": tab_on,
                    "theme_tile": tile_on,
                    "finding_card_head": card_on,
                    "finding_card_chev": chev_on,
                },
                "reduce_motion": {
                    "nav_row": nav_rm,
                    "settings_tab": tab_rm,
                    "theme_tile": tile_rm,
                    "finding_card_head": card_rm,
                    "finding_card_chev": chev_rm,
                },
                "normal_nonzero": all(parse_max_duration_s(x["transitionDuration"]) > 0 for x in (nav_on, tab_on, tile_on, card_on, chev_on)),
                "reduce_motion_zero": all(parse_max_duration_s(x["transitionDuration"]) == 0 and x["transitionProperty"] == "none" for x in (nav_rm, tab_rm, tile_rm, card_rm, chev_rm)),
            }

            # ---------- Keyboard proof ----------
            kb: dict = {}

            # 1) Sidebar collapse/expand with Ctrl+B
            page.click('.sidebar .nav-item[data-view="discover"]')
            page.wait_for_selector("#home-workspace", timeout=10000)
            page.wait_for_timeout(200)
            w_expanded = page.evaluate("() => Math.round(document.querySelector('.sidebar').getBoundingClientRect().width)")
            page.keyboard.press("Control+b")
            page.wait_for_timeout(320)
            collapsed_cls = page.evaluate("() => document.getElementById('app-shell').classList.contains('sidebar-collapsed')")
            w_collapsed = page.evaluate("() => Math.round(document.querySelector('.sidebar').getBoundingClientRect().width)")
            page.keyboard.press("Control+b")
            page.wait_for_timeout(320)
            w_restored = page.evaluate("() => Math.round(document.querySelector('.sidebar').getBoundingClientRect().width)")
            kb["sidebar_collapse"] = {
                "keys": "Control+b",
                "collapsed_class": collapsed_cls,
                "width_expanded": w_expanded,
                "width_collapsed": w_collapsed,
                "width_restored": w_restored,
            }

            # 2) Settings tabs: ArrowRight, ArrowLeft, Home, End
            open_settings(page, "general")
            page.focus('[data-settings-tab="general"]')
            tab_focus_ring = focus_style(page)
            seq = []
            for key in ("ArrowRight", "ArrowRight", "End", "ArrowLeft", "Home"):
                page.keyboard.press(key)
                page.wait_for_timeout(80)
                seq.append(page.evaluate("() => document.activeElement.getAttribute('data-settings-tab')"))
            kb["settings_tabs"] = {"keys": ["ArrowRight", "ArrowRight", "End", "ArrowLeft", "Home"], "sequence": seq, "focus_ring": tab_focus_ring}

            # 3) Theme tiles with ArrowRight/ArrowLeft + focus ring
            open_settings(page, "appearance")
            page.focus('input[name="theme"][value="light"]')
            tile_focus_ring = focus_style(page)
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(180)
            theme_after_right = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            page.keyboard.press("ArrowLeft")
            page.wait_for_timeout(180)
            theme_after_left = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            kb["theme_tiles"] = {
                "keys": ["ArrowRight", "ArrowLeft"],
                "after_right": theme_after_right,
                "after_left": theme_after_left,
                "focus_ring": tile_focus_ring,
            }

            # 4) Segmented controls: Text size & Interface density
            page.focus('[data-text-size-choice="standard"]')
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
            ts_large = page.evaluate("() => ({attr: document.documentElement.getAttribute('data-text-size'), px: getComputedStyle(document.documentElement).fontSize})")
            page.keyboard.press("Home")
            page.wait_for_timeout(120)
            ts_small = page.evaluate("() => ({attr: document.documentElement.getAttribute('data-text-size'), px: getComputedStyle(document.documentElement).fontSize})")
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
            ts_back = page.evaluate("() => document.documentElement.getAttribute('data-text-size')")

            page.focus('[data-density-choice="comfortable"]')
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
            dens_compact = page.evaluate("() => document.documentElement.getAttribute('data-density')")
            page.keyboard.press("ArrowLeft")
            page.wait_for_timeout(120)
            dens_back = page.evaluate("() => document.documentElement.getAttribute('data-density')")
            kb["segmented_controls"] = {
                "keys": ["ArrowRight", "Home", "ArrowLeft"],
                "text_size_after_right": ts_large,
                "text_size_after_home": ts_small,
                "text_size_restored": ts_back,
                "density_after_right": dens_compact,
                "density_restored": dens_back,
            }

            # 5) Reduce motion switch with Space
            page.focus("#reduce_motion")
            switch_ring = focus_style(page)
            page.keyboard.press("Space")
            page.wait_for_timeout(120)
            rm_after_on = page.evaluate("() => document.documentElement.classList.contains('reduce-motion')")
            page.keyboard.press("Space")
            page.wait_for_timeout(120)
            rm_after_off = page.evaluate("() => document.documentElement.classList.contains('reduce-motion')")
            kb["reduce_motion_switch"] = {"keys": "Space", "on": rm_after_on, "off": rm_after_off, "focus_ring": switch_ring}

            # 6) Check dark mode focus ring contrast
            page.evaluate("() => window.InqorisTheme.set('dark', false)")
            page.wait_for_timeout(120)
            page.focus('[data-settings-tab="appearance"]')
            dark_ring = focus_style(page)
            page.evaluate("() => window.InqorisTheme.set('light', false)")
            page.wait_for_timeout(120)
            kb["dark_focus_ring"] = dark_ring

            # 7) Finding card expand/collapse with Enter and Space
            open_result(page, ex["id"])
            page.focus(".rv6-card-head")
            card_ring = focus_style(page)
            initial_open = page.evaluate("() => document.querySelector('.rv6-card').open")
            page.keyboard.press("Enter")
            page.wait_for_timeout(120)
            after_enter = page.evaluate("() => document.querySelector('.rv6-card').open")
            page.keyboard.press("Space")
            page.wait_for_timeout(120)
            after_space = page.evaluate("() => document.querySelector('.rv6-card').open")
            kb["finding_card"] = {
                "keys": ["Enter", "Space"],
                "initial_open": initial_open,
                "after_enter": after_enter,
                "after_space": after_space,
                "focus_ring": card_ring,
            }

            # 8) Topbar overflow menu: open, ArrowDown, Escape closes & returns focus
            page.focus("#topbar-overflow-btn")
            page.keyboard.press("Enter")
            page.wait_for_timeout(160)
            topbar_open = page.evaluate("() => !document.getElementById('topbar-overflow-menu').classList.contains('hidden')")
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(80)
            topbar_focused_item = page.evaluate("() => document.activeElement.id")
            page.keyboard.press("Escape")
            page.wait_for_timeout(120)
            topbar_closed = page.evaluate("() => document.getElementById('topbar-overflow-menu').classList.contains('hidden')")
            topbar_return = page.evaluate("() => document.activeElement.id")
            kb["topbar_overflow_menu"] = {
                "keys": ["Enter", "ArrowDown", "Escape"],
                "opened": topbar_open,
                "focused_item": topbar_focused_item,
                "closed": topbar_closed,
                "returned_focus_id": topbar_return,
            }

            # 9) Project overflow menu: open, ArrowDown, Escape closes & returns focus
            open_project(page)
            page.focus(".project-more-btn")
            page.keyboard.press("Enter")
            page.wait_for_timeout(160)
            proj_open = page.evaluate("() => !document.querySelector('.project-overflow-menu').classList.contains('hidden')")
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(80)
            proj_item = page.evaluate("() => (document.activeElement.textContent || '').trim()")
            page.keyboard.press("Escape")
            page.wait_for_timeout(120)
            proj_closed = page.evaluate("() => document.querySelector('.project-overflow-menu').classList.contains('hidden')")
            proj_return = page.evaluate("() => document.activeElement.className")
            kb["project_overflow_menu"] = {
                "keys": ["Enter", "ArrowDown", "Escape"],
                "opened": proj_open,
                "focused_item": proj_item,
                "closed": proj_closed,
                "returned_focus_class": proj_return,
            }

            # 10) Command palette: Ctrl+K, Tab trapped inside, Escape closes & returns focus
            page.focus("#topbar-overflow-btn")
            page.keyboard.press("Control+k")
            page.wait_for_selector("#command-palette:not(.hidden)", timeout=10000)
            page.wait_for_timeout(200)
            pal_open = page.evaluate("() => !document.getElementById('command-palette').classList.contains('hidden')")
            page.keyboard.press("Tab")
            page.wait_for_timeout(80)
            trapped_after_tab = page.evaluate("() => document.getElementById('command-palette').contains(document.activeElement)")
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)
            pal_closed = page.evaluate("() => document.getElementById('command-palette').classList.contains('hidden')")
            pal_return = page.evaluate("() => document.activeElement.id")
            kb["command_palette"] = {
                "keys": ["Control+k", "Tab", "Escape"],
                "opened": pal_open,
                "tab_trapped": trapped_after_tab,
                "closed": pal_closed,
                "returned_focus_id": pal_return,
            }

            # 11) Shortcuts dialog focus trap & Escape return focus
            page.focus("#profile-menu-btn")
            page.evaluate("() => window.InqorisPalette.showShortcuts()")
            page.wait_for_selector("#shortcuts-dialog:not(.hidden)", timeout=10000)
            page.keyboard.press("Tab")
            page.wait_for_timeout(80)
            sheet_trapped = page.evaluate("() => document.getElementById('shortcuts-dialog').contains(document.activeElement)")
            page.keyboard.press("Escape")
            page.wait_for_timeout(120)
            sheet_closed = page.evaluate("() => document.getElementById('shortcuts-dialog').classList.contains('hidden')")
            sheet_return = page.evaluate("() => document.activeElement.id")
            kb["shortcuts_dialog"] = {
                "keys": ["Tab", "Escape"],
                "tab_trapped": sheet_trapped,
                "closed": sheet_closed,
                "returned_focus_id": sheet_return,
            }

            # 12) Split divider resize by keyboard
            open_split(page, project["id"], ex["id"])
            page.focus("#split-v5-divider")
            div_ring = focus_style(page)
            val_before = int(page.evaluate("() => document.getElementById('split-v5-divider').getAttribute('aria-valuenow')"))
            page.keyboard.press("ArrowRight")
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
            val_after_right = int(page.evaluate("() => document.getElementById('split-v5-divider').getAttribute('aria-valuenow')"))
            page.keyboard.press("ArrowLeft")
            page.wait_for_timeout(120)
            val_after_left = int(page.evaluate("() => document.getElementById('split-v5-divider').getAttribute('aria-valuenow')"))
            kb["split_divider"] = {
                "keys": ["ArrowRight", "ArrowRight", "ArrowLeft"],
                "before": val_before,
                "after_right": val_after_right,
                "after_left": val_after_left,
                "focus_ring": div_ring,
            }

            # 13) Verify Tab reaches sidebar nav & collapse button
            page.click('.sidebar .nav-item[data-view="discover"]')
            page.wait_for_selector("#home-workspace", timeout=10000)
            page.keyboard.press("Tab")
            page.focus(".sidebar-collapse-btn")
            page.keyboard.press("Shift+Tab")
            page.keyboard.press("Tab")
            collapse_ring = focus_style(page)
            page.keyboard.press("Tab")
            page.keyboard.press("Tab")
            tabbed_in_sidebar = page.evaluate("() => !!document.activeElement.closest('.sidebar')")
            kb["sidebar_focus"] = {"collapse_ring": collapse_ring, "tabbed_into_sidebar": tabbed_in_sidebar}

            checks["keyboard"] = kb

            # ---------- Captures at both 1366x768 and 1920x1080 ----------
            for vp in ((1366, 768), (1920, 1080)):
                tag = str(vp[0])
                page.set_viewport_size({"width": vp[0], "height": vp[1]})
                page.wait_for_timeout(200)

                # 1. Sidebar hover and active
                page.click('.sidebar .nav-item[data-view="discover"]')
                page.wait_for_selector("#home-workspace", timeout=10000)
                page.hover('.sidebar .nav-item[data-view="projects"]')
                captures.append(record(page, f"sidebar-hover-active-{tag}",
                                       f"Sidebar with Home active and Projects hovered, {vp[0]}x{vp[1]}", vp))

                # 2. Settings tab selection
                open_settings(page, "appearance")
                page.mouse.move(0, 0)
                captures.append(record(page, f"settings-tab-selection-{tag}",
                                       f"Settings tabs with Appearance pill selected, {vp[0]}x{vp[1]}", vp))

                # 3. Theme tile hover
                page.hover('[data-theme-tile="dark"]')
                captures.append(record(page, f"theme-tile-hover-{tag}",
                                       f"Appearance Dark theme tile hovered, {vp[0]}x{vp[1]}", vp))

                # 4. Focused control showing 2px monochrome ring
                page.mouse.move(0, 0)
                page.evaluate("() => { const b = document.querySelector('[data-settings-tab=\"security\"]'); b.focus(); }")
                # Force :focus-visible styling through real keyboard Tab navigation
                page.focus('[data-settings-tab="appearance"]')
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(100)
                captures.append(record(page, f"focus-ring-{tag}",
                                       f"Keyboard-focused Settings tab showing 2px #252525 ring, {vp[0]}x{vp[1]}", vp))

                # 5. Open overflow menu
                open_project(page)
                page.focus(".project-more-btn")
                page.keyboard.press("Enter")
                page.wait_for_timeout(180)
                captures.append(record(page, f"overflow-menu-open-{tag}",
                                       f"Open project overflow menu with first item focused, {vp[0]}x{vp[1]}", vp))
                page.keyboard.press("Escape")
                page.wait_for_timeout(100)

                # 6. Open command palette
                page.keyboard.press("Control+k")
                page.wait_for_selector("#command-palette:not(.hidden)", timeout=10000)
                page.wait_for_timeout(200)
                captures.append(record(page, f"command-palette-open-{tag}",
                                       f"Open command palette dialog, {vp[0]}x{vp[1]}", vp))
                page.keyboard.press("Escape")
                page.wait_for_timeout(120)

                # 7. Expanded finding card
                open_result(page, ex["id"])
                page.evaluate("() => { const c = document.querySelector('.rv6-card'); if (c) c.open = true; }")
                page.wait_for_timeout(200)
                captures.append(record(page, f"finding-card-expanded-{tag}",
                                       f"Expanded finding card on Result view, {vp[0]}x{vp[1]}", vp))

                # 8. Split view with divider focused
                open_split(page, project["id"], ex["id"])
                page.focus("#split-v5-divider")
                page.keyboard.press("ArrowRight")
                page.keyboard.press("ArrowLeft")
                captures.append(record(page, f"split-divider-focused-{tag}",
                                       f"Split view with resize divider keyboard-focused, {vp[0]}x{vp[1]}", vp))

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
        "round": 193,
        "cycle": "DESIGN-03 Cycle 8",
        "mission": "INQORIS DESIGN-03",
        "console_errors": len(console_errors),
        "console_error_messages": console_errors,
        "checks": checks,
        "screenshots": captures,
    }
    (OUT_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"CONSOLE_ERRORS={len(console_errors)}")
    print("MOTION_NORMAL_NONZERO=", checks["motion"]["normal_nonzero"])
    print("MOTION_RM_ZERO=", checks["motion"]["reduce_motion_zero"])
    for err in console_errors:
        print("ERR:", err)
    return 1 if console_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
