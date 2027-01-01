#!/usr/bin/env python3
"""Round 190 / INQORIS DESIGN-03 Cycle 5 real-app captures (reference 05 split view)."""

from __future__ import annotations

import base64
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

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle5"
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
        "file": f"docs/evidence/design03/cycle5/{out.name}",
        "caption": caption,
        "width": w,
        "height": h,
        "overflow_px": int(overflow),
        "sha256_12": sha,
    }


def split_check(page) -> dict:
    return page.evaluate("""() => {
      const rect = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}; };
      const left = document.getElementById('split-left-pane');
      const right = document.getElementById('split-right-pane');
      const divider = document.getElementById('split-v5-divider');
      const leftTab = document.querySelector('#split-left-tabs .split-pane-tab');
      const rightTab = document.querySelector('#split-right-tabs .split-pane-tab');
      const errRow = document.querySelector('.src-row.is-error');
      const firstRow = document.querySelector('.src-row');
      const title = document.querySelector('.diag-title');
      const msg = document.querySelector('.diag-message-box');
      const explain = document.querySelector('.diag-explain');
      const fixLabel = document.querySelector('.diag-fix-label');
      const fixCode = document.querySelector('.diag-fix-code');
      const gutter = document.querySelector('.src-gutter');
      return {
        viewVisible: !document.getElementById('view-split').classList.contains('hidden'),
        hash: window.location.hash,
        breadcrumb: document.getElementById('breadcrumb') ? document.getElementById('breadcrumb').innerText.replace(/\\n+/g, ' ') : '',
        workspace: rect(document.getElementById('split-workspace')),
        leftPane: rect(left),
        rightPane: rect(right),
        leftStyle: left ? {bg: getComputedStyle(left).backgroundColor, border: getComputedStyle(left).borderTopWidth + ' ' + getComputedStyle(left).borderTopColor, radius: getComputedStyle(left).borderRadius} : null,
        gap: left && right ? Math.round(right.getBoundingClientRect().left - left.getBoundingClientRect().right) : 0,
        divider: divider ? {rect: rect(divider), cursor: getComputedStyle(divider).cursor, valueNow: divider.getAttribute('aria-valuenow'), role: divider.getAttribute('role'), tabindex: divider.getAttribute('tabindex')} : null,
        leftTab: leftTab ? {label: leftTab.innerText.replace(/\\n+/g, ' ').trim(), height: Math.round(leftTab.getBoundingClientRect().height), radius: getComputedStyle(leftTab).borderTopLeftRadius, bg: getComputedStyle(leftTab).backgroundColor, color: getComputedStyle(leftTab).color, font: getComputedStyle(leftTab).fontSize, hasIcon: !!leftTab.querySelector('svg'), hasClose: !!leftTab.querySelector('.split-pane-tab-close'), closeFont: leftTab.querySelector('.split-pane-tab-close') ? getComputedStyle(leftTab.querySelector('.split-pane-tab-close')).fontSize : null} : null,
        rightTab: rightTab ? {label: rightTab.innerText.replace(/\\n+/g, ' ').trim(), hasIcon: !!rightTab.querySelector('svg'), hasClose: !!rightTab.querySelector('.split-pane-tab-close')} : null,
        tabsBg: (() => { const el = document.getElementById('split-left-tabs'); return el ? getComputedStyle(el).backgroundColor : null; })(),
        source: {
          rows: document.querySelectorAll('.src-row').length,
          rowHeight: firstRow ? Math.round(firstRow.getBoundingClientRect().height) : 0,
          gutterColor: gutter ? getComputedStyle(gutter).color : null,
          gutterFont: gutter ? getComputedStyle(gutter).fontSize + ' ' + getComputedStyle(gutter).fontFamily.split(',')[0] : null,
          codeFont: document.querySelector('.src-code') ? getComputedStyle(document.querySelector('.src-code')).fontFamily.split(',')[0] : null,
          errorLine: errRow ? errRow.getAttribute('data-line') : null,
          errorBg: errRow ? getComputedStyle(errRow).backgroundColor : null,
          keywordColor: document.querySelector('.tok-kw') ? getComputedStyle(document.querySelector('.tok-kw')).color : null,
        },
        detail: {
          visible: !!document.querySelector('.diag-detail'),
          title: title ? title.textContent : null,
          titleFont: title ? getComputedStyle(title).fontSize + ' / ' + getComputedStyle(title).fontWeight : null,
          badgeBg: document.querySelector('.diag-badge') ? getComputedStyle(document.querySelector('.diag-badge')).backgroundColor : null,
          message: msg ? msg.textContent : null,
          messageFont: msg ? getComputedStyle(msg).fontSize + ' / ' + getComputedStyle(msg).borderTopWidth : null,
          explain: explain ? explain.textContent : null,
          explainColor: explain ? getComputedStyle(explain).color : null,
          fixLabel: fixLabel ? fixLabel.textContent : null,
          fixCode: fixCode ? fixCode.textContent : null,
          fixGutter: document.querySelector('.diag-fix-gutter') ? document.querySelector('.diag-fix-gutter').textContent : null,
          meta: document.querySelector('.diag-meta') ? document.querySelector('.diag-meta').textContent : null,
          padding: document.querySelector('.diag-detail') ? getComputedStyle(document.querySelector('.diag-detail')).padding : null,
        },
        emptyText: document.querySelector('.split-empty-text') ? document.querySelector('.split-empty-text').textContent : null,
        stripRect: (() => { const s = document.getElementById('doc-tab-strip'); if (!s) return null; const r = s.getBoundingClientRect(); return r.width && r.height ? {w: Math.round(r.width), h: Math.round(r.height)} : null; })(),
      };
    }""")


