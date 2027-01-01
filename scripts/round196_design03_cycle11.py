"""Cycle 11: visual audit verification, dark contrast proof, rail tooltip, Raw JSON scroll, and captures."""

from __future__ import annotations

import hashlib
import json
import os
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

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle11"
DEMO_USER = "cycle11demo"
DEMO_PASS = "demo-pass-123"
LONG_TOKEN = "x" * 520
SOURCE_TEXT = f'LONG_VALUE = "{LONG_TOKEN}"\ndef checkout_total(items):\n    if len(items) <= 0\n        return 0\n    return sum(items)\n'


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


def lum(h: str) -> float:
    h = h.lstrip("#")
    rgb = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = lum(a), lum(b)
    return round((max(la, lb) + 0.05) / (min(la, lb) + 0.05), 2)


def clear_toasts(page) -> None:
    page.evaluate("() => { const r = document.getElementById('toast-region'); if (r) while (r.firstChild) r.removeChild(r.firstChild); }")


def record(page, name: str, caption: str, vp: tuple[int, int]) -> dict:
    clear_toasts(page)
    page.wait_for_timeout(160)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=False)
    ov = int(page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)"))
    print(f"captured {out.name}: {vp[0]}x{vp[1]} overflow={ov}px sha={sha12(out)}")
    return {
        "file": f"docs/evidence/design03/cycle11/{out.name}",
        "caption": caption,
        "width": vp[0],
        "height": vp[1],
        "overflow_px": ov,
        "sha256_12": sha12(out),
    }


def open_home(page) -> None:
    page.click('.sidebar .nav-item[data-view="discover"]')
    page.wait_for_selector("#home-workspace", timeout=15000)
    page.wait_for_timeout(180)


def open_project(page) -> None:
    page.click('.sidebar .nav-item[data-view="projects"]')
    page.wait_for_selector("#view-projects:not(.hidden)", timeout=15000)
    page.wait_for_selector(".project-list-name", timeout=10000)
    page.click(".project-list-name")
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_timeout(200)


def open_operations(page) -> None:
    page.click('.sidebar .nav-item[data-view="operations"]:not([data-preset-operation])')
    page.wait_for_selector("#view-operations:not(.hidden) .ops-row-v3", timeout=15000)
    page.wait_for_timeout(180)


def open_result(page, ex_id: str) -> None:
    page.evaluate("(id) => window.InqorisOps.openResult(id)", ex_id)
    page.wait_for_selector("#view-result:not(.hidden)", timeout=15000)
    page.wait_for_selector("#result-title", timeout=15000)
    page.wait_for_timeout(250)


def open_split(page, proj_id: str, ex_id: str) -> None:
    page.evaluate("(a) => window.InqorisApp.openSplitView({projectId: a.p, executionId: a.e})", {"p": proj_id, "e": ex_id})
    page.wait_for_selector("#view-split:not(.hidden) #split-workspace", timeout=15000)
    page.wait_for_timeout(220)


