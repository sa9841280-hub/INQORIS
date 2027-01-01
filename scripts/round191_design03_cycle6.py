#!/usr/bin/env python3
"""Round 191 / INQORIS DESIGN-03 Cycle 6 real-app captures (reference 04 result view)."""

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

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle6"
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
        "file": f"docs/evidence/design03/cycle6/{out.name}",
        "caption": caption,
        "width": w,
        "height": h,
        "overflow_px": int(overflow),
        "sha256_12": sha,
    }


def open_results(page) -> None:
    more = page.locator("#sidebar-more")
    if more.count() and not page.evaluate("() => document.getElementById('sidebar-more').open"):
        page.click("#sidebar-more summary")
    page.click('.sidebar .nav-item[data-view="results"]')
    page.evaluate("() => { const more = document.getElementById('sidebar-more'); if (more) more.open = false; }")
    page.wait_for_selector("#view-results:not(.hidden)", timeout=10000)
    page.wait_for_selector('#view-results button:has-text("Open result")', timeout=10000)


def open_result(page) -> None:
    page.locator('#view-results button:has-text("Open result")').first.click()
    page.wait_for_selector("#view-result:not(.hidden)", timeout=10000)
    page.wait_for_selector("#result-panel-findings .rv6-card", state="attached", timeout=10000)
    page.wait_for_timeout(350)


