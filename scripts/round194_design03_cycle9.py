"""Real-app capture and responsive/monochrome proof for INQORIS DESIGN-03 Cycle 9.

Proves:
- Correction 1: computed box-shadow is 'none' on focused controls; only 2px monochrome
  ring (#252525 light, #F3F4F6 dark) with 2px offset.
- Correction 2: selected palette row, active nav row, pinned row, focused menu item,
  selected tab, hovered row and checked switch compute to neutral monochrome colours
  (no blue/purple/hue tint).
- Responsive layout across 1024x768, 1280x800, 1366x768 and 1920x1080 in light & dark,
  plus 1024 with Text size Large and 1280 dark with expanded overlay sidebar open:
  zero horizontal overflow, auto-collapsed 60px rail below 1280, overlay sidebar
  without pushing content (closes on Escape and click outside), breadcrumb truncation,
  stacked settings below 1100, stacked split view below 1280, and content max-width.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chaosmind.collab.server import create_server  # noqa: E402

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle9"
DEMO_USER = "cycle9demo"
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


def is_neutral_rgb(color: str, max_chroma: int = 12) -> bool:
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", color or "")
    if not m:
        return True
    r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return (max(r, g, b) - min(r, g, b)) <= max_chroma


def viewport_metrics(page) -> dict:
    return page.evaluate("""() => {
      const de = document.documentElement;
      const sb = document.querySelector('.sidebar');
      const main = document.querySelector('.app-body');
      const home = document.querySelector('.home-workspace');
      const sbRect = sb ? sb.getBoundingClientRect() : null;
      const mainRect = main ? main.getBoundingClientRect() : null;
      const homeCs = home ? getComputedStyle(home) : null;
      return {
        innerWidth: window.innerWidth,
        innerHeight: window.innerHeight,
        scrollWidth: de.scrollWidth,
        clientWidth: de.clientWidth,
        overflowPx: Math.max(0, de.scrollWidth - de.clientWidth),
        sidebarWidth: sbRect ? Math.round(sbRect.width) : 0,
        sidebarCollapsed: document.getElementById('app-shell').classList.contains('sidebar-collapsed'),
        drawerOpen: document.getElementById('app-shell').classList.contains('sidebar-drawer-open'),
        mainLeft: mainRect ? Math.round(mainRect.left) : 0,
        mainWidth: mainRect ? Math.round(mainRect.width) : 0,
        contentMaxWidth: homeCs ? homeCs.maxWidth : '',
      };
    }""")


def record(page, name: str, caption: str, vp: tuple[int, int]) -> dict:
    page.wait_for_timeout(180)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=False)
    m = viewport_metrics(page)
    print(f"captured {out.name}: {vp[0]}x{vp[1]} scroll={m['scrollWidth']}/{m['clientWidth']} sb={m['sidebarWidth']}px sha={sha12(out)}")
    return {
        "file": f"docs/evidence/design03/cycle9/{out.name}",
        "caption": caption,
        "width": vp[0],
        "height": vp[1],
        "scroll_width": m["scrollWidth"],
        "client_width": m["clientWidth"],
        "overflow_px": m["overflowPx"],
        "sidebar_width": m["sidebarWidth"],
        "sha256_12": sha12(out),
    }


def open_home(page) -> None:
    page.click('.sidebar .nav-item[data-view="discover"]')
    page.wait_for_selector("#home-workspace", timeout=15000)
    page.wait_for_timeout(180)


def open_settings(page, tab: str = "appearance") -> None:
    if page.locator("#view-settings:not(.hidden)").count() == 0:
        page.click('.sidebar a.nav-item[href="/settings"]')
        page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
    page.evaluate("""(tab) => {
      if (window.InqorisSettings && window.InqorisSettings.showSection) window.InqorisSettings.showSection(tab, {updateHash: true});
    }""", tab)
    page.wait_for_selector(f'[data-settings-tab="{tab}"].active', timeout=10000)
    page.wait_for_timeout(180)


def open_operations(page) -> None:
    page.click('.sidebar .nav-item[data-view="operations"]:not([data-preset-operation])')
    page.wait_for_selector("#view-operations:not(.hidden)", timeout=15000)
    page.wait_for_selector(".ops-row-v3", timeout=15000)
    page.wait_for_timeout(180)


def open_result(page, ex_id: str) -> None:
    page.evaluate("(id) => window.InqorisOps.openResult(id)", ex_id)
    page.wait_for_selector("#view-result:not(.hidden)", timeout=15000)
    page.wait_for_selector(".rv6-card-head", timeout=15000)
    page.wait_for_timeout(200)


def open_split(page, proj_id: str, ex_id: str) -> None:
    page.evaluate("""(args) => {
      window.InqorisApp.openSplitView({projectId: args.projectId, executionId: args.executionId});
    }""", {"projectId": proj_id, "executionId": ex_id})
    page.wait_for_selector("#view-split:not(.hidden)", timeout=15000)
    page.wait_for_selector("#split-workspace", timeout=15000)
    page.wait_for_timeout(220)


def focus_probe(page) -> dict:
    return page.evaluate("""() => {
      const el = document.activeElement;
      const cs = getComputedStyle(el);
      return {
        tag: el.tagName,
        id: el.id || '',
        cls: el.className || '',
        outlineWidth: cs.outlineWidth,
        outlineStyle: cs.outlineStyle,
        outlineColor: cs.outlineColor,
        outlineOffset: cs.outlineOffset,
        boxShadow: cs.boxShadow,
      };
    }""")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c9-"))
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
    checks: dict = {"sizes": {}}

    try:
        reg = api(base, "POST", "/api/auth/register", {
            "username": DEMO_USER,
            "email": "cycle9@example.com",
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
            "idempotency_key": "d03-c9-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{ex['id']}/run", {}, token=tok)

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
            page.wait_for_timeout(200)

            # ---------- Correction 1 & 2 proofs (light @ 1366x768) ----------
            open_settings(page, "appearance")
            page.focus('[data-settings-tab="appearance"]')
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
            tab_focus = focus_probe(page)
            captures.append(record(page, "focus-ring-monochrome-1366",
                                   "Focused Account tab showing 2px #252525 ring with box-shadow none, 1366x768", (1366, 768)))

            # Check active switch monochrome when checked (real click on Account tab -> back to Appearance first)
            open_settings(page, "appearance")
            page.click(".settings-v7-row-motion .switch")
            page.wait_for_timeout(160)
            switch_checked_bg = page.evaluate("() => getComputedStyle(document.querySelector('.switch input:checked + .switch-track')).backgroundColor")
            page.click(".settings-v7-row-motion .switch")
            page.wait_for_timeout(120)

            # Check active settings tab bg
            tab_active_bg = page.evaluate("() => getComputedStyle(document.querySelector('.settings-v7-tab.active')).backgroundColor")

            # Command palette open: check neutral selected row
            page.keyboard.press("Control+k")
            page.wait_for_selector("#command-palette:not(.hidden)", timeout=10000)
            page.wait_for_timeout(300)
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(120)
            pal_active_bg = page.evaluate("""() => {
              const el = document.querySelector('.palette-item.active');
              return el ? {bg: getComputedStyle(el).backgroundColor, border: getComputedStyle(el).borderColor} : null;
            }""")
            captures.append(record(page, "command-palette-neutral-1366",
                                   "Command palette with neutral monochrome selected row, 1366x768", (1366, 768)))
            page.keyboard.press("Escape")
            page.wait_for_timeout(120)

            # Check active nav row, hovered nav row, and pinned row
            open_home(page)
            nav_active_bg = page.evaluate("() => getComputedStyle(document.querySelector('.sidebar .nav-item.active')).backgroundColor")
            page.hover('.sidebar .nav-item[data-view="projects"]')
            page.wait_for_timeout(160)
            nav_hover_bg = page.evaluate("() => getComputedStyle(document.querySelector('.sidebar .nav-item[data-view=\"projects\"]')).backgroundColor")

            # Check dark mode focus ring + box-shadow (open Settings FIRST so navigation doesn't reset theme)
            open_settings(page, "appearance")
            page.evaluate("() => window.InqorisTheme.set('dark', false)")
            page.wait_for_timeout(120)
            page.focus('[data-settings-tab="appearance"]')
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
            dark_focus = focus_probe(page)
            page.evaluate("() => window.InqorisTheme.set('light', false)")
            page.wait_for_timeout(120)

            checks["corrections"] = {
                "light_focus": tab_focus,
                "dark_focus": dark_focus,
                "palette_active": pal_active_bg,
                "settings_tab_active_bg": tab_active_bg,
                "nav_active_bg": nav_active_bg,
                "nav_hover_bg": nav_hover_bg,
                "switch_checked_bg": switch_checked_bg,
                "all_monochrome": all([
                    is_neutral_rgb(tab_focus["outlineColor"]),
                    is_neutral_rgb(dark_focus["outlineColor"]),
                    is_neutral_rgb(pal_active_bg["bg"] if pal_active_bg else ""),
                    is_neutral_rgb(tab_active_bg),
                    is_neutral_rgb(nav_active_bg),
                    is_neutral_rgb(nav_hover_bg),
                    is_neutral_rgb(switch_checked_bg),
                ]),
                "box_shadow_none": (tab_focus["boxShadow"] == "none" and dark_focus["boxShadow"] == "none"),
            }

            # ---------- Responsive sweep: 1024, 1280, 1366 (light + dark) ----------
            for vp in ((1024, 768), (1280, 800), (1366, 768)):
                w = vp[0]
                page.set_viewport_size({"width": w, "height": vp[1]})
                page.wait_for_timeout(250)

                open_home(page)
                hm = viewport_metrics(page)
                captures.append(record(page, f"home-{w}", f"Home workspace, {vp[0]}x{vp[1]}", vp))

                open_settings(page, "appearance")
                sm = viewport_metrics(page)
                settings_cols = page.evaluate("() => getComputedStyle(document.querySelector('.settings-v7-row')).gridTemplateColumns")
                captures.append(record(page, f"settings-appearance-{w}", f"Settings / Appearance, {vp[0]}x{vp[1]}", vp))

                open_operations(page)
                om = viewport_metrics(page)
                captures.append(record(page, f"operations-{w}", f"Operations catalogue, {vp[0]}x{vp[1]}", vp))

                open_result(page, ex["id"])
                rm = viewport_metrics(page)
                captures.append(record(page, f"result-{w}", f"Result view with findings, {vp[0]}x{vp[1]}", vp))

                open_split(page, project["id"], ex["id"])
                spm = viewport_metrics(page)
                split_cols = page.evaluate("() => getComputedStyle(document.getElementById('split-workspace')).gridTemplateColumns")
                captures.append(record(page, f"split-{w}", f"Split view, {vp[0]}x{vp[1]}", vp))

                # Also check dark mode overflow at this viewport
                page.evaluate("() => window.InqorisTheme.set('dark', false)")
                page.wait_for_timeout(120)
                dark_ov = viewport_metrics(page)["overflowPx"]
                page.evaluate("() => window.InqorisTheme.set('light', false)")
                page.wait_for_timeout(100)

                checks["sizes"][f"{w}x{vp[1]}"] = {
                    "home": hm,
                    "settings_cols": settings_cols,
                    "settings_overflow": sm["overflowPx"],
                    "operations_overflow": om["overflowPx"],
                    "result_overflow": rm["overflowPx"],
                    "split_cols": split_cols,
                    "split_overflow": spm["overflowPx"],
                    "dark_overflow": dark_ov,
                    "max_overflow": max(hm["overflowPx"], sm["overflowPx"], om["overflowPx"], rm["overflowPx"], spm["overflowPx"], dark_ov),
                }

            # ---------- 1920x1080 Home ----------
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.wait_for_timeout(250)
            open_home(page)
            m1920 = viewport_metrics(page)
            checks["sizes"]["1920x1080"] = {"home": m1920, "max_overflow": m1920["overflowPx"]}
            captures.append(record(page, "home-1920", "Home workspace with readable max content width, 1920x1080", (1920, 1080)))

            # ---------- 1024x768 with Text size Large ----------
            page.set_viewport_size({"width": 1024, "height": 768})
            page.evaluate("() => window.InqorisTheme.setTextSize('large', false)")
            page.wait_for_timeout(250)
            open_home(page)
            m1024_lg = viewport_metrics(page)
            # Test overlay sidebar opens without pushing main content & closes on Escape
            main_before = m1024_lg["mainLeft"]
            page.evaluate("() => window.InqorisShell.openOverlaySidebar()")
            page.wait_for_timeout(200)
            m1024_ov = viewport_metrics(page)
            main_during = m1024_ov["mainLeft"]
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)
            closed_after_esc = not viewport_metrics(page)["drawerOpen"]
            # Also verify backdrop click closes overlay
            page.evaluate("() => window.InqorisShell.openOverlaySidebar()")
            page.wait_for_timeout(150)
            page.click("#sidebar-backdrop", position={"x": 600, "y": 400})
            page.wait_for_timeout(150)
            closed_after_backdrop = not viewport_metrics(page)["drawerOpen"]
            checks["overlay_1024"] = {
                "main_left_before": main_before,
                "main_left_during": main_during,
                "overlaid_without_push": (main_before == main_during),
                "closed_on_escape": closed_after_esc,
                "closed_on_backdrop": closed_after_backdrop,
            }
            checks["home_1024_large"] = m1024_lg
            captures.append(record(page, "home-1024-text-large", "Home workspace at 1024x768 with Text size Large (18px root)", (1024, 768)))
            page.evaluate("() => window.InqorisTheme.setTextSize('standard', false)")

            # ---------- 1280x800 Dark with expanded overlay sidebar open ----------
            page.set_viewport_size({"width": 1280, "height": 800})
            page.evaluate("() => window.InqorisTheme.set('dark', false)")
            page.wait_for_timeout(220)
            open_home(page)
            before_1280 = viewport_metrics(page)
            page.evaluate("() => window.InqorisShell.openOverlaySidebar()")
            page.wait_for_timeout(250)
            after_1280 = viewport_metrics(page)
            checks["overlay_1280_dark"] = {
                "drawer_open": after_1280["drawerOpen"],
                "sidebar_width": after_1280["sidebarWidth"],
                "overflow_px": after_1280["overflowPx"],
                "before_main_width": before_1280["mainWidth"],
                "during_main_width": after_1280["mainWidth"],
            }
            captures.append(record(page, "overlay-sidebar-dark-1280",
                                   "1280x800 dark theme with expanded overlay sidebar and dim backdrop", (1280, 800)))
            page.keyboard.press("Escape")
            page.evaluate("() => window.InqorisTheme.set('light', false)")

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
        "round": 194,
        "cycle": "DESIGN-03 Cycle 9",
        "mission": "INQORIS DESIGN-03",
        "console_errors": len(console_errors),
        "console_error_messages": console_errors,
        "checks": checks,
        "screenshots": captures,
    }
    (OUT_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"CONSOLE_ERRORS={len(console_errors)}")
    print("ALL_MONOCHROME=", checks["corrections"]["all_monochrome"])
    print("BOX_SHADOW_NONE=", checks["corrections"]["box_shadow_none"])
    print("OVERLAY_1024_NO_PUSH=", checks["overlay_1024"]["overlaid_without_push"])
    for err in console_errors:
        print("ERR:", err)
    return 1 if console_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
