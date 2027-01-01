#!/usr/bin/env python3
"""Round 187 / INQORIS DESIGN-03 Cycle 2 real-app captures (reference 01).

Runs the real product server with a temporary database, signs in with a real
local test account, and captures the Home workspace, command bar, collapsed
sidebar and project breadcrumb from the running build.
"""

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

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle2"
DEMO_USER = "demoowner"
DEMO_PASS = "DemoPassword123!"


def api(base: str, method: str, path: str, body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def png_size(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    w, h = struct.unpack(">II", raw[16:24])
    return int(w), int(h)


def record(page, name: str, caption: str) -> dict:
    page.mouse.move(0, 0)
    page.wait_for_timeout(150)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=False)
    w, h = png_size(out)
    overflow = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
    sha = hashlib.sha256(out.read_bytes()).hexdigest()[:12]
    print(f"captured {out.name}: {w}x{h} overflow={overflow}px sha={sha}")
    return {
        "file": f"docs/evidence/design03/cycle2/{out.name}",
        "caption": caption,
        "width": w,
        "height": h,
        "overflow_px": int(overflow),
        "sha256_12": sha,
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c2-"))
    workspace = tmp / "workspace"
    proj_dir = workspace / "checkout"
    proj_dir.mkdir(parents=True)
    (proj_dir / "checkout.py").write_text(
        "def checkout(amount: int, user_id: str) -> dict:\n"
        "    if amount <= 0\n"
        "        raise ValueError(\"Amount must be positive\")\n"
        "    return {\"status\": \"ok\", \"user_id\": user_id}\n",
        encoding="utf-8",
    )
    (proj_dir / "README.md").write_text("# Checkout\n\nSample project for DESIGN-03 Cycle 2.\n", encoding="utf-8")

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
        p1 = api(base, "POST", "/api/projects", {
            "name": "Checkout service",
            "description": "Order calculation, tax rules and validation.",
            "visibility": "private",
        }, token=tok)
        p2 = api(base, "POST", "/api/projects", {
            "name": "Payments API",
            "description": "Webhook verification and settlement helpers.",
            "visibility": "private",
        }, token=tok)

        e_diag = api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging",
            "operation": "project.diagnostics",
            "request": {"root": str(proj_dir)},
            "idempotency_key": "d03-c2-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{e_diag['id']}/run", {}, token=tok)

        e_review = api(base, "POST", f"/api/projects/{p2['id']}/executions", {
            "domain": "software_debugging",
            "operation": "code.review.static",
            "request": {"root": str(proj_dir)},
            "idempotency_key": "d03-c2-review",
        }, token=tok)
        api(base, "POST", f"/api/executions/{e_review['id']}/run", {}, token=tok)

        api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging",
            "operation": "workflow.execution",
            "request": {},
            "idempotency_key": "d03-c2-queued",
        }, token=tok)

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
            page.wait_for_selector(".recent-row", timeout=10000)
            page.wait_for_timeout(700)

            checks["home_geometry"] = page.evaluate("""() => {
              const rect = (sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}; };
              const rows = Array.from(document.querySelectorAll('.recent-row')).slice(0,5);
              return {
                sidebar: rect('#sidebar'),
                heading: rect('#home-heading'),
                headingText: (document.getElementById('home-heading') || {}).textContent,
                launcher: rect('#home-launcher'),
                recentRowCount: rows.length,
                recentRowHeight: rows.length ? Math.round(rows[0].getBoundingClientRect().height) : 0,
                theme: document.documentElement.className,
                themePreference: document.documentElement.getAttribute('data-theme-preference'),
                houseBg: getComputedStyle(document.body).backgroundColor,
                sidebarBg: getComputedStyle(document.getElementById('sidebar')).backgroundColor,
                breadcrumb: (document.getElementById('breadcrumb') || {}).innerText,
              };
            }""")
            captures.append(record(page, "home-1366", "Home workspace at 1366x768 (light default)"))

            page.click("#home-launcher-input")
            page.wait_for_selector("#home-op-picker:not(.hidden)", timeout=5000)
            page.wait_for_timeout(300)
            captures.append(record(page, "home-command-open", "Command bar open with real operation suggestions (1366x768)"))
            checks["operation_options"] = page.evaluate("() => document.querySelectorAll('#home-op-list .home-op-option').length")
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)
            page.click("#home-project-btn")
            page.wait_for_timeout(250)
            checks["project_menu_visible"] = page.evaluate("() => !document.getElementById('home-project-menu').classList.contains('hidden')")
            page.keyboard.press("Escape")
            page.mouse.click(700, 700)
            page.wait_for_timeout(200)

            page.click("#sidebar-toggle")
            page.wait_for_timeout(450)
            captures.append(record(page, "sidebar-collapsed", "Collapsed sidebar rail at 1366x768"))
            checks["collapsed_width"] = page.evaluate("() => Math.round(document.getElementById('sidebar').getBoundingClientRect().width)")
            page.click("#topbar-sidebar-toggle")
            page.wait_for_timeout(450)

            page.click('.sidebar .nav-item[data-view="projects"]')
            page.wait_for_selector(".project-list-name", timeout=10000)
            page.wait_for_timeout(400)
            page.click(".project-list-name")
            page.wait_for_selector("#view-project:not(.hidden)", timeout=10000)
            page.wait_for_timeout(700)
            checks["project_breadcrumb"] = page.evaluate("() => document.getElementById('breadcrumb').innerText")
            captures.append(record(page, "breadcrumb-projects", "Project workspace with Projects / project breadcrumb (1366x768)"))

            page.set_viewport_size({"width": 1920, "height": 1080})
            page.click('.sidebar .nav-item[data-view="discover"]')
            page.wait_for_selector("#home-workspace", timeout=10000)
            page.wait_for_selector(".recent-row", timeout=10000)
            page.wait_for_timeout(700)
            captures.append(record(page, "home-1920", "Home workspace at 1920x1080"))
            checks["home_1920_geometry"] = page.evaluate("""() => {
              const main = document.getElementById('main-content').getBoundingClientRect();
              const heading = document.getElementById('home-heading').getBoundingClientRect();
              const launcher = document.getElementById('home-launcher').getBoundingClientRect();
              return {mainX: Math.round(main.x), headingX: Math.round(heading.x), launcherLeft: Math.round(launcher.x), launcherWidth: Math.round(launcher.width), contentGutter: Math.round(heading.x - main.x)};
            }""")

            # Reduce motion switch: toggles html.reduce-motion and persists across reload.
            page.set_viewport_size({"width": 1366, "height": 768})
            page.goto(base + "/settings#appearance", wait_until="networkidle")
            page.wait_for_selector("#reduce_motion", timeout=10000)
            page.wait_for_timeout(900)
            checks["reduce_motion_initial"] = page.evaluate("() => document.documentElement.classList.contains('reduce-motion')")
            page.click("#settings-appearance .appearance-label")
            page.locator("#reduce_motion").check(force=True)
            page.wait_for_timeout(200)
            checks["reduce_motion_on"] = page.evaluate("() => document.documentElement.classList.contains('reduce-motion')")
            checks["reduce_motion_stored"] = page.evaluate("() => localStorage.getItem('inqoris-reduce-motion')")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#reduce_motion", timeout=10000)
            page.wait_for_timeout(600)
            checks["reduce_motion_after_reload"] = page.evaluate("() => document.documentElement.classList.contains('reduce-motion')")
            checks["settings_breadcrumb"] = page.evaluate("() => document.getElementById('breadcrumb').innerText")
            page.locator("#reduce_motion").uncheck(force=True)
            page.wait_for_timeout(150)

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
        "round": 187,
        "cycle": "DESIGN-03 Cycle 2",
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