def result_check(page) -> dict:
    return page.evaluate("""() => {
      const rect = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height)}; };
      const cs = (el) => el ? getComputedStyle(el) : null;
      const title = document.getElementById('result-title');
      const meta = document.getElementById('result-meta');
      const exportBtn = document.getElementById('result-export-btn');
      const tabsRow = document.querySelector('.rv6-tabsrow');
      const cards = Array.from(document.querySelectorAll('#result-panel-findings .rv6-card'));
      const openCard = document.querySelector('#result-panel-findings .rv6-card[open]');
      const head = openCard ? openCard.querySelector('summary') : null;
      const chev = head ? head.querySelector('.rv6-card-chev') : null;
      const rows = openCard ? Array.from(openCard.querySelectorAll('.rv6-row')) : [];
      const firstLabel = rows[0] ? rows[0].querySelector('.rv6-row-label') : null;
      const firstValue = rows[0] ? rows[0].querySelector('.rv6-row-value') : null;
      const strip = document.getElementById('doc-tab-strip');
      const stripRect = strip ? strip.getBoundingClientRect() : null;
      const raw = document.getElementById('result-raw-json');
      return {
        view: !document.getElementById('view-result').classList.contains('hidden'),
        breadcrumb: document.getElementById('breadcrumb') ? document.getElementById('breadcrumb').innerText.replace(/\\n+/g, ' ') : '',
        title: title ? title.textContent : null,
        titleFont: title ? cs(title).fontSize + ' / ' + cs(title).fontWeight : null,
        contextText: meta ? meta.innerText.replace(/\\n+/g, ' ') : null,
        contextProject: meta && meta.querySelector('.rv6-context-project') ? meta.querySelector('.rv6-context-project').innerText.trim() : null,
        contextFolderSvg: !!(meta && meta.querySelector('.rv6-context-project svg')),
        contextSep: meta && meta.querySelector('.rv6-context-sep') ? cs(meta.querySelector('.rv6-context-sep')).width + ' ' + cs(meta.querySelector('.rv6-context-sep')).backgroundColor : null,
        contextStatus: meta && meta.querySelector('.rv6-context-text') ? meta.querySelector('.rv6-context-text').textContent : null,
        dot: meta && meta.querySelector('.rv6-status-dot') ? cs(meta.querySelector('.rv6-status-dot')).backgroundColor + ' ' + rect(meta.querySelector('.rv6-status-dot')).w : null,
        exportBtn: exportBtn ? {text: exportBtn.innerText.trim(), rect: rect(exportBtn), bg: cs(exportBtn).backgroundColor, border: cs(exportBtn).borderTopWidth + ' ' + cs(exportBtn).borderTopColor, radius: cs(exportBtn).borderTopLeftRadius, font: cs(exportBtn).fontSize + ' / ' + cs(exportBtn).fontWeight, hasSvg: !!exportBtn.querySelector('svg')} : null,
        tabs: Array.from(document.querySelectorAll('.rv6-tab')).map(b => ({label: b.textContent, active: b.classList.contains('active'), color: cs(b).color, weight: cs(b).fontWeight, font: cs(b).fontSize, borderBottom: cs(b).borderBottomWidth + ' ' + cs(b).borderBottomColor})),
        tabsRowBorder: tabsRow ? cs(tabsRow).borderBottomWidth + ' ' + cs(tabsRow).borderBottomColor : null,
        cards: {
          count: cards.length,
          openCount: cards.filter(c => c.open).length,
          firstOpen: cards.length ? cards[0].open : null,
          border: cards.length ? cs(cards[0]).borderTopWidth + ' ' + cs(cards[0]).borderTopColor : null,
          radius: cards.length ? cs(cards[0]).borderRadius : null,
          bg: cards.length ? cs(cards[0]).backgroundColor : null,
          gap: cards.length > 1 ? Math.round(cards[1].getBoundingClientRect().top - cards[0].getBoundingClientRect().bottom) : null,
          width: cards.length ? Math.round(cards[0].getBoundingClientRect().width) : null,
          headHeight: head ? Math.round(head.getBoundingClientRect().height) : null,
          headHoverBg: head ? cs(head).getPropertyValue('--color-surface-muted').trim() : null,
          chevTransform: chev ? cs(chev).transform : null,
          chevTransition: chev ? cs(chev).transitionDuration : null,
          cardTitle: head ? head.querySelector('.rv6-card-title').textContent : null,
          cardTitleFont: head ? cs(head.querySelector('.rv6-card-title')).fontSize + ' / ' + cs(head.querySelector('.rv6-card-title')).fontWeight + ' / ' + cs(head.querySelector('.rv6-card-title')).color : null,
          warnShape: head && head.querySelector('.rv6-warn') ? cs(head.querySelector('.rv6-warn')).borderRadius + ' ' + rect(head.querySelector('.rv6-warn')).w : null,
          titleList: cards.map(c => c.querySelector('.rv6-card-title').textContent),
        },
        row: {
          count: rows.length,
          gridCols: rows[0] ? cs(rows[0]).gridTemplateColumns : null,
          borderTop: rows[0] ? cs(rows[0]).borderTopWidth + ' ' + cs(rows[0]).borderTopColor : null,
          labelWidth: firstLabel ? Math.round(firstLabel.getBoundingClientRect().width) : null,
          labelFont: firstLabel ? cs(firstLabel).fontSize + ' / ' + cs(firstLabel).color : null,
          valueFont: firstValue ? cs(firstValue).fontSize + ' / ' + cs(firstValue).color : null,
          labels: rows.map(r => r.querySelector('.rv6-row-label').textContent),
          values: rows.map(r => r.querySelector('.rv6-row-value').textContent),
          bodyPad: openCard ? cs(openCard.querySelector('.rv6-card-body')).paddingLeft + ' ' + cs(openCard.querySelector('.rv6-card-body')).paddingRight : null,
        },
        evidence: {
          panelHidden: document.getElementById('result-panel-evidence').hasAttribute('hidden'),
          rows: Array.from(document.querySelectorAll('#result-panel-evidence .rv6-evidence-row')).map(r => ({title: r.querySelector('.rv6-evidence-title').textContent, text: r.querySelector('.rv6-evidence-text').textContent, source: r.querySelector('.rv6-evidence-source').textContent})),
          empty: document.querySelector('#result-panel-evidence .rv6-empty') ? document.querySelector('#result-panel-evidence .rv6-empty').textContent : null,
        },
        raw: {
          panelHidden: document.getElementById('result-panel-raw').hasAttribute('hidden'),
          exists: !!raw,
          font: raw ? cs(raw).fontSize + ' ' + cs(raw).fontFamily.split(',')[0] : null,
          overflowX: raw ? cs(raw).overflowX : null,
          whiteSpace: raw ? cs(raw).whiteSpace : null,
          startsWithBrace: raw ? raw.textContent.trim().startsWith('{') : null,
          length: raw ? raw.textContent.length : 0,
          ownScroll: raw ? raw.scrollWidth > raw.clientWidth : null,
          exportButtons: Array.from(document.querySelectorAll('#result-panel-raw .rv6-export-options button')).map(b => b.textContent),
        },
        stripVisible: !!(stripRect && stripRect.width > 0 && stripRect.height > 0),
        activeTab: (() => { const b = document.querySelector('.rv6-tab.active'); return b ? b.textContent : null; })(),
      };
    }""")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c6-"))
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
            "idempotency_key": "d03-c6-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{ex['id']}/run", {}, token=tok)
        exec_detail = api(base, "GET", f"/api/executions/{ex['id']}", token=tok)
        findings = (exec_detail.get("output") or {}).get("findings") or []
        checks["real_run"] = {
            "execution_id": ex["id"],
            "operation": exec_detail.get("operation"),
            "status": exec_detail.get("status"),
            "findings_count": len(findings),
            "finding_sample": [
                {k: f.get(k) for k in ("category", "severity", "file", "line", "message", "evidence", "remediation")}
                for f in findings
            ],
        }

        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="light", accept_downloads=True)
            page = context.new_page()
            page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
            page.on("console", lambda m: console_errors.append(f"console: {m.text}") if m.type == "error" else None)

            page.goto(base + "/", wait_until="networkidle")
            page.fill('#login-form input[name="identifier"]', DEMO_USER)
            page.fill('#login-form input[name="password"]', DEMO_PASS)
            page.click("#login-submit")
            page.wait_for_selector("#home-workspace", timeout=15000)

            # ---------- 1366x768 ----------
            open_results(page)
            open_result(page)
            checks["results_1366_default"] = result_check(page)
            captures.append(record(page, "results-findings-expanded-1366", "Result view, Findings tab with the first real finding expanded, 1366x768"))

            # Collapse the first finding by clicking the whole card header.
            page.locator("#result-panel-findings .rv6-card summary").first.click()
            page.wait_for_timeout(200)
            checks["results_1366_collapsed"] = result_check(page)
            captures.append(record(page, "results-findings-collapsed-1366", "Result view, all findings collapsed, 1366x768"))

            # Keep card open state while the view is on screen (switch tab and return).
            page.locator("#result-panel-findings .rv6-card summary").first.click()
            page.wait_for_timeout(150)
            page.click("#result-tab-evidence")
            page.wait_for_timeout(250)
            checks["results_1366_evidence"] = result_check(page)
            captures.append(record(page, "results-evidence-1366", "Result view, Evidence tab with real evidence rows, 1366x768"))

            page.click("#result-tab-raw")
            page.wait_for_timeout(250)
            checks["results_1366_raw"] = result_check(page)
            captures.append(record(page, "results-raw-json-1366", "Result view, Raw JSON tab with the real result JSON, 1366x768"))

            # Card open state survives a tab switch.
            page.click("#result-tab-findings")
            page.wait_for_timeout(200)
            checks["card_state_after_tab_switch"] = page.evaluate("() => ({ openCount: document.querySelectorAll('#result-panel-findings .rv6-card[open]').length })")

            # Expand all / collapse all still work.
            page.click("#result-expand-all")
            page.wait_for_timeout(150)
            expanded_all = page.evaluate("() => document.querySelectorAll('#result-panel-findings .rv6-card[open]').length")
            page.click("#result-collapse-all")
            page.wait_for_timeout(150)
            collapsed_all = page.evaluate("() => document.querySelectorAll('#result-panel-findings .rv6-card[open]').length")
            checks["expand_collapse_all"] = {"expanded": expanded_all, "collapsed": collapsed_all, "total": len(findings)}

            # Export downloads the same real result JSON the page shows.
            page.click("#result-tab-raw")
            page.wait_for_timeout(150)
            with page.expect_download(timeout=10000) as dl_info:
                page.click("#result-export-btn")
            download = dl_info.value
            dl_path = download.path()
            exported = json.loads(Path(dl_path).read_text(encoding="utf-8"))
            checks["export"] = {
                "filename": download.suggested_filename,
                "bytes": Path(dl_path).stat().st_size,
                "findings_count": len(exported.get("findings") or []),
                "api_findings_count": len(findings),
                "matches_api_output": exported == (exec_detail.get("output") or {}),
            }

            # Selected tab persists in view state on return.
            page.click("#result-tab-evidence")
            page.wait_for_timeout(150)
            open_results(page)
            open_result(page)
            checks["tab_restored_on_return"] = result_check(page)["activeTab"]

            # ---------- 1920x1080 ----------
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.wait_for_timeout(250)
            page.click("#result-tab-findings")
            page.wait_for_timeout(200)
            # Reset to the default state: first finding open, others closed.
            page.click("#result-collapse-all")
            page.wait_for_timeout(120)
            page.evaluate("() => { const c = document.querySelector('#result-panel-findings .rv6-card'); if (c) c.open = true; }")
            page.wait_for_timeout(200)
            checks["results_1920_default"] = result_check(page)
            captures.append(record(page, "results-findings-expanded-1920", "Result view, Findings tab with the first real finding expanded, 1920x1080"))

            page.locator("#result-panel-findings .rv6-card summary").first.click()
            page.wait_for_timeout(200)
            checks["results_1920_collapsed"] = result_check(page)
            captures.append(record(page, "results-findings-collapsed-1920", "Result view, all findings collapsed, 1920x1080"))

            page.click("#result-tab-evidence")
            page.wait_for_timeout(250)
            checks["results_1920_evidence"] = result_check(page)
            captures.append(record(page, "results-evidence-1920", "Result view, Evidence tab with real evidence rows, 1920x1080"))

            page.click("#result-tab-raw")
            page.wait_for_timeout(250)
            checks["results_1920_raw"] = result_check(page)
            captures.append(record(page, "results-raw-json-1920", "Result view, Raw JSON tab with the real result JSON, 1920x1080"))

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
        "round": 191,
        "cycle": "DESIGN-03 Cycle 6",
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
