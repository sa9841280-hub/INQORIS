#!/usr/bin/env python3
"""Round 189 / INQORIS DESIGN-03 Cycle 4 real-app captures (reference 03 operations catalogue)."""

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

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle4"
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
        "file": f"docs/evidence/design03/cycle4/{out.name}",
        "caption": caption,
        "width": w,
        "height": h,
        "overflow_px": int(overflow),
        "sha256_12": sha,
    }


def open_operations(page) -> None:
    page.click('.sidebar .nav-item[data-view="operations"]')
    page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000)
    page.wait_for_selector(".ops-row-v3", timeout=10000)
    page.wait_for_timeout(400)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c4-"))
    os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"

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
        api(base, "POST", "/api/auth/register", {
            "username": DEMO_USER,
            "email": "demo@example.com",
            "display_name": "Jordan Lee",
            "password": DEMO_PASS,
        })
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
            open_operations(page)

            checks["all_1366"] = page.evaluate("""() => {
              const rect = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}; };
              const h1 = document.querySelector('.ops-heading');
              const field = document.querySelector('.ops-search-field');
              const input = document.getElementById('ops-search');
              const icon = document.querySelector('.ops-search-icon');
              const rows = Array.from(document.querySelectorAll('.ops-row-v3'));
              const first = rows[0];
              const name = first ? first.querySelector('.ops-row-name') : null;
              const desc = first ? first.querySelector('.ops-row-desc') : null;
              const run = first ? first.querySelector('.ops-run-btn') : null;
              const tabs = Array.from(document.querySelectorAll('.ops-tab'));
              return {
                breadcrumb: document.getElementById('breadcrumb') ? document.getElementById('breadcrumb').innerText.replace(/\\n+/g, ' ') : '',
                heading: h1 ? {text: h1.textContent, font: getComputedStyle(h1).fontSize + ' / ' + getComputedStyle(h1).fontWeight, rect: rect(h1)} : null,
                search: field ? {rect: rect(field), radius: getComputedStyle(field).borderRadius, bg: getComputedStyle(field).backgroundColor, border: getComputedStyle(field).borderTopWidth + ' ' + getComputedStyle(field).borderTopColor} : null,
                searchPlaceholder: input ? input.placeholder : null,
                searchFont: input ? getComputedStyle(input).fontSize : null,
                icon: icon ? {rect: rect(icon), size: getComputedStyle(icon).width} : null,
                tabs: tabs.map(t => ({label: t.textContent.trim(), active: t.classList.contains('active'), selected: t.getAttribute('aria-selected'), font: getComputedStyle(t).fontSize, color: getComputedStyle(t).color})),
                tabRow: rect(document.querySelector('.ops-filter-row')),
                rowCount: rows.length,
                rowHeight: first ? Math.round(first.getBoundingClientRect().height) : 0,
                rows: rows.map(r => ({
                  icon: !!r.querySelector('.ops-row-icon svg'),
                  name: r.querySelector('.ops-row-name') ? r.querySelector('.ops-row-name').textContent : '',
                  desc: r.querySelector('.ops-row-desc') ? r.querySelector('.ops-row-desc').textContent : '',
                  run: r.querySelector('.ops-run-btn') ? r.querySelector('.ops-run-btn').innerText.trim() : '',
                  runDisabled: r.querySelector('.ops-run-btn') ? r.querySelector('.ops-run-btn').disabled : null,
                })),
                nameFont: name ? getComputedStyle(name).fontSize + ' / ' + getComputedStyle(name).fontWeight + ' / ' + getComputedStyle(name).color : null,
                descFont: desc ? getComputedStyle(desc).fontSize + ' / ' + getComputedStyle(desc).color : null,
                runFont: run ? getComputedStyle(run).fontSize + ' / ' + getComputedStyle(run).fontWeight : null,
                runArrow: run && run.querySelector('svg') ? {w: Math.round(run.querySelector('svg').getBoundingClientRect().width), h: Math.round(run.querySelector('svg').getBoundingClientRect().height)} : null,
              };
            }""")
            page.hover(".ops-row-v3")
            page.wait_for_timeout(150)
            checks["row_hover_bg"] = page.evaluate("() => getComputedStyle(document.querySelector('.ops-row-v3')).backgroundColor")
            captures.append(record(page, "operations-all-1366", "Operations catalogue, All filter, at 1366x768"))

            page.click("#ops-tab-code")
            page.wait_for_timeout(250)
            checks["filter_code_1366"] = page.evaluate("""() => ({
              activeTab: document.querySelector('.ops-tab.active') ? document.querySelector('.ops-tab.active').textContent.trim() : null,
              selected: document.querySelector('.ops-tab.active') ? document.querySelector('.ops-tab.active').getAttribute('aria-selected') : null,
              names: Array.from(document.querySelectorAll('.ops-row-v3 .ops-row-name')).map(n => n.textContent),
              underline: (() => { const a = document.querySelector('.ops-tab.active'); if (!a) return null; const s = getComputedStyle(a, '::after'); return s.height + ' ' + s.backgroundColor; })(),
            })""")
            captures.append(record(page, "operations-filter-1366", "Operations catalogue, Code filter active, at 1366x768"))

            page.click("#ops-tab-all")
            page.focus("#ops-search")
            page.keyboard.type("review")
            page.wait_for_timeout(250)
            checks["search_1366"] = page.evaluate("""() => ({
              value: document.getElementById('ops-search').value,
              clearVisible: !document.getElementById('ops-search-clear').classList.contains('hidden'),
              names: Array.from(document.querySelectorAll('.ops-row-v3 .ops-row-name')).map(n => n.textContent),
            })""")
            captures.append(record(page, "operations-search-1366", "Operations catalogue, live search 'review', at 1366x768"))

            # Keyboard-only checks: Escape clears search, clear button resets.
            page.focus("#ops-search")
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)
            checks["escape_clears"] = page.evaluate("""() => ({
              value: document.getElementById('ops-search').value,
              clearHidden: document.getElementById('ops-search-clear').classList.contains('hidden'),
              rows: document.querySelectorAll('.ops-row-v3').length,
            })""")
            page.fill("#ops-search", "review")
            page.wait_for_timeout(120)
            page.click("#ops-search-clear")
            page.wait_for_timeout(150)
            checks["clear_button"] = page.evaluate("() => ({value: document.getElementById('ops-search').value, focused: document.activeElement && document.activeElement.id})")

            # Filter state persists across navigation back to Operations.
            page.click("#ops-tab-diagnostics")
            page.wait_for_timeout(150)
            page.click('.sidebar .nav-item[data-view="discover"]')
            page.wait_for_selector("#home-workspace", timeout=5000)
            open_operations(page)
            checks["filter_persist"] = page.evaluate("""() => ({
              activeTab: document.querySelector('.ops-tab.active') ? document.querySelector('.ops-tab.active').textContent.trim() : null,
              names: Array.from(document.querySelectorAll('.ops-row-v3 .ops-row-name')).map(n => n.textContent),
            })""")
            page.click("#ops-tab-all")
            page.wait_for_timeout(150)

            # Open the real run configuration from Run, then return and open from row click.
            first_run = page.locator(".ops-run-btn").first
            first_op = first_run.get_attribute("data-run-operation")
            first_run.click()
            page.wait_for_selector("#view-operation:not(.hidden)", timeout=10000)
            page.wait_for_timeout(500)
            checks["run_flow"] = page.evaluate("""() => ({
              view: !document.getElementById('view-operation').classList.contains('hidden'),
              title: document.getElementById('operation-title') ? document.getElementById('operation-title').textContent : null,
              description: document.getElementById('operation-description') ? document.getElementById('operation-description').textContent : null,
              fieldCount: document.querySelectorAll('#operation-fields input, #operation-fields select, #operation-fields textarea').length,
              breadcrumb: document.getElementById('breadcrumb') ? document.getElementById('breadcrumb').innerText.replace(/\\n+/g, ' ') : '',
            })""")
            checks["run_flow"]["clickedOperation"] = first_op
            captures.append(record(page, "operations-run-1366", "Real operation run configuration opened from Run, at 1366x768"))

            page.click("#operation-back-btn")
            page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000)
            page.wait_for_selector(".ops-row-v3", timeout=10000)
            page.wait_for_timeout(300)
            page.locator(".ops-row-v3 .ops-row-desc").first.click()
            page.wait_for_selector("#view-operation:not(.hidden)", timeout=10000)
            page.wait_for_timeout(300)
            checks["row_click_opens"] = page.evaluate("() => ({view: !document.getElementById('view-operation').classList.contains('hidden'), title: document.getElementById('operation-title') ? document.getElementById('operation-title').textContent : null})")
            page.click("#operation-back-btn")
            page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000)
            page.wait_for_selector(".ops-row-v3", timeout=10000)
            page.wait_for_timeout(300)

            # Close the workspace doc tabs so the 1920 catalogue captures show the single-pane view.
            while page.locator(".doc-tab-close").count():
                page.locator(".doc-tab-close").first.click()
                page.wait_for_timeout(120)
            open_operations(page)

            page.set_viewport_size({"width": 1920, "height": 1080})
            page.wait_for_timeout(400)
            captures.append(record(page, "operations-all-1920", "Operations catalogue, All filter, at 1920x1080"))

            page.click("#ops-tab-code")
            page.wait_for_timeout(250)
            captures.append(record(page, "operations-filter-1920", "Operations catalogue, Code filter active, at 1920x1080"))

            page.click("#ops-tab-all")
            page.fill("#ops-search", "review")
            page.wait_for_timeout(250)
            captures.append(record(page, "operations-search-1920", "Operations catalogue, live search 'review', at 1920x1080"))

            page.locator(".ops-run-btn").first.click()
            page.wait_for_selector("#view-operation:not(.hidden)", timeout=10000)
            page.wait_for_timeout(500)
            captures.append(record(page, "operations-run-1920", "Real operation run configuration opened from Run, at 1920x1080"))
            page.click("#operation-back-btn")
            page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000)
            page.wait_for_selector(".ops-row-v3", timeout=10000)
            page.fill("#ops-search", "")
            page.wait_for_timeout(200)

            # Permission behaviour with real app UI: mark two catalogue entries unavailable / needing settings.
            def patch_operations(route):
                resp = route.fetch()
                data = resp.json()
                for i, entry in enumerate(data.get("catalogue", [])):
                    if i == 0:
                        entry["available"] = False
                    elif i == 1:
                        entry["needs_settings"] = True
                route.fulfill(status=200, content_type="application/json", body=json.dumps(data))

            page.route("**/api/operations", patch_operations)
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#home-workspace", timeout=15000)
            open_operations(page)
            checks["permission_disabled_run"] = page.evaluate("""() => {
              const rows = Array.from(document.querySelectorAll('.ops-row-v3'));
              return rows.map(r => {
                const btn = r.querySelector('.ops-run-btn');
                return {
                  operation: r.getAttribute('data-operation'),
                  name: r.querySelector('.ops-row-name') ? r.querySelector('.ops-row-name').textContent : '',
                  disabled: btn ? btn.disabled : null,
                  ariaDisabled: btn ? btn.getAttribute('aria-disabled') : null,
                  tooltip: r.querySelector('.ops-run-wrap') ? r.querySelector('.ops-run-wrap').getAttribute('title') : null,
                };
              });
            }""")
            checks["permission_disabled_count"] = page.locator(".ops-row-v3 .ops-run-btn:disabled").count()
            checks["permission_enabled_count"] = page.locator(".ops-row-v3 .ops-run-btn:not(:disabled)").count()
            page.unroute("**/api/operations")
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
        "round": 189,
        "cycle": "DESIGN-03 Cycle 4",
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