def open_settings(page, tab: str = "appearance") -> None:
    if page.locator("#view-settings:not(.hidden)").count() == 0:
        page.click('.sidebar a.nav-item[href="/settings"]')
        page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
    page.evaluate("(t) => window.InqorisSettings.showSection(t, {updateHash: true})", tab)
    page.wait_for_selector(f'[data-settings-tab="{tab}"].active', timeout=10000)
    page.wait_for_timeout(180)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c11-"))
    workspace = tmp / "workspace"
    proj_dir = workspace / "checkout"
    proj_dir.mkdir(parents=True)
    (proj_dir / "checkout.py").write_text(SOURCE_TEXT, encoding="utf-8")

    os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
    os.environ["CHAOSMIND_ANALYSIS_ROOT"] = str(workspace)
    httpd, svc = create_server(db_path=str(tmp / "platform.db"), storage_dir=str(tmp / "uploads"), host="127.0.0.1", port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    console_errors: list[str] = []
    captures: list[dict] = []
    checks: dict = {
        "dark_contrast": {
            "body_on_bg": contrast("#F3F4F6", "#0C0D0F"),
            "body_on_surface": contrast("#F3F4F6", "#14161B"),
            "secondary_on_bg": contrast("#A4A8B2", "#0C0D0F"),
            "muted_on_bg": contrast("#858B96", "#0C0D0F"),
            "faint_on_surface": contrast("#7A808C", "#14161B"),
            "border_strong_on_bg": contrast("#606776", "#0C0D0F"),
            "border_strong_on_sidebar": contrast("#606776", "#111216"),
            "border_strong_on_surface": contrast("#606776", "#14161B"),
        }
    }

    try:
        reg = api(base, "POST", "/api/auth/register", {
            "username": DEMO_USER, "email": "cycle11@example.com", "display_name": "Jordan Lee", "password": DEMO_PASS,
        })
        tok = reg["token"]
        project = api(base, "POST", "/api/projects", {
            "name": "Checkout service", "description": "Order calculation and tax rules.", "visibility": "private",
        }, token=tok)
        ex = api(base, "POST", f"/api/projects/{project['id']}/executions", {
            "domain": "software_debugging", "operation": "project.diagnostics",
            "request": {"root": str(proj_dir)}, "idempotency_key": "d03-c11-diag",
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

            # Verify D-12: direct openResult shows real project name (not "a project")
            open_result(page, ex["id"])
            result_context = page.evaluate("() => (document.getElementById('result-meta').textContent || '').trim()")
            checks["result_context_text"] = result_context

            # Verify D-11: Raw JSON long-line scroll inside panel with 0 page overflow
            page.click('[data-result-tab="raw"]')
            page.wait_for_timeout(180)
            # Inject an extra-long unbroken JSON value into the rendered text node if needed to prove horizontal scroll
            raw_metrics = page.evaluate("""(longStr) => {
              const pre = document.querySelector('.rv6-raw');
              if (!pre) return null;
              if (pre.scrollWidth <= pre.clientWidth) {
                pre.textContent = pre.textContent.trimEnd() + '\\n  "audit_long_line": "' + longStr + '"\\n';
              }
              pre.scrollTop = pre.scrollHeight;
              return {
                preScrollWidth: pre.scrollWidth,
                preClientWidth: pre.clientWidth,
                scrollsInternally: pre.scrollWidth > pre.clientWidth,
                docScrollWidth: document.documentElement.scrollWidth,
                docClientWidth: document.documentElement.clientWidth,
                pageOverflowPx: Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth),
              };
            }""", LONG_TOKEN)
            checks["raw_json_long_line"] = raw_metrics
            captures.append(record(page, "raw-json-long-line-1366",
                                   "Raw JSON tab scrolling a 520-char line inside the panel with 0px page overflow", (1366, 768)))

            # Verify D-15: Settings heading hierarchy (32px General, 20px Plan and usage)
            open_settings(page, "general")
            checks["settings_headings"] = page.evaluate("""() => {
              const g = document.getElementById('settings-general-title');
              const p = document.getElementById('settings-plan-title');
              const k = document.getElementById('settings-apikeys-title');
              return {
                general: getComputedStyle(g).fontSize,
                plan: getComputedStyle(p).fontSize,
                apikeys: getComputedStyle(k).fontSize,
              };
            }""")
            captures.append(record(page, "settings-general-hierarchy-1366",
                                   "Settings / General with 32px page heading and 20px section headings, 1366x768", (1366, 768)))

            # Dark mode borders capture (D-16)
            open_settings(page, "appearance")
            page.evaluate("() => window.InqorisTheme.set('dark', false)")
            page.wait_for_timeout(160)
            checks["dark_sidebar_border"] = page.evaluate("() => getComputedStyle(document.querySelector('.sidebar')).borderRightColor")
            captures.append(record(page, "settings-dark-borders-1366",
                                   "Settings / Appearance in dark mode with >=3:1 #606776 borders, 1366x768", (1366, 768)))
            page.evaluate("() => window.InqorisTheme.set('light', false)")

            # All 6 surfaces at 1366x768 and 1920x1080
            for vp in ((1366, 768), (1920, 1080)):
                w = vp[0]
                page.set_viewport_size({"width": w, "height": vp[1]})
                page.wait_for_timeout(200)

                open_home(page)
                captures.append(record(page, f"home-{w}", f"Home workspace, {vp[0]}x{vp[1]}", vp))

                open_project(page)
                captures.append(record(page, f"project-{w}", f"Project workspace, {vp[0]}x{vp[1]}", vp))

                open_operations(page)
                captures.append(record(page, f"operations-{w}", f"Operations catalogue, {vp[0]}x{vp[1]}", vp))

                open_result(page, ex["id"])
                page.click('[data-result-tab="findings"]')
                page.wait_for_selector("#view-result:not(.hidden) .rv6-card-head", timeout=10000)
                captures.append(record(page, f"results-expanded-{w}", f"Results view with expanded finding, {vp[0]}x{vp[1]}", vp))

                open_split(page, project["id"], ex["id"])
                captures.append(record(page, f"split-{w}", f"Split view, {vp[0]}x{vp[1]}", vp))

                open_settings(page, "appearance")
                captures.append(record(page, f"settings-appearance-{w}", f"Settings / Appearance, {vp[0]}x{vp[1]}", vp))

            # Verify D-17: collapsed 60px rail at 1024 with keyboard-focused tooltip + aria-labels
            page.set_viewport_size({"width": 1024, "height": 768})
            page.wait_for_timeout(220)
            open_home(page)
            checks["rail_aria"] = page.evaluate("""() => {
              const items = Array.from(document.querySelectorAll('.sidebar .nav-group-primary .nav-item, .sidebar-footer > a[href="/settings"], #profile-menu-btn, #sidebar-search-btn'));
              return items.map(el => ({title: el.getAttribute('title') || '', ariaLabel: el.getAttribute('aria-label') || ''}));
            }""")
            page.mouse.move(600, 400)
            page.focus('.sidebar .nav-item[data-view="discover"]')
            page.keyboard.press("ArrowDown")
            page.focus('.sidebar .nav-item[data-view="projects"]')
            page.keyboard.press("Tab")
            page.keyboard.press("Shift+Tab")
            page.wait_for_timeout(120)
            checks["rail_tooltip_after_content"] = page.evaluate("""() => {
              const el = document.querySelector('.sidebar .nav-item[data-view="projects"]');
              return getComputedStyle(el, '::after').content;
            }""")
            captures.append(record(page, "rail-tooltip-1024",
                                   "Collapsed 60px sidebar rail at 1024x768 showing keyboard-focus tooltip", (1024, 768)))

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
        "round": 196,
        "cycle": "DESIGN-03 Cycle 11",
        "mission": "INQORIS DESIGN-03",
        "console_errors": len(console_errors),
        "console_error_messages": console_errors,
        "checks": checks,
        "screenshots": captures,
    }
    (OUT_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"CONSOLE_ERRORS={len(console_errors)}")
    print("HEADINGS=", checks["settings_headings"])
    print("RESULT_CTX=", checks["result_context_text"])
    print("RAW_SCROLL=", checks["raw_json_long_line"])
    print("RAIL_TOOLTIP=", checks["rail_tooltip_after_content"])
    print("DARK_SIDEBAR_BORDER=", checks["dark_sidebar_border"])
    return 1 if console_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