def drag_divider(page, delta_x: int) -> dict:
    box = page.locator("#split-v5-divider").bounding_box()
    cx = box["x"] + box["width"] / 2
    cy = box["y"] + box["height"] / 2
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx + delta_x, cy, steps=8)
    page.mouse.up()
    page.wait_for_timeout(200)
    return page.evaluate("""() => {
      const left = document.getElementById('split-left-pane');
      const right = document.getElementById('split-right-pane');
      const divider = document.getElementById('split-v5-divider');
      return {
        leftWidth: Math.round(left.getBoundingClientRect().width),
        rightWidth: Math.round(right.getBoundingClientRect().width),
        valueNow: divider.getAttribute('aria-valuenow'),
        stored: sessionStorage.getItem('inqoris_split_ratio'),
        grid: document.getElementById('split-workspace').style.gridTemplateColumns,
      };
    }""")


def open_project(page) -> None:
    page.click('.sidebar .nav-item[data-view="projects"]')
    page.wait_for_selector(".project-list-name", timeout=10000)
    page.click(".project-list-name")
    page.wait_for_selector("#view-project:not(.hidden)", timeout=10000)
    page.wait_for_timeout(400)


def open_split_from_project(page) -> None:
    page.click(".project-more-btn")
    page.wait_for_selector(".project-overflow-menu:not(.hidden)", timeout=5000)
    page.locator(".project-overflow-menu .overflow-item", has_text="Open in split view").click()
    page.wait_for_selector("#view-split:not(.hidden)", timeout=10000)
    page.wait_for_selector(".src-row", timeout=10000)
    page.wait_for_selector(".diag-detail, .split-empty", timeout=10000)
    page.wait_for_timeout(400)


def open_split_from_result_finding(page) -> None:
    page.click('.sidebar .nav-item[data-view="discover"]')
    page.wait_for_selector("#home-workspace", timeout=10000)
    if not page.locator("#sidebar-more").evaluate("el => el.open"):
        page.click("#sidebar-more summary")
    page.click('.sidebar .nav-item[data-view="results"]')
    page.evaluate("() => { const more = document.getElementById('sidebar-more'); if (more) more.open = false; }")
    page.wait_for_selector("#view-results:not(.hidden)", timeout=10000)
    page.wait_for_selector('#view-results button:has-text("Open result")', timeout=10000)
    page.locator('#view-results button:has-text("Open result")').first.click()
    page.wait_for_selector("#view-result:not(.hidden)", timeout=10000)
    page.wait_for_selector(".finding-item summary", timeout=10000)
    page.evaluate("""() => {
      const items = Array.from(document.querySelectorAll('.finding-item'));
      const target = items.find(i => i.innerText.indexOf('checkout.py') >= 0) || items[0];
      items.forEach(i => { i.open = false; });
      if (target) target.open = true;
    }""")
    page.wait_for_timeout(200)
    page.locator(".finding-item[open] .finding-split-btn").first.click()
    page.wait_for_selector("#view-split:not(.hidden)", timeout=10000)
    page.wait_for_selector(".diag-detail, .split-empty", timeout=10000)
    page.wait_for_timeout(400)


