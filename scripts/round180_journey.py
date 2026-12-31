"""Round 180 Part 2: Measure real usability journey from cold signed-out browser to first readable result.

Records wall-clock milliseconds, clicks, and keystrokes per step, saving screenshots
under docs/evidence/design01/cycle8/journey/ and JSON metrics.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

OUT_DIR = os.path.join(ROOT, "docs", "evidence", "design01", "cycle8", "journey")
ISOLATED = os.path.join(ROOT, "scratchpad", "r180_journey_data")
WORKSPACE = os.path.join(ISOLATED, "workspace")
PROJECT_COPY = os.path.join(WORKSPACE, "sample_project")
SAMPLE_SRC = os.path.join(ROOT, "examples", "sample_project")

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
os.environ["CHAOSMIND_ANALYSIS_ROOT"] = WORKSPACE

from playwright.sync_api import sync_playwright  # noqa: E402
from chaosmind.collab.server import create_server  # noqa: E402


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "before"
    if os.path.isdir(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(WORKSPACE)
    shutil.copytree(SAMPLE_SRC, PROJECT_COPY)
    os.makedirs(OUT_DIR, exist_ok=True)

    httpd, _ = create_server(
        db_path=os.path.join(ISOLATED, "platform.db"),
        storage_dir=os.path.join(ISOLATED, "uploads"),
        host="127.0.0.1",
        port=0,
    )
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    steps = []
    total_clicks = 0
    total_keys = 0

    def record(name: str, t0: float, clicks: int, keys: int, note: str = ""):
        nonlocal total_clicks, total_keys
        ms = round((time.perf_counter() - t0) * 1000, 1)
        total_clicks += clicks
        total_keys += keys
        steps.append({"step": name, "ms": ms, "clicks": clicks, "keystrokes": keys, "note": note})
        print(f"[{mode}] {name}: {ms} ms, clicks={clicks}, keys={keys} {note}")

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1366, "height": 768})
            page = ctx.new_page()

            # Step 1: Cold open app
            t_start = time.perf_counter()
            t0 = t_start
            page.goto(base + "/")
            page.wait_for_selector("#auth-screen:not([hidden])", timeout=15000)
            record("Open app (cold signed-out)", t0, 0, 0)
            page.screenshot(path=os.path.join(OUT_DIR, f"{mode}-01-signin.png"), full_page=False)

            # Step 2: Sign up
            t0 = time.perf_counter()
            u, em, dn, pw_txt = "journey", "journey@example.com", "Journey User", "Password123!"
            page.locator("#register-form input[name='username']").click()
            page.keyboard.type(u)
            page.locator("#register-form input[name='email']").click()
            page.keyboard.type(em)
            page.locator("#register-form input[name='display_name']").click()
            page.keyboard.type(dn)
            page.locator("#register-form input[name='password']").click()
            page.keyboard.type(pw_txt)
            page.locator("#register-form button[type='submit']").click()
            if mode == "before":
                # Before fix: register lands on #verify-email-form with no Continue button,
                # forcing Back to sign in + typing credentials a second time.
                page.wait_for_selector("#verify-email-form:not(.hidden)", timeout=15000)
                page.screenshot(path=os.path.join(OUT_DIR, f"{mode}-01b-verify-deadend.png"), full_page=False)
                page.click("#verify-email-cancel")
                page.wait_for_selector("#login-form:not(.hidden)", timeout=15000)
                page.locator("#login-form input[name='identifier']").click()
                page.keyboard.type(u)
                page.locator("#login-form input[name='password']").click()
                page.keyboard.type(pw_txt)
                page.locator("#login-form button[type='submit']").click()
                page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
                page.wait_for_selector("#home-empty:not(.hidden)", timeout=15000)
                record("Sign up (+ re-sign-in dead end)", t0, 9, len(u) * 2 + len(em) + len(dn) + len(pw_txt) * 2,
                       "had to click Back to sign in and re-enter credentials")
            else:
                page.wait_for_selector("#verify-email-continue:not(.hidden)", timeout=15000)
                page.screenshot(path=os.path.join(OUT_DIR, f"{mode}-01b-verify-continue.png"), full_page=False)
                page.click("#verify-email-continue")
                page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
                page.wait_for_selector("#home-empty:not(.hidden)", timeout=15000)
                record("Sign up (+ Continue to workspace)", t0, 6, len(u) + len(em) + len(dn) + len(pw_txt),
                       "one click into workspace with active session")
            page.screenshot(path=os.path.join(OUT_DIR, f"{mode}-02-home.png"), full_page=False)

            # Step 3: Create a project
            t0 = time.perf_counter()
            pname = "Sample Audit"
            page.click(".sidebar .nav-item[data-view='projects']")
            page.wait_for_selector("#view-projects:not(.hidden)", timeout=15000)
            page.locator("#create-project-form input[name='name']").click()
            page.keyboard.type(pname)
            page.locator("#create-project-form button[type='submit']").click()
            page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
            record("Create project", t0, 3, len(pname))

            # Step 4: Pick an operation
            t0 = time.perf_counter()
            page.click(".sidebar .nav-item[data-view='operations']")
            page.wait_for_selector("#view-operations:not(.hidden)", timeout=15000)
            page.wait_for_function("() => document.querySelectorAll('#ops-catalogue .op-card').length > 0", timeout=15000)
            page.locator("#ops-catalogue .op-card[data-operation='project.structure.summary']").click()
            page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
            page.wait_for_function("() => document.querySelectorAll('#operation-project option').length > 1", timeout=15000)
            record("Pick operation", t0, 2, 0, "Project structure summary")

            # Step 5: Fill the request
            t0 = time.perf_counter()
            proj_selected = page.evaluate("() => document.getElementById('operation-project').value")
            fill_clicks = 0
            if not proj_selected:
                proj_val = page.evaluate("() => { const o = Array.from(document.querySelectorAll('#operation-project option')).find(x => x.value); return o ? o.value : ''; }")
                page.select_option("#operation-project", proj_val)
                fill_clicks += 1
            page.locator("#op-field-root").click()
            page.keyboard.type(PROJECT_COPY)
            fill_clicks += 1
            record("Fill request", t0, fill_clicks, len(PROJECT_COPY),
                   "project preselected" if proj_selected else "had to pick project manually")
            page.screenshot(path=os.path.join(OUT_DIR, f"{mode}-03-operation-filled.png"), full_page=False)

            # Step 6: Start the run
            t0 = time.perf_counter()
            page.click("#operation-run")
            page.wait_for_selector("#operation-live .live-status-row .badge", timeout=15000)
            record("Start run", t0, 1, 0)

            # Step 7: Wait for completion
            t0 = time.perf_counter()
            page.wait_for_selector("#operation-open-result", timeout=30000)
            record("Wait for result", t0, 0, 0)

            # Step 8: Open the result
            t0 = time.perf_counter()
            page.click("#operation-open-result")
            page.wait_for_selector("#view-result:not(.hidden)", timeout=15000)
            page.wait_for_function("() => document.getElementById('result-body').textContent.length > 20", timeout=15000)
            record("Open result", t0, 1, 0)
            page.screenshot(path=os.path.join(OUT_DIR, f"{mode}-04-result.png"), full_page=False)

            total_ms = round((time.perf_counter() - t_start) * 1000, 1)
            browser.close()
    finally:
        httpd.shutdown()
        time.sleep(0.2)

    out = {
        "mode": mode,
        "steps": steps,
        "total_ms": total_ms,
        "total_clicks": total_clicks,
        "total_keystrokes": total_keys,
    }
    with open(os.path.join(OUT_DIR, f"metrics-{mode}.json"), "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2)
    print(f"[{mode}] TOTAL: {total_ms} ms, clicks={total_clicks}, keystrokes={total_keys}")


if __name__ == "__main__":
    main()
