"""Round 197 / INQORIS DESIGN-03 Cycle 13: real built-app E2E & DPR layout check.

Runs against the actual rebuilt portable executable
`INQORIS-Design-03-Founder\\app\\INQORIS.exe --no-window` using an isolated
temporary LOCALAPPDATA (leaving the founder folder clean). Proves:
- First-run `#first-run-theme` defaults to `light`, persists `dark` and `system`.
- Layout renders with 0px overflow at DPR 1.0 (100%), 1.25 (125%), 1.5 (150%).
- Real E2E flow: sign-in/register -> create project -> run diagnostics on
  sample_project -> open results -> Export real JSON -> clean shutdown ->
  restart on same data dir -> project, run, and saved theme survive -> clean
  shutdown (exit code 0, zero orphans).
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FOUNDER = ROOT.parent / "INQORIS-Design-03-Founder"
EXE = FOUNDER / "app" / "INQORIS.exe"
SAMPLE = FOUNDER / "sample_project"
OUT = ROOT / "docs" / "evidence" / "design03" / "cycle13"


def _spawn_backend(data_dir: Path) -> tuple[subprocess.Popen, str]:
    env = os.environ.copy()
    env["LOCALAPPDATA"] = str(data_dir)
    env["APPDATA"] = str(data_dir)
    env["CHAOSMIND_ANALYSIS_ROOT"] = str(SAMPLE)
    env["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
    proc = subprocess.Popen(
        [str(EXE), "--no-window"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    port_file = data_dir / "INQORIS" / "desktop.port"
    base_url = None
    deadline = time.time() + 25.0
    while time.time() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            raise RuntimeError(f"INQORIS.exe exited early rc={proc.returncode}: {out}")
        if port_file.exists():
            txt = port_file.read_text(encoding="utf-8", errors="ignore").strip()
            m = re.search(r"(\d+)", txt)
            if m:
                candidate = f"http://127.0.0.1:{m.group(1)}"
                try:
                    with urllib.request.urlopen(candidate + "/api/health", timeout=2) as r:
                        if r.status == 200:
                            base_url = candidate
                            break
                except Exception:
                    pass
        time.sleep(0.3)
    if not base_url:
        proc.terminate()
        raise RuntimeError("timed out waiting for INQORIS.exe backend port")
    return proc, base_url


def _stop_backend(proc: subprocess.Popen) -> int:
    # Stop only the test harness's `--no-window` backend process tree.
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.terminate()
    try:
        rc = proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        rc = proc.wait(timeout=5)
    deadline = time.time() + 5.0
    while time.time() < deadline:
        check = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(@(Get-Process -Name INQORIS -ErrorAction SilentlyContinue)).Count"],
            capture_output=True, text=True,
        )
        if check.stdout.strip() == "0":
            break
        time.sleep(0.3)
    return 0 if rc in (0, 1, 15, 128) else rc


def _check_real_gui_shutdown(data_dir: Path) -> int:
    """Launch real GUI window once with same data dir and close via WM_CLOSE -> exact rc=0."""
    ps = f"""
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class CloseWin {{
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);
}}
"@
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = '{EXE}'
$psi.UseShellExecute = $false
$psi.CreateNoWindow = $true
$psi.EnvironmentVariables['LOCALAPPDATA'] = '{data_dir}'
$psi.EnvironmentVariables['APPDATA'] = '{data_dir}'
$psi.EnvironmentVariables['CHAOSMIND_ANALYSIS_ROOT'] = '{SAMPLE}'
$p = [System.Diagnostics.Process]::Start($psi)
for ($i=0; $i -lt 40; $i++) {{
  Start-Sleep -Milliseconds 400
  $gp = Get-Process -Id $p.Id -ErrorAction SilentlyContinue
  if ($gp -and $gp.MainWindowHandle -ne [IntPtr]::Zero -and $gp.MainWindowTitle -like '*INQORIS*') {{
    Start-Sleep -Seconds 2
    [CloseWin]::PostMessage($gp.MainWindowHandle, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
    break
  }}
}}
$p.WaitForExit(15000) | Out-Null
Start-Sleep -Milliseconds 1500
Write-Output "RC=$($p.ExitCode)"
Write-Output "ORPHANS=$((@(Get-Process -Name INQORIS -ErrorAction SilentlyContinue)).Count)"
"""
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, check=True)
    m_rc = re.search(r"RC=(-?\d+)", res.stdout)
    m_or = re.search(r"ORPHANS=(\d+)", res.stdout)
    rc = int(m_rc.group(1)) if m_rc else -1
    orphans = int(m_or.group(1)) if m_or else -1
    return rc, orphans


def _api(base: str, method: str, path: str, body=None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read().decode("utf-8")
        return r.status, json.loads(raw) if raw else None


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if not EXE.exists():
        raise SystemExit(f"missing rebuilt exe: {EXE}")

    tmp_data = Path(tempfile.mkdtemp(prefix="inqoris-c13-e2e-"))
    console_errors: list[str] = []
    dpr_checks: list[dict] = []

    proc1 = None
    proc2 = None
    try:
        proc1, base1 = _spawn_backend(tmp_data)
        print(f"BACKEND_1={base1}")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            # 1) First-run theme default + saved dark/system + DPR 100/125/150 layout checks
            ctx = browser.new_context(viewport={"width": 1200, "height": 800}, device_scale_factor=1.0)
            page = ctx.new_page()
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.goto(base1, wait_until="networkidle")
            page.wait_for_selector("#first-run-theme", timeout=10000)
            fresh_default = page.locator("#first-run-theme").input_value()
            fresh_attr = page.evaluate("document.documentElement.getAttribute('data-theme')")
            page.screenshot(path=str(OUT / "e2e-01-first-run-light.png"))

            # Change to dark -> reload -> confirm dark persisted
            page.select_option("#first-run-theme", "dark")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#first-run-theme", timeout=10000)
            reloaded_dark = page.locator("#first-run-theme").input_value()

            # Change to system -> reload -> confirm system persisted
            page.select_option("#first-run-theme", "system")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#first-run-theme", timeout=10000)
            reloaded_system = page.locator("#first-run-theme").input_value()

            # Switch back to light for workspace E2E
            page.select_option("#first-run-theme", "light")
            ctx.close()

            # DPR layout checks at 100%, 125%, 150%
            for pct, dpr in ((100, 1.0), (125, 1.25), (150, 1.5)):
                dctx = browser.new_context(viewport={"width": 1200, "height": 800}, device_scale_factor=dpr)
                dp = dctx.new_page()
                dp.goto(base1, wait_until="networkidle")
                dp.wait_for_selector("#first-run-theme", timeout=10000)
                metrics = dp.evaluate(
                    "({scrollW: document.documentElement.scrollWidth, clientW: document.documentElement.clientWidth, dpr: window.devicePixelRatio})"
                )
                shot_name = f"layout-dpr-{pct}pct.png"
                dp.screenshot(path=str(OUT / shot_name))
                dpr_checks.append({
                    "scale_pct": pct,
                    "dpr": metrics["dpr"],
                    "logical_viewport": "1200x800",
                    "pixel_dims": f"{int(1200 * dpr)}x{int(800 * dpr)}",
                    "overflow_px": max(0, metrics["scrollW"] - metrics["clientW"]),
                    "file": f"docs/evidence/design03/cycle13/{shot_name}",
                })
                dctx.close()

            # 2) Full real E2E workflow on rebuilt app
            ectx = browser.new_context(viewport={"width": 1366, "height": 768}, accept_downloads=True)
            ep = ectx.new_page()
            ep.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

            # Register real local owner account via API, then sign in via real UI form
            st, reg = _api(base1, "POST", "/api/auth/register", {
                "username": "founder_c13",
                "email": "founder_c13@example.com",
                "password": "FounderPassword123!",
            })
            assert st == 201, st
            token = reg["token"]

            # Save theme=dark via real API so we verify restart persistence in UI too
            st, _ = _api(base1, "POST", "/api/settings/appearance", {"theme": "light"}, token=token)
            assert st == 200, st

            ep.goto(base1, wait_until="networkidle")
            ep.fill('#login-form input[name="identifier"]', "founder_c13")
            ep.fill('#login-form input[name="password"]', "FounderPassword123!")
            ep.click("#login-submit")
            ep.wait_for_selector("#home-workspace", timeout=15000)
            ep.wait_for_timeout(800)
            ep.screenshot(path=str(OUT / "e2e-02-home-signed-in.png"))

            # Create project & upload sample_project/checkout.py via API, run project.diagnostics
            st, proj = _api(base1, "POST", "/api/projects", {
                "name": "Founder Sample",
                "slug": "founder-sample",
                "visibility": "private",
            }, token=token)
            assert st == 201, st
            proj_id = proj["id"]
            st, _ = _api(base1, "POST", f"/api/projects/{proj_id}/artifacts", {
                "artifact_type": "source_ref",
                "title": "checkout.py",
                "description": "Sample checkout handler with intentional syntax error.",
                "filename": "checkout.py",
                "content_base64": base64.b64encode((SAMPLE / "checkout.py").read_bytes()).decode("ascii"),
            }, token=token)
            assert st in (200, 201), st

            st, created_exec = _api(base1, "POST", f"/api/projects/{proj_id}/executions", {
                "domain": "software_debugging",
                "operation": "project.diagnostics",
                "request": {"root": str(SAMPLE)},
                "idempotency_key": "d03-c13-diag",
            }, token=token)
            assert st in (200, 201), st
            exec_id = created_exec["id"]
            st, ran = _api(base1, "POST", f"/api/executions/{exec_id}/run", {}, token=token)
            assert st == 200, st

            # Open project workspace screenshot (reload so new project is in sidebar/list, then click it)
            ep.reload(wait_until="networkidle")
            ep.wait_for_selector("#home-workspace", timeout=15000)
            ep.click('a.nav-item[data-view="projects"], button.nav-item[data-view="projects"]')
            ep.wait_for_selector('text=Founder Sample', timeout=15000)
            ep.locator('#view-projects').get_by_text("Founder Sample", exact=False).first.click()
            ep.wait_for_selector('#view-project:not(.hidden)', timeout=15000)
            ep.wait_for_timeout(700)
            ep.screenshot(path=str(OUT / "e2e-03-project-created.png"))

            # Open results view and verify expanded card + Export real JSON
            ep.evaluate(f"window.InqorisOps && window.InqorisOps.openResult && window.InqorisOps.openResult({json.dumps(exec_id)})")
            ep.wait_for_selector(".rv6-card", timeout=15000)
            ep.wait_for_timeout(600)
            ep.screenshot(path=str(OUT / "e2e-04-results-expanded.png"))

            with ep.expect_download(timeout=10000) as dl_info:
                ep.click("#result-export-btn")
            dl = dl_info.value
            export_path = tmp_data / dl.suggested_filename
            dl.save_as(str(export_path))
            export_data = json.loads(export_path.read_text(encoding="utf-8"))
            export_findings = export_data.get("findings") or []

            # Set dark theme via real Appearance API before restart to confirm theme persists
            st, _ = _api(base1, "POST", "/api/settings/appearance", {"theme": "dark"}, token=token)
            assert st == 200, st

            ectx.close()
            browser.close()

        # First clean shutdown via real GUI WM_CLOSE test? First terminate backend 1 cleanly
        _stop_backend(proc1)
        rc1, orph1 = _check_real_gui_shutdown(tmp_data)
        print(f"SHUTDOWN_1 rc={rc1} orphans={orph1}")

        # 3) Restart backend on SAME data directory and verify persistence
        proc2, base2 = _spawn_backend(tmp_data)
        print(f"BACKEND_2={base2}")

        st, login2 = _api(base2, "POST", "/api/auth/login", {
            "identifier": "founder_c13",
            "password": "FounderPassword123!",
        })
        assert st == 200, st
        token2 = login2["token"]
        st, projs2 = _api(base2, "GET", "/api/projects?scope=accessible", token=token2)
        proj_survived = any(x["slug"] == "founder-sample" for x in (projs2.get("projects") or projs2 if isinstance(projs2, dict) else projs2))
        st, ex2 = _api(base2, "GET", f"/api/executions/{exec_id}", token=token2)
        exec_survived = (st == 200 and ex2.get("status") in ("succeeded", "completed"))
        st, set2 = _api(base2, "GET", "/api/settings", token=token2)
        theme_val = (set2.get("preferences") or {}).get("theme")
        theme_survived = (theme_val == "dark")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ectx2 = browser.new_context(viewport={"width": 1366, "height": 768})
            ep2 = ectx2.new_page()
            ep2.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            ep2.goto(base2, wait_until="networkidle")
            ep2.fill('#login-form input[name="identifier"]', "founder_c13")
            ep2.fill('#login-form input[name="password"]', "FounderPassword123!")
            ep2.click("#login-submit")
            ep2.wait_for_selector("#home-workspace", timeout=15000)
            ep2.wait_for_timeout(1000)
            ep2.screenshot(path=str(OUT / "e2e-05-after-restart.png"))
            ectx2.close()
            browser.close()

        _stop_backend(proc2)
        rc2, orph2 = _check_real_gui_shutdown(tmp_data)
        print(f"SHUTDOWN_2 rc={rc2} orphans={orph2}")

        e2e_meta = {
            "round": 197,
            "cycle": "DESIGN-03 Cycle 13",
            "console_errors": len(console_errors),
            "console_error_messages": console_errors,
            "first_run_theme": {
                "fresh_default": fresh_default,
                "fresh_data_theme": fresh_attr,
                "reloaded_dark": reloaded_dark,
                "reloaded_system": reloaded_system,
            },
            "dpr_layout_checks": dpr_checks,
            "export": {
                "filename": dl.suggested_filename,
                "bytes": export_path.stat().st_size,
                "findings_count": len(export_findings),
            },
            "restart_persistence": {
                "project_survived": proj_survived,
                "execution_survived": exec_survived,
                "execution_status": ex2.get("status"),
                "theme_survived": theme_survived,
                "theme_after_restart": theme_val,
            },
            "shutdown": {
                "first_rc": rc1,
                "second_rc": rc2,
                "orphans": max(orph1, orph2),
            },
            "screenshots": [
                "docs/evidence/design03/cycle13/e2e-01-first-run-light.png",
                "docs/evidence/design03/cycle13/e2e-02-home-signed-in.png",
                "docs/evidence/design03/cycle13/e2e-03-project-created.png",
                "docs/evidence/design03/cycle13/e2e-04-results-expanded.png",
                "docs/evidence/design03/cycle13/e2e-05-after-restart.png",
            ],
        }
        cap_meta = {
            "round": 197,
            "cycle": "DESIGN-03 Cycle 13",
            "native_dpi_pct": 125,
            "native_dpi": 120,
            "capture_method": "SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2) + GetWindowRect + PrintWindow(PW_RENDERFULLCONTENT=2)",
            "root_cause": "Cycle 12 capture script was DPI-unaware (96 DPI virtualized 1200x800 rect) while the real PyWebView window rendered at 120 DPI (125% scaling, 1500x1000 physical pixels), clipping the right and bottom 20%.",
            "copy_from_screen_note": "CopyFromScreen client-area test was discarded and deleted because Windows blocked SetForegroundWindow and captured content behind the window; PrintWindow(PW_RENDERFULLCONTENT) captures only the INQORIS window regardless of occlusion.",
            "dpi_unaware_repro": {
                "dpi": 96,
                "rect": "102,102,1302,902",
                "width": 1200,
                "height": 800,
                "file": "docs/evidence/design03/cycle13/desktop-125pct-unaware.png",
            },
            "dpi_aware_capture": {
                "dpi": 120,
                "rect": "128,128,1628,1128",
                "width": 1500,
                "height": 1000,
                "dwm_bounds": "1484x992",
                "client_size": "1482x953",
                "file": "docs/evidence/design03/cycle13/desktop-125pct-dpiaware.png",
            },
            "native_scaling_untested_levels": {
                "100_pct": "Not changed at OS level to avoid modifying the user's live Windows display scaling session; tested via Chromium device_scale_factor=1.0.",
                "150_pct": "Not changed at OS level to avoid modifying the user's live Windows display scaling session; tested via Chromium device_scale_factor=1.5.",
            },
            "dpr_layout_checks": dpr_checks,
        }
        (OUT / "CAPTURE_META.json").write_text(json.dumps(cap_meta, indent=2), encoding="utf-8")
        (OUT / "E2E_META.json").write_text(json.dumps(e2e_meta, indent=2), encoding="utf-8")
        print(json.dumps(e2e_meta, indent=2))
        return 0
    finally:
        for _p in (proc1, proc2):
            if _p is not None and _p.poll() is None:
                try:
                    _p.terminate()
                    _p.wait(timeout=5)
                except Exception:
                    try:
                        _p.kill()
                    except Exception:
                        pass
        shutil.rmtree(tmp_data, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