def open_single_pane_operation(page) -> None:
    page.click('.sidebar .nav-item[data-view="operations"]')
    page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000)
    page.wait_for_selector(".ops-row-name", timeout=10000)
    page.locator(".ops-row-name").first.click()
    page.wait_for_selector("#view-operation:not(.hidden)", timeout=10000)
    page.wait_for_timeout(400)


def single_pane_check(page) -> dict:
    return page.evaluate("""() => {
      const strip = document.getElementById('doc-tab-strip');
      const sr = strip ? strip.getBoundingClientRect() : null;
      const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height)}; };
      return {
        view: !document.getElementById('view-operation').classList.contains('hidden'),
        breadcrumb: document.getElementById('breadcrumb') ? document.getElementById('breadcrumb').innerText.replace(/\\n+/g, ' ') : '',
        stripVisible: !!(sr && sr.width > 0 && sr.height > 0),
        stripInSplitView: !!(strip && strip.closest('#view-split')),
        closeVisible: !!document.getElementById('operation-close-btn') && r(document.getElementById('operation-close-btn')) !== null && getComputedStyle(document.getElementById('operation-close-btn')).display !== 'none',
        splitBtn: r(document.getElementById('operation-split-btn')),
        focusBtn: r(document.getElementById('operation-focus-btn')),
        title: document.getElementById('operation-title') ? document.getElementById('operation-title').textContent : null,
      };
    }""")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c5-"))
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
        api(base, "POST", f"/api/projects/{project['id']}/artifacts", {
            "artifact_type": "source_ref",
            "title": "checkout.py",
            "description": "Checkout handler source file.",
            "filename": "checkout.py",
            "content_base64": base64.b64encode(SOURCE_TEXT.encode("utf-8")).decode("ascii"),
        }, token=tok)
        ex = api(base, "POST", f"/api/projects/{project['id']}/executions", {
            "domain": "software_debugging",
            "operation": "project.diagnostics",
            "request": {"root": str(proj_dir)},
            "idempotency_key": "d03-c5-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{ex['id']}/run", {}, token=tok)
        exec_detail = api(base, "GET", f"/api/executions/{ex['id']}", token=tok)
        findings = (exec_detail.get("output") or {}).get("findings") or []
        checks["real_run"] = {
            "execution_id": ex["id"],
            "operation": exec_detail.get("operation"),
            "status": exec_detail.get("status"),
            "findings_count": len(findings),
            "first_finding": {k: findings[0].get(k) for k in ("category", "severity", "file", "line", "message", "evidence", "remediation", "confidence")} if findings else None,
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

            # 1. Split view from the project overflow menu at 1366.
            open_project(page)
            open_split_from_project(page)
            checks["split_default_1366"] = split_check(page)
            captures.append(record(page, "split-default-1366", "Split view, default 50/50, source file and real diagnostics finding, 1366x768"))

            # 2. Real divider drag at 1366.
            before = page.evaluate("""() => ({left: Math.round(document.getElementById('split-left-pane').getBoundingClientRect().width), right: Math.round(document.getElementById('split-right-pane').getBoundingClientRect().width)})""")
            after_drag = drag_divider(page, 170)
            checks["divider_drag_1366"] = {"before": before, "after": after_drag}
            captures.append(record(page, "split-divider-1366", "Split view after a real divider drag, 1366x768"))

            # 3. Keyboard resize: ArrowLeft, ArrowRight, Home reset.
            page.focus("#split-v5-divider")
            page.keyboard.press("ArrowLeft")
            page.wait_for_timeout(120)
            left_arrow = page.evaluate("() => ({valueNow: document.getElementById('split-v5-divider').getAttribute('aria-valuenow'), stored: sessionStorage.getItem('inqoris_split_ratio')})")
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
            right_arrow = page.evaluate("() => ({valueNow: document.getElementById('split-v5-divider').getAttribute('aria-valuenow'), stored: sessionStorage.getItem('inqoris_split_ratio')})")
            page.keyboard.press("Home")
            page.wait_for_timeout(120)
            home_reset = page.evaluate("""() => ({valueNow: document.getElementById('split-v5-divider').getAttribute('aria-valuenow'), stored: sessionStorage.getItem('inqoris_split_ratio'), left: Math.round(document.getElementById('split-left-pane').getBoundingClientRect().width), right: Math.round(document.getElementById('split-right-pane').getBoundingClientRect().width)})""")
            # Drag far left: min pane width 320px must hold.
            min_check = drag_divider(page, -900)
            page.focus("#split-v5-divider")
            page.keyboard.press("Home")
            page.wait_for_timeout(150)
            checks["divider_keyboard_1366"] = {"arrowLeft": left_arrow, "arrowRight": right_arrow, "home": home_reset, "extremeDrag": min_check}

            # 4. Split from a real result finding at 1366 (right pane shows that finding).
            open_split_from_result_finding(page)
            checks["split_detail_1366"] = split_check(page)
            captures.append(record(page, "split-detail-1366", "Split view opened from a real finding in Results, 1366x768"))

            # 5. Single-pane operation document with no workspace tab strip.
            open_single_pane_operation(page)
            checks["single_pane_1366"] = single_pane_check(page)
            captures.append(record(page, "single-pane-no-strip-1366", "Operation document in single-pane view with no workspace tab strip, 1366x768"))

            # Escape closes the single-pane document and returns to the catalogue.
            page.locator("#operation-title").click()
            page.keyboard.press("Escape")
            page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000)
            page.wait_for_timeout(300)
            checks["escape_returns_to_operations"] = page.evaluate("() => ({viewOps: !document.getElementById('view-operations').classList.contains('hidden'), stripVisible: (() => { const s = document.getElementById('doc-tab-strip'); const r = s ? s.getBoundingClientRect() : null; return !!(r && r.width > 0); })()})")

            # Close button closes the document and returns.
            page.locator(".ops-row-name").first.click()
            page.wait_for_selector("#view-operation:not(.hidden)", timeout=10000)
            page.click("#operation-close-btn")
            page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000)
            page.wait_for_timeout(300)
            checks["close_returns_to_operations"] = page.evaluate("() => ({viewOps: !document.getElementById('view-operations').classList.contains('hidden'), breadcrumb: document.getElementById('breadcrumb').innerText.replace(/\\n+/g, ' ')})")

            # Browser back from a single-pane document returns to the catalogue.
            page.locator(".ops-row-name").first.click()
            page.wait_for_selector("#view-operation:not(.hidden)", timeout=10000)
            page.wait_for_timeout(300)
            page.go_back()
            page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000)
            page.wait_for_timeout(300)
            checks["browser_back_returns_to_operations"] = page.evaluate("() => ({viewOps: !document.getElementById('view-operations').classList.contains('hidden')})")

            # 6. Same set at 1920.
            page.set_viewport_size({"width": 1920, "height": 1080})
            open_project(page)
            open_split_from_project(page)
            page.focus("#split-v5-divider")
            page.keyboard.press("Home")
            page.wait_for_timeout(250)
            page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")
            page.wait_for_timeout(120)
            checks["split_default_1920"] = split_check(page)
            captures.append(record(page, "split-default-1920", "Split view, default 50/50, source file and real diagnostics finding, 1920x1080"))

            checks["divider_drag_1920"] = drag_divider(page, 220)
            captures.append(record(page, "split-divider-1920", "Split view after a real divider drag, 1920x1080"))

            open_split_from_result_finding(page)
            checks["split_detail_1920"] = split_check(page)
            captures.append(record(page, "split-detail-1920", "Split view opened from a real finding in Results, 1920x1080"))

            # Pane tab close shows the honest empty state.
            page.locator("#split-right-tabs .split-pane-tab-close").click()
            page.wait_for_timeout(350)
            checks["pane_close_empty_state"] = split_check(page)

            open_single_pane_operation(page)
            checks["single_pane_1920"] = single_pane_check(page)
            captures.append(record(page, "single-pane-no-strip-1920", "Operation document in single-pane view with no workspace tab strip, 1920x1080"))

            # Route reload check at split URL.
            page.goto(base + "/#/projects/" + project["slug"] + "/split", wait_until="networkidle")
            page.wait_for_selector("#view-split:not(.hidden)", timeout=10000)
            page.wait_for_selector(".src-row", timeout=10000)
            page.wait_for_timeout(400)
            checks["split_route_reload"] = split_check(page)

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
        "round": 190,
        "cycle": "DESIGN-03 Cycle 5",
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
