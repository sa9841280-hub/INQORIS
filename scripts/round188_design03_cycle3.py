#!/usr/bin/env python3
"""Round 188 / INQORIS DESIGN-03 Cycle 3 real-app captures (reference 02 project workspace)."""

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

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle3"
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
        "file": f"docs/evidence/design03/cycle3/{out.name}",
        "caption": caption,
        "width": w,
        "height": h,
        "overflow_px": int(overflow),
        "sha256_12": sha,
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c3-"))
    workspace = tmp / "workspace"
    proj_dir = workspace / "checkout"
    proj_dir.mkdir(parents=True)
    source_text = (
        "def checkout(amount: int, user_id: str) -> dict:\n"
        "    if amount <= 0\n"
        "        raise ValueError(\"Amount must be positive\")\n"
        "    return {\"status\": \"ok\", \"user_id\": user_id}\n"
    )
    (proj_dir / "checkout.py").write_text(source_text, encoding="utf-8")
    (proj_dir / "README.md").write_text("# Checkout\n\nSample project for DESIGN-03 Cycle 3.\n", encoding="utf-8")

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
            "description": "Order calculation, tax rules and validation service.",
            "visibility": "private",
        }, token=tok)

        notes_bytes = b"# Release notes\n\nFirst local build.\n"
        api(base, "POST", f"/api/projects/{p1['id']}/artifacts", {
            "artifact_type": "source_ref",
            "title": "checkout.py",
            "description": "Checkout handler source file.",
            "filename": "checkout.py",
            "content_base64": base64.b64encode(source_text.encode("utf-8")).decode("ascii"),
        }, token=tok)
        api(base, "POST", f"/api/projects/{p1['id']}/artifacts", {
            "artifact_type": "document",
            "title": "Release notes",
            "description": "Release notes for the local build.",
            "filename": "release-notes.md",
            "content_base64": base64.b64encode(notes_bytes).decode("ascii"),
        }, token=tok)
        api(base, "POST", f"/api/projects/{p1['id']}/artifacts", {
            "artifact_type": "document",
            "title": "Architecture notes",
            "description": "Text note without an uploaded file.",
            "content_text": "Local architecture notes for the checkout service.",
        }, token=tok)

        for op, key in (("project.diagnostics", "d03-c3-diag"), ("code.review.static", "d03-c3-review")):
            ex = api(base, "POST", f"/api/projects/{p1['id']}/executions", {
                "domain": "software_debugging",
                "operation": op,
                "request": {"root": str(proj_dir)},
                "idempotency_key": key,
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
            page.click('.sidebar .nav-item[data-view="projects"]')
            page.wait_for_selector(".project-list-name", timeout=10000)
            page.click(".project-list-name")
            page.wait_for_selector("#view-project:not(.hidden)", timeout=10000)
            page.wait_for_selector(".project-run-row", timeout=10000)
            page.wait_for_selector(".project-file-row", timeout=10000)
            page.wait_for_timeout(700)

            checks["overview_1366"] = page.evaluate("""() => {
              const rect = (sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}; };
              const title = document.querySelector('.project-title');
              const tabs = Array.from(document.querySelectorAll('#project-tabs .tab')).map(t => ({label: t.textContent.trim(), active: t.classList.contains('active')}));
              const runRows = Array.from(document.querySelectorAll('.project-run-row'));
              const fileRows = Array.from(document.querySelectorAll('.project-file-row'));
              return {
                title: title ? title.textContent : null,
                titleFont: title ? getComputedStyle(title).fontSize + ' / ' + getComputedStyle(title).fontWeight : null,
                titleIcon: rect('.project-title-icon'),
                moreBtn: rect('.project-more-btn'),
                tabs,
                header: rect('#project-header'),
                projectTabs: rect('#project-tabs'),
                runCount: runRows.length,
                runRowHeight: runRows.length ? Math.round(runRows[0].getBoundingClientRect().height) : 0,
                runTexts: runRows.map(r => r.innerText.replace(/\\n+/g, ' | ')),
                fileCount: fileRows.length,
                fileRowHeight: fileRows.length ? Math.round(fileRows[0].getBoundingClientRect().height) : 0,
                fileTexts: fileRows.map(r => r.innerText.replace(/\\n+/g, ' | ')),
                breadcrumb: document.getElementById('breadcrumb').innerText.replace(/\\n+/g, ' '),
              };
            }""")
            captures.append(record(page, "project-overview-1366", "Project workspace Overview at 1366x768"))

            page.click(".project-more-btn")
            page.wait_for_selector(".project-overflow-menu:not(.hidden)", timeout=5000)
            page.wait_for_timeout(250)
            checks["overflow_menu"] = page.evaluate("""() => {
              const menu = document.querySelector('.project-overflow-menu');
              const r = menu.getBoundingClientRect();
              const items = Array.from(menu.querySelectorAll('.overflow-item'));
              return {
                width: Math.round(r.width),
                right: Math.round(r.right),
                items: items.map(i => ({label: i.innerText.trim(), height: Math.round(i.getBoundingClientRect().height), icon: !!i.querySelector('svg')})),
                focused: document.activeElement ? document.activeElement.className : null,
              };
            }""")
            captures.append(record(page, "project-overflow-1366", "Project overflow menu open at 1366x768"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)
            checks["overflow_escape_closed"] = page.evaluate("() => document.querySelector('.project-overflow-menu').classList.contains('hidden')")

            page.click('#project-tabs [data-ptab="artifacts"]')
            page.wait_for_timeout(350)
            checks["files_tab_visible"] = page.evaluate("() => !document.getElementById('ptab-artifacts').classList.contains('hidden')")
            captures.append(record(page, "project-files-1366", "Project Files tab at 1366x768"))

            page.set_viewport_size({"width": 1920, "height": 1080})
            page.click('#project-tabs [data-ptab="overview"]')
            page.wait_for_selector(".project-file-row", timeout=5000)
            page.wait_for_timeout(400)
            captures.append(record(page, "project-overview-1920", "Project workspace Overview at 1920x1080"))

            page.click(".project-more-btn")
            page.wait_for_selector(".project-overflow-menu:not(.hidden)", timeout=5000)
            page.wait_for_timeout(200)
            captures.append(record(page, "project-overflow-1920", "Project overflow menu open at 1920x1080"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)

            page.click('#project-tabs [data-ptab="artifacts"]')
            page.wait_for_timeout(350)
            captures.append(record(page, "project-files-1920", "Project Files tab at 1920x1080"))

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
        "round": 188,
        "cycle": "DESIGN-03 Cycle 3",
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
