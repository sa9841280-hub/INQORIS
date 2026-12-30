import argparse
import ctypes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(0)
except Exception:
    pass
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVIDENCE = os.path.join(ROOT, "docs", "evidence", "round166")
SCRATCH = os.path.join(ROOT, "scratchpad")
ISOLATED = os.path.join(SCRATCH, "round166_data")
SEED = os.path.join(SCRATCH, "debugapi2_data")
STORAGE = os.path.join(ISOLATED, "INQORIS", "webview")
CONTEXT_PATH = os.path.join(SCRATCH, "round166_context.json")
MAIN_META = os.path.join(SCRATCH, "round166_main_meta.json")
WORKER_META = os.path.join(SCRATCH, "round166_worker_meta.json")
RESTART_META = os.path.join(SCRATCH, "round166_restart_meta.json")
RECHECK_META = os.path.join(SCRATCH, "round166_recheck_meta.json")

USER = "dbguser3"
PASSWORD = "DbgPass123!"

user32 = ctypes.windll.user32


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_KEYUP = 0x0002
VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort),
                ("wParamH", ctypes.c_ushort)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _U)]


def send_input(inputs):
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def set_cursor(x, y):
    user32.SetCursorPos(int(x), int(y))


def mouse_click():
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi.dwFlags = MOUSEEVENTF_LEFTDOWN
    send_input([inp])
    time.sleep(0.05)
    inp2 = INPUT(type=INPUT_MOUSE)
    inp2.mi.dwFlags = MOUSEEVENTF_LEFTUP
    send_input([inp2])


def mouse_wheel(delta):
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi.dwFlags = MOUSEEVENTF_WHEEL
    inp.mi.mouseData = ctypes.c_ulong(int(delta) & 0xFFFFFFFF)
    send_input([inp])


def send_text(text):
    for ch in text:
        down = INPUT(type=INPUT_KEYBOARD)
        down.ki.wScan = ord(ch)
        down.ki.dwFlags = KEYEVENTF_UNICODE
        up = INPUT(type=INPUT_KEYBOARD)
        up.ki.wScan = ord(ch)
        up.ki.dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP
        send_input([down, up])
        time.sleep(0.01)


def send_vk(vk):
    down = INPUT(type=INPUT_KEYBOARD)
    down.ki.wVk = vk
    up = INPUT(type=INPUT_KEYBOARD)
    up.ki.wVk = vk
    up.ki.dwFlags = KEYEVENTF_KEYUP
    send_input([down, up])


def foreground_ok(hwnd):
    return user32.GetForegroundWindow() == hwnd


def ensure_foreground(hwnd, record):
    if foreground_ok(hwnd):
        record["foreground_ok_before"] = True
        return True
    record["foreground_ok_before"] = False
    for _ in range(6):
        user32.ShowWindow(hwnd, 9)
        user32.BringWindowToTop(hwnd)
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0003)
        user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0003)
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.4)
        if foreground_ok(hwnd):
            break
    ok = foreground_ok(hwnd)
    record["foreground_fixed"] = True
    record["foreground_ok_after_fix"] = ok
    return ok


def client_to_screen(hwnd, x, y):
    pt = POINT(int(x), int(y))
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y


def move_window_onscreen(hwnd):
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    before = {"left": rect.left, "top": rect.top,
              "right": rect.right, "bottom": rect.bottom}
    user32.SetWindowPos(hwnd, 0, 40, 20, 0, 0, 0x0001 | 0x0004)
    time.sleep(0.3)
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    after = {"left": rect.left, "top": rect.top,
             "right": rect.right, "bottom": rect.bottom}
    origin = client_to_screen(hwnd, 0, 0)
    return {"before": before, "after": after, "client_origin": [origin[0], origin[1]],
            "screen": [user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)]}


def element_rect(window, selector):
    js = ("(() => { const e=document.querySelector(%s); if(!e) return null; "
          "const r=e.getBoundingClientRect(); return {left:r.left,top:r.top,width:r.width,height:r.height}; })()"
          % json.dumps(selector))
    return window.evaluate_js(js)


def measure_union(window, selectors):
    js = ("(() => { const sels=%s; const rects=sels.map(s => { const e=document.querySelector(s); "
          "if(!e) return null; const r=e.getBoundingClientRect(); "
          "return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height}; }); "
          "if (rects.some(r => !r || r.width===0 || r.height===0)) return null; "
          "const top=Math.min(...rects.map(r=>r.top)); const bottom=Math.max(...rects.map(r=>r.bottom)); "
          "const left=Math.min(...rects.map(r=>r.left)); const right=Math.max(...rects.map(r=>r.right)); "
          "return {top:top,bottom:bottom,left:left,right:right,width:right-left,height:bottom-top,"
          "innerWidth:window.innerWidth,innerHeight:window.innerHeight,scrollY:window.scrollY,rects:rects}; })()"
          % json.dumps(selectors))
    return window.evaluate_js(js)


def fits_in_view(r, margin=2.0, top_margin=2.0):
    return bool(r) and r["top"] >= top_margin and r["bottom"] <= r["innerHeight"] - margin and \
        r["left"] >= margin and r["right"] <= r["innerWidth"] - margin


def scroll_union_until_fit(window, hwnd, selectors, dpr, record, max_steps=60, top_margin=2.0, wheel_step=240):
    r = measure_union(window, selectors)
    if r:
        sx, sy = client_to_screen(hwnd, (r["innerWidth"] / 2.0) * dpr,
                                  (r["innerHeight"] / 2.0) * dpr)
    else:
        sx, sy = client_to_screen(hwnd, 492 * dpr, 330 * dpr)
    set_cursor(sx, sy)
    time.sleep(0.2)
    steps = 0
    while steps < max_steps and r is not None and not fits_in_view(r, top_margin=top_margin):
        if r["height"] > r["innerHeight"] - top_margin - 2.0:
            break
        if r["bottom"] > r["innerHeight"] - 2.0:
            mouse_wheel(-wheel_step)
        elif r["top"] < top_margin:
            mouse_wheel(wheel_step)
        else:
            break
        time.sleep(0.25)
        steps += 1
        r = measure_union(window, selectors)
    record["wheel_steps"] = steps
    record["fit"] = r
    record["fit_ok"] = fits_in_view(r, top_margin=top_margin)
    return record["fit_ok"]


def click_selector(window, hwnd, selector, dpr, record):
    r = element_rect(window, selector)
    if not r:
        return False, None
    cx = (r["left"] + r["width"] / 2.0) * dpr
    cy = (r["top"] + r["height"] / 2.0) * dpr
    sx, sy = client_to_screen(hwnd, cx, cy)
    set_cursor(sx, sy)
    time.sleep(0.2)
    mouse_click()
    time.sleep(0.35)
    info = {"selector": selector, "css": r, "screen": [sx, sy]}
    record["coordinates"] = info
    return True, info


def clear_and_type(window, hwnd, selector, text, dpr, record, backspaces=24):
    click_selector(window, hwnd, selector, dpr, record)
    time.sleep(0.2)
    for _ in range(backspaces):
        send_vk(VK_BACK)
    send_text(text)
    time.sleep(0.3)


def capture(hwnd, name):
    os.makedirs(EVIDENCE, exist_ok=True)
    out = os.path.join(EVIDENCE, name)
    helper = os.path.join(ROOT, "scripts", "capture_printwindow.ps1")
    subprocess.run([
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", helper, "-Hwnd", str(hwnd), "-Out", out
    ], check=True, capture_output=True, text=True)
    return out


def wait_js(window, js, timeout=20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if window.evaluate_js(js):
                return True
        except Exception:
            pass
        time.sleep(0.25)
    return False


def wait_ready(window):
    wait_js(window, "document.readyState === 'complete'", timeout=30)
    time.sleep(1.0)


def ui_state(window, strip="#executions-tab-strip"):
    return window.evaluate_js(
        "(() => { "
        "const strip=document.querySelector(%s); "
        "const tabEls=strip ? [...strip.querySelectorAll('button[data-tab-id]')] : []; "
        "const active=strip ? strip.querySelector('button[data-tab-id][aria-selected=\"true\"]') : null; "
        "const rows=[...document.querySelectorAll('#executions-body tr')].map(tr => ({"
        "id: tr.children[0] ? tr.children[0].textContent.trim() : '', "
        "operation: tr.children[1] ? tr.children[1].textContent.trim() : '', "
        "status: tr.children[2] ? tr.children[2].textContent.trim() : ''})); "
        "const detail=document.getElementById('execution-detail'); "
        "const ep=document.getElementById('executions-project'); "
        "const cp=document.getElementById('execution-create-project'); "
        "return {"
        "tab_ids: tabEls.map(b => b.getAttribute('data-tab-id')), "
        "tab_names: tabEls.map(b => b.textContent.trim()), "
        "active_tab_id: active ? active.getAttribute('data-tab-id') : null, "
        "active_tab_name: active ? active.textContent.trim() : null, "
        "executions_project: ep ? ep.value : null, "
        "create_project: cp ? cp.value : null, "
        "rows: rows, "
        "body_text: (document.getElementById('executions-body') || {}).textContent || '', "
        "detail_hidden: detail ? detail.classList.contains('hidden') : null, "
        "detail_text: detail ? detail.textContent.slice(0, 300) : '', "
        "view_executions_hidden: document.getElementById('view-executions') ? "
        "document.getElementById('view-executions').classList.contains('hidden') : null, "
        "create_message: (document.getElementById('execution-create-message') || {}).textContent || '', "
        "innerWidth: window.innerWidth, innerHeight: window.innerHeight, "
        "outerWidth: window.outerWidth, outerHeight: window.outerHeight, "
        "localStorage_tabs: localStorage.getItem('chaosmind_project_tabs')"
        "}; })()" % json.dumps(strip))


def ui_tab_state(window, strip):
    return window.evaluate_js(
        "(() => { "
        "const strip=document.querySelector(%s); "
        "const tabEls=strip ? [...strip.querySelectorAll('button[data-tab-id]')] : []; "
        "const active=strip ? strip.querySelector('button[data-tab-id][aria-selected=\"true\"]') : null; "
        "return {tab_ids: tabEls.map(b => b.getAttribute('data-tab-id')), "
        "tab_names: tabEls.map(b => b.textContent.trim()), "
        "active_tab_id: active ? active.getAttribute('data-tab-id') : null, "
        "strip_hidden: strip ? strip.classList.contains('hidden') : null}; })()"
        % json.dumps(strip))


def api_json(base, method, path, body=None, token=None, desktop_token=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if desktop_token:
        req.add_header("X-Inqoris-Desktop-Session", desktop_token)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def start_launcher():
    os.environ["LOCALAPPDATA"] = ISOLATED
    os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
    sys.path.insert(0, os.path.join(ROOT, "src"))
    from chaosmind.desktop.launcher import Launcher
    launcher = Launcher(no_window=True, health_timeout=30.0)
    thread = threading.Thread(target=launcher.run, daemon=True)
    thread.start()
    deadline = time.time() + 40
    while time.time() < deadline and (launcher.port is None or launcher.desktop_token is None):
        time.sleep(0.25)
    if launcher.port is None:
        raise SystemExit("backend did not start")
    base = "http://127.0.0.1:%d" % launcher.port
    return launcher, thread, base


def stop_launcher(launcher, thread):
    try:
        launcher.stop()
    except Exception:
        pass
    try:
        thread.join(timeout=5)
    except Exception:
        pass


def api_login(base, desktop_token):
    status, data = api_json(base, "POST", "/api/auth/login",
                            {"identifier": USER, "password": PASSWORD},
                            desktop_token=desktop_token)
    if status != 200:
        raise RuntimeError("login failed: %s %s" % (status, data))
    return data["token"]


def ui_login(window, hwnd, dpr, record):
    ensure_foreground(hwnd, record)
    ident_sel = "#login-form input[name='identifier']"
    pass_sel = "#login-form input[name='password']"
    active_js = "document.activeElement ? (document.activeElement.name || document.activeElement.id) : ''"
    ident = None
    for attempt in range(4):
        ensure_foreground(hwnd, record)
        scroll_union_until_fit(window, hwnd, [ident_sel], dpr, record, top_margin=80)
        click_selector(window, hwnd, ident_sel, dpr, record)
        time.sleep(0.25)
        active = window.evaluate_js(active_js)
        for _ in range(len(USER) + 12):
            send_vk(VK_BACK)
        time.sleep(0.1)
        send_text(USER)
        time.sleep(0.3)
        actual = window.evaluate_js(
            "document.querySelector(%s) ? document.querySelector(%s).value : null"
            % (json.dumps(ident_sel), json.dumps(ident_sel)))
        ident = {"attempt": attempt + 1, "active": active,
                 "length": len(actual or ""), "exact": actual == USER}
        if actual == USER:
            break
    record["identifier_check"] = ident
    # Move from identifier to password with Tab so an autofill popup cannot cover the click.
    moves = []
    active = window.evaluate_js(active_js)
    for attempt in range(4):
        send_vk(VK_TAB)
        time.sleep(0.25)
        active = window.evaluate_js(active_js)
        value = window.evaluate_js(
            "document.querySelector(%s) ? document.querySelector(%s).value : null"
            % (json.dumps(ident_sel), json.dumps(ident_sel)))
        moves.append({"attempt": attempt + 1, "active": active,
                      "identifier_exact": value == USER})
        if active == "password":
            break
    record["tab_moves"] = moves
    if active != "password":
        ensure_foreground(hwnd, record)
        scroll_union_until_fit(window, hwnd, [pass_sel], dpr, record, top_margin=80)
        click_selector(window, hwnd, pass_sel, dpr, record)
        time.sleep(0.25)
        active = window.evaluate_js(active_js)
    pwd = None
    for attempt in range(4):
        if active != "password":
            ensure_foreground(hwnd, record)
            scroll_union_until_fit(window, hwnd, [pass_sel], dpr, record, top_margin=80)
            click_selector(window, hwnd, pass_sel, dpr, record)
            time.sleep(0.25)
            active = window.evaluate_js(active_js)
        for _ in range(len(PASSWORD) + 12):
            send_vk(VK_BACK)
        time.sleep(0.1)
        send_text(PASSWORD)
        time.sleep(0.3)
        actual = window.evaluate_js(
            "document.querySelector(%s) ? document.querySelector(%s).value : null"
            % (json.dumps(pass_sel), json.dumps(pass_sel)))
        pwd = {"attempt": attempt + 1, "active": active,
               "length": len(actual or ""), "exact": actual == PASSWORD}
        if actual == PASSWORD and active == "password":
            break
    record["password_check"] = pwd
    # Submit with Enter from the password field, then fall back to a click.
    send_vk(VK_RETURN)
    ok = wait_js(window, "!document.getElementById('app-panel').classList.contains('hidden')", 10)
    if not ok:
        ensure_foreground(hwnd, record)
        scroll_union_until_fit(window, hwnd, ["#login-form button[type='submit']"], dpr, record, top_margin=80)
        click_selector(window, hwnd, "#login-form button[type='submit']", dpr, record)
        ok = wait_js(window, "!document.getElementById('app-panel').classList.contains('hidden')", 15)
    time.sleep(1.0)
    record["reached_workspace"] = ok
    record["login_error"] = window.evaluate_js(
        "(document.getElementById('error') ? document.getElementById('error').textContent : '')")
    if not ok:
        record["dom_diag"] = window.evaluate_js(
            "(() => { const q=s => { const e=document.querySelector(s); if(!e) return null; "
            "const r=e.getBoundingClientRect(); return {left:r.left,top:r.top,width:r.width,height:r.height}; }; "
            "return {scrollY: window.scrollY, innerWidth: window.innerWidth, innerHeight: window.innerHeight, "
            "identifier:q('#login-form input[name=\"identifier\"]'), "
            "password:q('#login-form input[name=\"password\"]'), "
            "submit:q('#login-form button[type=\"submit\"]'), "
            "loginError:(document.getElementById('login-error')||{}).textContent||'', "
            "global:(document.getElementById('global-message')||{}).textContent||'', "
            "url: location.href}; })()")
    return ok


def save_meta(meta, path):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, sort_keys=True)
    except Exception:
        pass


def open_project_in_ui(window, hwnd, dpr, slug, name, record):
    ensure_foreground(hwnd, record)
    nav = "button[data-view='projects']"
    record["nav_fit_ok"] = scroll_union_until_fit(window, hwnd, [nav], dpr, record, top_margin=80)
    record["nav_fit"] = record.get("fit")
    record["nav_wheel_steps"] = record.get("wheel_steps")
    click_selector(window, hwnd, nav, dpr, record)
    list_ok = wait_js(window, "document.querySelector('#projects-list button[data-project-slug]') !== null", 20)
    time.sleep(0.5)
    record["projects_list_ok"] = list_ok
    btn = "#projects-list button[data-project-slug=\"%s\"]" % slug
    record["button_exists"] = bool(element_rect(window, btn))
    record["button_fit_ok"] = scroll_union_until_fit(window, hwnd, [btn], dpr, record, top_margin=80)
    record["button_fit"] = record.get("fit")
    record["button_wheel_steps"] = record.get("wheel_steps")
    click_selector(window, hwnd, btn, dpr, record)
    ok = wait_js(window, "(document.querySelector('#project-header h2') && "
                         "document.querySelector('#project-header h2').textContent === %s)"
                         % json.dumps(name), 15)
    time.sleep(0.8)
    record["opened_project"] = name
    record["project_open_ok"] = ok
    record["state_after_open"] = window.evaluate_js(
        "(() => { const nav=document.getElementById('main-tabs'); "
        "const activeNav=nav ? nav.querySelector('button.active') : null; "
        "const strip=document.getElementById('project-tab-strip'); "
        "return {activeNav: activeNav ? activeNav.getAttribute('data-view') : null, "
        "viewProjectHidden: document.getElementById('view-project').classList.contains('hidden'), "
        "viewProjectsHidden: document.getElementById('view-projects').classList.contains('hidden'), "
        "headerText: (document.querySelector('#project-header h2')||{}).textContent||'', "
        "tabIds: strip ? [...strip.querySelectorAll('button[data-tab-id]')].map(b=>b.getAttribute('data-tab-id')) : [], "
        "localStorage: localStorage.getItem('chaosmind_project_tabs')}; })()")
    return ok


def click_tab_and_wait(window, hwnd, dpr, tab_id, strip, record):
    ensure_foreground(hwnd, record)
    sel = "%s button[data-tab-id=\"%s\"]" % (strip, tab_id)
    scroll_union_until_fit(window, hwnd, [sel], dpr, record, top_margin=80)
    click_selector(window, hwnd, sel, dpr, record)
    ok = wait_js(window, "(() => { const s=document.querySelector(%s); "
                         "const b=s ? s.querySelector('button[data-tab-id=\"%s\"][aria-selected=\"true\"]') : null; "
                         "const p=document.getElementById('executions-project'); "
                         "return !!b && p && p.value === %s && "
                         "!document.getElementById('view-executions').classList.contains('hidden'); })()"
                         % (json.dumps(strip), tab_id, json.dumps(tab_id)), 20)
    time.sleep(0.8)
    record["tab_switch_ok"] = ok
    return ok


def start_run_and_wait(window, hwnd, dpr, project_id, record):
    ensure_foreground(hwnd, record)
    wait_js(window, "document.getElementById('execution-create-operation') && "
                    "document.getElementById('execution-create-operation').value !== ''", 15)
    btn = "#execution-create-form button[type='submit']"
    scroll_union_until_fit(window, hwnd, [btn], dpr, record, top_margin=80)
    click_selector(window, hwnd, btn, dpr, record)
    ok = wait_js(window, "(() => { const rows=[...document.querySelectorAll('#executions-body tr')]; "
                         "if (!rows.length) return false; const tr=rows[0]; "
                         "const id=tr.children[0] ? tr.children[0].textContent.trim() : ''; "
                         "const st=tr.children[2] ? tr.children[2].textContent.trim() : ''; "
                         "return /^[0-9a-f-]{36}$/.test(id) && st === 'succeeded'; })()", 25)
    time.sleep(0.8)
    rows = window.evaluate_js(
        "[...document.querySelectorAll('#executions-body tr')].map(tr => ({"
        "id: tr.children[0] ? tr.children[0].textContent.trim() : '', "
        "status: tr.children[2] ? tr.children[2].textContent.trim() : ''}))")
    record["run_rows"] = rows
    record["run_ok"] = ok
    if rows:
        record["execution_id"] = rows[0]["id"]
    record["create_message"] = window.evaluate_js(
        "(document.getElementById('execution-create-message') || {}).textContent || ''")
    record["project_inputs"] = window.evaluate_js(
        "({list: document.getElementById('executions-project').value, "
        "create: document.getElementById('execution-create-project').value})")
    return ok


def capture_state(window, hwnd, name, selectors, dpr, record, strip="#executions-tab-strip", wheel_step=240):
    ensure_foreground(hwnd, record)
    fit_ok = scroll_union_until_fit(window, hwnd, selectors, dpr, record, top_margin=80, wheel_step=wheel_step)
    frame = {"action": record.get("action"), "capture": name, "fit_ok": fit_ok,
             "wheel_steps": record.get("wheel_steps"), "fit": record.get("fit"),
             "state": ui_state(window, strip=strip)}
    capture(hwnd, name)
    record["capture"] = name
    record["capture_state"] = frame
    return frame


def phase_setup():
    if os.path.exists(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(ISOLATED, exist_ok=True)
    os.makedirs(STORAGE, exist_ok=True)
    if os.path.exists(SEED):
        shutil.copytree(SEED, ISOLATED, dirs_exist_ok=True)
    launcher, thread, base = start_launcher()
    try:
        token = api_login(base, launcher.desktop_token)
        projects = {}
        for key, name in (("a", "Round166 Tab A"), ("b", "Round166 Tab B"),
                          ("c", "Round166 Concurrency")):
            status, data = api_json(
                base, "POST", "/api/projects",
                {"name": name, "visibility": "private", "description": "Round 166 proof"},
                token=token, desktop_token=launcher.desktop_token)
            if status != 201:
                raise RuntimeError("project create failed: %s %s" % (status, data))
            projects[key] = {"id": data["id"], "slug": data["slug"], "name": data["name"]}
        context = {"db_path": os.path.join(ISOLATED, "INQORIS", "desktop.db"),
                   "user": USER, "password": PASSWORD, "projects": projects,
                   "window": {"width": 1200, "height": 800},
                   "storage_path": STORAGE}
        with open(CONTEXT_PATH, "w", encoding="utf-8") as f:
            json.dump(context, f, indent=2, sort_keys=True)
        print(json.dumps(context, indent=2, sort_keys=True))
    finally:
        stop_launcher(launcher, thread)


def run_guarded(window, fn, meta, meta_path):
    try:
        fn(window)
    except Exception as exc:
        meta["worker_exception"] = "%s: %s" % (type(exc).__name__, exc)
        raise
    finally:
        try:
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2, sort_keys=True)
        except Exception:
            pass
        try:
            window.destroy()
        except Exception:
            pass


def launch_window(base, worker_fn):
    import webview
    os.makedirs(STORAGE, exist_ok=True)
    window = webview.create_window("INQORIS", base, width=1200, height=800,
                                   min_size=(800, 600))
    webview.start(func=lambda: worker_fn(window), private_mode=False,
                  storage_path=STORAGE)
    return window


def phase_main():
    with open(CONTEXT_PATH, "r", encoding="utf-8") as f:
        ctx = json.load(f)
    a = ctx["projects"]["a"]
    b = ctx["projects"]["b"]
    db_path = ctx["db_path"]
    meta = {"phase": "main", "project_a": a, "project_b": b, "captures": []}
    launcher, thread, base = start_launcher()

    def worker(w):
        wait_ready(w)
        hwnd = user32.FindWindowW(None, "INQORIS")
        dpr = w.evaluate_js("window.devicePixelRatio") or 1
        meta["devicePixelRatio"] = dpr
        meta["window_handle"] = int(hwnd)
        meta["window_placement"] = move_window_onscreen(hwnd)
        meta["inner_size"] = w.evaluate_js(
            "({innerWidth: window.innerWidth, innerHeight: window.innerHeight, outerWidth: window.outerWidth, outerHeight: window.outerHeight})")

        rec = {"action": "login"}
        ui_login(w, hwnd, dpr, rec)
        meta["login"] = rec
        if not rec.get("reached_workspace"):
            meta["error"] = "login failed"
            with open(MAIN_META, "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2, sort_keys=True)
            w.destroy()
            return

        rec = {"action": "open project tab A"}
        open_project_in_ui(w, hwnd, dpr, a["slug"], a["name"], rec)
        meta["open_a"] = rec
        save_meta(meta, MAIN_META)
        if not rec.get("project_open_ok"):
            raise RuntimeError("open project A failed: %s" % json.dumps(rec))

        rec = {"action": "back to projects"}
        ensure_foreground(hwnd, rec)
        back = "#back-to-projects-btn"
        scroll_union_until_fit(w, hwnd, [back], dpr, rec)
        click_selector(w, hwnd, back, dpr, rec)
        wait_js(w, "document.querySelector('#projects-list button[data-project-slug]') !== null", 15)
        time.sleep(0.5)
        meta["back_to_projects"] = rec
        save_meta(meta, MAIN_META)

        rec = {"action": "open project tab B"}
        open_project_in_ui(w, hwnd, dpr, b["slug"], b["name"], rec)
        meta["open_b"] = rec
        save_meta(meta, MAIN_META)
        if not rec.get("project_open_ok"):
            raise RuntimeError("open project B failed: %s" % json.dumps(rec))

        rec = {"action": "switch to tab A operations"}
        click_tab_and_wait(w, hwnd, dpr, a["id"], "#project-tab-strip", rec)
        time.sleep(0.8)
        rec["state_after_switch"] = ui_state(w)
        meta["switch_a_initial"] = rec
        save_meta(meta, MAIN_META)
        if not rec.get("tab_switch_ok"):
            raise RuntimeError("switch to tab A failed: %s" % json.dumps(rec))

        rec = {"action": "start run in tab A"}
        start_run_and_wait(w, hwnd, dpr, a["id"], rec)
        meta["run_a"] = rec
        save_meta(meta, MAIN_META)
        if not rec.get("run_ok"):
            raise RuntimeError("start run in tab A failed: %s" % json.dumps(rec))

        rec = {"action": "capture tab A selected and row A"}
        frame_a = capture_state(w, hwnd, "action-tab-a-selected.png",
                                ["#executions-tab-strip", "#executions-table"], dpr, rec)
        meta["captures"].append(frame_a)
        meta["capture_a"] = rec

        rec = {"action": "capture tab A detail"}
        ensure_foreground(hwnd, rec)
        wait_js(w, "document.getElementById('execution-detail') && "
                   "!document.getElementById('execution-detail').classList.contains('hidden') && "
                   "document.getElementById('execution-detail').textContent.includes('Execution ')",
                15)
        frame_ad = capture_state(w, hwnd, "action-tab-a-detail.png",
                                 ["#execution-detail"], dpr, rec)
        meta["captures"].append(frame_ad)
        meta["capture_a_detail"] = rec

        rec = {"action": "switch to tab B operations"}
        click_tab_and_wait(w, hwnd, dpr, b["id"], "#executions-tab-strip", rec)
        time.sleep(0.8)
        rec["detail_after_switch"] = w.evaluate_js(
            "(() => { const e=document.getElementById('execution-detail'); "
            "return {hidden: e.classList.contains('hidden'), text: e.textContent.slice(0,120)}; })()")
        rec["state_after_switch"] = ui_state(w)
        meta["switch_b_initial"] = rec
        save_meta(meta, MAIN_META)
        if not rec.get("tab_switch_ok"):
            raise RuntimeError("switch to tab B failed: %s" % json.dumps(rec))

        rec = {"action": "start run in tab B"}
        start_run_and_wait(w, hwnd, dpr, b["id"], rec)
        meta["run_b"] = rec
        save_meta(meta, MAIN_META)
        if not rec.get("run_ok"):
            raise RuntimeError("start run in tab B failed: %s" % json.dumps(rec))

        rec = {"action": "capture tab B selected and row B"}
        frame_b = capture_state(w, hwnd, "action-tab-b-selected.png",
                                ["#executions-tab-strip", "#executions-table"], dpr, rec)
        meta["captures"].append(frame_b)
        meta["capture_b"] = rec

        rec = {"action": "capture tab B detail"}
        ensure_foreground(hwnd, rec)
        wait_js(w, "document.getElementById('execution-detail') && "
                   "!document.getElementById('execution-detail').classList.contains('hidden') && "
                   "document.getElementById('execution-detail').textContent.includes('Execution ')",
                15)
        frame_bd = capture_state(w, hwnd, "action-tab-b-detail.png",
                                 ["#execution-detail"], dpr, rec)
        meta["captures"].append(frame_bd)
        meta["capture_b_detail"] = rec

        rec = {"action": "switch back to tab A"}
        click_tab_and_wait(w, hwnd, dpr, a["id"], "#executions-tab-strip", rec)
        time.sleep(1.2)
        expected_a = (meta.get("run_a") or {}).get("execution_id") or ""
        wait_js(w, "(() => { const rows=[...document.querySelectorAll('#executions-body tr')]; "
                   "return rows.length === 1 && rows[0].children[0].textContent.trim() === %s; })()"
                   % json.dumps(expected_a), 10)
        rec["state_after_switch"] = ui_state(w)
        meta["switch_a_again"] = rec
        save_meta(meta, MAIN_META)
        if not rec.get("tab_switch_ok"):
            raise RuntimeError("switch back to tab A failed: %s" % json.dumps(rec))

        rec = {"action": "capture tab A again"}
        frame_aa = capture_state(w, hwnd, "action-tab-a-again.png",
                                 ["#executions-tab-strip", "#executions-table"], dpr, rec)
        meta["captures"].append(frame_aa)
        meta["capture_a_again"] = rec

        rec = {"action": "capture tab A detail restored"}
        ensure_foreground(hwnd, rec)
        wait_js(w, "document.getElementById('execution-detail') && "
                   "!document.getElementById('execution-detail').classList.contains('hidden') && "
                   "document.getElementById('execution-detail').textContent.includes('Execution ')",
                15)
        frame_adr = capture_state(w, hwnd, "action-tab-a-detail-restored.png",
                                  ["#execution-detail"], dpr, rec)
        meta["captures"].append(frame_adr)
        meta["capture_a_detail_restored"] = rec

        # Save ids in context for later phases and evidence checks.
        ctx["execution_a"] = (meta.get("run_a") or {}).get("execution_id")
        ctx["execution_b"] = (meta.get("run_b") or {}).get("execution_id")
        with open(CONTEXT_PATH, "w", encoding="utf-8") as f:
            json.dump(ctx, f, indent=2, sort_keys=True)

        # Settings: concurrency 4 with real clicks.
        rec = {"action": "open settings"}
        settings_btn = "button[data-view='settings']"
        loaded = False
        attempts = []
        for attempt in range(3):
            ensure_foreground(hwnd, rec)
            scroll_union_until_fit(w, hwnd, [settings_btn], dpr, rec, top_margin=80)
            click_selector(w, hwnd, settings_btn, dpr, rec)
            time.sleep(1.5)
            loaded = wait_js(w, "document.getElementById('concurrency_value') !== null", 8)
            try:
                href = w.evaluate_js("window.location.href")
                title = w.evaluate_js("document.title")
            except Exception:
                href = ""
                title = ""
            attempts.append({"attempt": attempt + 1, "loaded": loaded,
                             "href": href, "title": title})
            if loaded:
                break
        rec["attempts"] = attempts
        rec["settings_page_loaded"] = loaded
        meta["open_settings"] = rec
        if not loaded:
            raise RuntimeError("settings page did not load: %s" % attempts)

        rec = {"action": "set worker concurrency to 4"}
        ensure_foreground(hwnd, rec)
        scroll_union_until_fit(w, hwnd, ["#concurrency"], dpr, rec, top_margin=80)
        clear_and_type(w, hwnd, "#concurrency_value", "4", dpr, rec, 8)
        clear_and_type(w, hwnd, "#concurrency_password", PASSWORD, dpr, rec, 8)
        click_selector(w, hwnd, "#save_concurrency", dpr, rec)
        time.sleep(2.0)
        rec["concurrency_info"] = w.evaluate_js(
            "(document.getElementById('concurrency_info') || {}).textContent || ''")
        rec["settings_error"] = w.evaluate_js(
            "(document.getElementById('error') || {}).textContent || ''")
        rec["concurrency_value_field"] = w.evaluate_js(
            "document.getElementById('concurrency_value').value")
        conn = sqlite3.connect(db_path)
        prow = conn.execute(
            "SELECT value FROM user_preferences WHERE key='worker_concurrency' "
            "ORDER BY updated_at DESC LIMIT 1").fetchone()
        conn.close()
        rec["saved_value"] = prow[0] if prow else None
        fit_ok = scroll_union_until_fit(w, hwnd, ["#concurrency"], dpr, rec, top_margin=80)
        rec["fit_ok"] = fit_ok
        capture(hwnd, "action-concurrency-setting.png")
        rec["capture"] = "action-concurrency-setting.png"
        rec["capture_state"] = {"action": rec["action"], "capture": rec["capture"],
                                "fit_ok": fit_ok, "wheel_steps": rec.get("wheel_steps"),
                                "fit": rec.get("fit"),
                                "state": {"concurrency_value": rec["concurrency_value_field"],
                                          "concurrency_info": rec["concurrency_info"],
                                          "saved_value": rec["saved_value"]}}
        meta["captures"].append(rec["capture_state"])
        meta["concurrency_setting"] = rec

        with open(MAIN_META, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, sort_keys=True)
        time.sleep(0.5)
        try:
            w.destroy()
        except Exception:
            pass

    try:
        launch_window(base, lambda w: run_guarded(w, worker, meta, MAIN_META))
    finally:
        stop_launcher(launcher, thread)


def make_tree(root, label):
    if os.path.exists(root):
        shutil.rmtree(root)
    os.makedirs(root)
    for i in range(100):
        lines = []
        for f in range(40):
            lines.append("def fn_%s_%d_%d(x):" % (label, i, f))
            lines.append("    if x == %d:" % f)
            lines.append("        return x + %d" % i)
            lines.append("    y = x * 2")
            lines.append("    return y")
        with open(os.path.join(root, "m%d.py" % i), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    files = ["m%d.py" % i for i in range(100)]
    digests = {}
    for name in ("m0.py", "m1.py", "m99.py"):
        with open(os.path.join(root, name), "rb") as f:
            digests[name] = hashlib.sha256(f.read()).hexdigest()
    return {"root": root, "label": label, "files": files, "digests": digests}


def read_peak_memory(pid):
    PROCESS_QUERY_INFORMATION = 0x0400
    PROCESS_VM_READ = 0x0010
    handle = ctypes.windll.kernel32.OpenProcess(
        PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, int(pid))
    if not handle:
        return None
    try:
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(handle), ctypes.byref(counters), counters.cb)
        if not ok:
            return None
        return {
            "working_set_bytes": int(counters.WorkingSetSize),
            "peak_working_set_bytes": int(counters.PeakWorkingSetSize),
            "pagefile_bytes": int(counters.PagefileUsage),
            "peak_pagefile_bytes": int(counters.PeakPagefileUsage),
        }
    finally:
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))


def phase_worker():
    with open(CONTEXT_PATH, "r", encoding="utf-8") as f:
        ctx = json.load(f)
    c = ctx["projects"]["c"]
    db_path = ctx["db_path"]
    analysis_base = os.path.join(ISOLATED, "INQORIS", "round166_analysis")
    if os.path.exists(analysis_base):
        shutil.rmtree(analysis_base)
    os.makedirs(analysis_base, exist_ok=True)
    runs = []
    for i in range(1, 5):
        label = "run%d" % i
        runs.append(make_tree(os.path.join(analysis_base, label), label))

    launcher, thread, base = start_launcher()
    try:
        token = api_login(base, launcher.desktop_token)
        conn = sqlite3.connect(db_path)
        pref = conn.execute(
            "SELECT value FROM user_preferences WHERE key='worker_concurrency' "
            "ORDER BY updated_at DESC LIMIT 1").fetchone()
        conn.close()
        concurrency = pref[0] if pref else None
        execution_ids = []
        for idx, run in enumerate(runs):
            status, created = api_json(
                base, "POST", "/api/projects/%s/executions" % c["id"],
                {"domain": "software_debugging", "operation": "code.review.static",
                 "request": {"root": run["root"], "files": run["files"], "max_findings": 50},
                 "idempotency_key": "round166-worker-%d-%d" % (int(time.time()), idx),
                 "async": True},
                token=token, desktop_token=launcher.desktop_token)
            if status != 202:
                raise RuntimeError("worker execution create failed: %s %s" % (status, created))
            execution_ids.append(created["id"])
        meta = {"phase": "worker", "project_c": c, "concurrency_setting_read": concurrency,
                "execution_ids": execution_ids, "runs": runs,
                "started_epoch": time.time()}
        # Run the real worker CLI without --threads so it reads worker_concurrency.
        env = os.environ.copy()
        env["LOCALAPPDATA"] = ISOLATED
        env["CHAOSMIND_DB_PATH"] = db_path
        env["CHAOSMIND_ANALYSIS_ROOTS"] = analysis_base
        env["PYTHONPATH"] = os.path.join(ROOT, "src") + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        cmd = [sys.executable, "-m", "chaosmind.collab.execution_worker",
               "--once", "--db", db_path]
        meta["command"] = cmd
        wall_start = time.time()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=env, cwd=ROOT)
        peak_ws = 0
        peak_pf = 0
        samples = 0
        while proc.poll() is None:
            mem = read_peak_memory(proc.pid)
            if mem:
                samples += 1
                peak_ws = max(peak_ws, mem["peak_working_set_bytes"], mem["working_set_bytes"])
                peak_pf = max(peak_pf, mem["peak_pagefile_bytes"], mem["pagefile_bytes"])
            time.sleep(0.05)
        stdout, stderr = proc.communicate(timeout=30)
        wall_end = time.time()
        meta["worker_exit_code"] = proc.returncode
        meta["worker_stdout"] = stdout
        meta["worker_stderr"] = stderr
        meta["worker_log_lines"] = [line for line in stderr.splitlines() if line.strip()]
        meta["wall_started_epoch"] = wall_start
        meta["wall_finished_epoch"] = wall_end
        meta["wall_seconds"] = round(wall_end - wall_start, 3)
        meta["memory_samples"] = samples
        meta["peak_working_set_bytes"] = peak_ws
        meta["peak_working_set_mb"] = round(peak_ws / (1024.0 * 1024.0), 2)
        meta["peak_pagefile_bytes"] = peak_pf
        meta["peak_pagefile_mb"] = round(peak_pf / (1024.0 * 1024.0), 2)

        # Gather start/finish and result provenance for each execution.
        records = []
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        for run, eid in zip(runs, execution_ids):
            row = conn.execute(
                "SELECT id, project_id, operation, status, failure_code, created_at, "
                "started_at, finished_at, request_json, result_json, error_json "
                "FROM workflow_executions WHERE id=?", (eid,)).fetchone()
            result = json.loads(row["result_json"]) if row and row["result_json"] else None
            request = json.loads(row["request_json"]) if row and row["request_json"] else None
            expected_root = run["root"]
            result_root = None
            files_analyzed = None
            first_digest = None
            if result:
                result_root = (result.get("provenance") or {}).get("root")
                files_analyzed = (result.get("summary") or {}).get("files_analyzed")
                prov_files = (result.get("provenance") or {}).get("files") or []
                for item in prov_files:
                    if item.get("path") == "m0.py":
                        first_digest = item.get("sha256")
                        break
            records.append({
                "execution_id": eid,
                "expected_root": expected_root,
                "request_root": (request or {}).get("root"),
                "result_root": result_root,
                "status": row["status"] if row else None,
                "failure_code": row["failure_code"] if row else None,
                "created_at": row["created_at"] if row else None,
                "started_at": row["started_at"] if row else None,
                "finished_at": row["finished_at"] if row else None,
                "files_analyzed": files_analyzed,
                "result_m0_sha256": first_digest,
                "expected_m0_sha256": run["digests"]["m0.py"],
                "result_matches_request_root": result_root == expected_root,
                "result_digest_matches_expected": first_digest == run["digests"]["m0.py"],
                "error_json": row["error_json"] if row else None,
            })
        conn.close()
        meta["records"] = records
        intervals = [(r["started_at"], r["finished_at"]) for r in records]
        meta["all_succeeded"] = all(r["status"] == "succeeded" for r in records)
        meta["all_results_match_own_root"] = all(r["result_matches_request_root"] for r in records)
        meta["all_digests_match_own_root"] = all(r["result_digest_matches_expected"] for r in records)
        meta["unique_result_roots"] = len({r["result_root"] for r in records})
        if all(s and f for s, f in intervals):
            max_start = max(s for s, _ in intervals)
            min_finish = min(f for _, f in intervals)
            meta["max_started_at"] = max_start
            meta["min_finished_at"] = min_finish
            meta["common_overlap"] = max_start < min_finish
            meta["common_overlap_seconds"] = round(
                (time.mktime(time.strptime(min_finish, "%Y-%m-%dT%H:%M:%SZ")) -
                 time.mktime(time.strptime(max_start, "%Y-%m-%dT%H:%M:%SZ"))), 3)
        else:
            meta["common_overlap"] = False
        parsed_logs = []
        for line in meta["worker_log_lines"]:
            if "elapsed=" in line:
                parts = dict(p.split("=", 1) for p in line.split() if "=" in p)
                parsed_logs.append(parts)
        meta["parsed_log_lines"] = parsed_logs
        with open(WORKER_META, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, sort_keys=True)
        print(json.dumps(meta, indent=2, sort_keys=True))
    finally:
        stop_launcher(launcher, thread)


def phase_restart():
    with open(CONTEXT_PATH, "r", encoding="utf-8") as f:
        ctx = json.load(f)
    a = ctx["projects"]["a"]
    b = ctx["projects"]["b"]
    c = ctx["projects"]["c"]
    ex_a = ctx.get("execution_a")
    ex_b = ctx.get("execution_b")
    meta = {"phase": "restart", "project_a": a, "project_b": b, "project_c": c,
            "captures": []}
    launcher, thread, base = start_launcher()

    def worker(w):
        wait_ready(w)
        hwnd = user32.FindWindowW(None, "INQORIS")
        dpr = w.evaluate_js("window.devicePixelRatio") or 1
        meta["devicePixelRatio"] = dpr
        meta["window_handle"] = int(hwnd)
        meta["window_placement"] = move_window_onscreen(hwnd)
        meta["inner_size"] = w.evaluate_js(
            "({innerWidth: window.innerWidth, innerHeight: window.innerHeight, outerWidth: window.outerWidth, outerHeight: window.outerHeight})")

        rec = {"action": "login after restart"}
        ui_login(w, hwnd, dpr, rec)
        meta["login"] = rec
        if not rec.get("reached_workspace"):
            meta["error"] = "login failed"
            with open(RESTART_META, "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2, sort_keys=True)
            w.destroy()
            return

        ok_restore = wait_js(
            w,
            "(() => { const strip=document.getElementById('executions-tab-strip'); "
            "if (!strip) return false; const ids=[...strip.querySelectorAll('button[data-tab-id]')]"
            ".map(b => b.getAttribute('data-tab-id')); "
            "const active=strip.querySelector('button[data-tab-id][aria-selected=\"true\"]'); "
            "const p=document.getElementById('executions-project'); "
            "return ids.length === 2 && active && active.getAttribute('data-tab-id') === %s "
            "&& p && p.value === %s && !document.getElementById('view-executions').classList.contains('hidden'); })()"
            % (json.dumps(a["id"]), json.dumps(a["id"])), 20)
        wait_js(w, "(() => { const rows=[...document.querySelectorAll('#executions-body tr')]; "
                   "return rows.length === 1 && rows[0].children[0].textContent.trim() === %s; })()"
                   % json.dumps(ex_a or ""), 15)
        time.sleep(1.0)
        rec = {"action": "capture tabs restored after window restart"}
        frame = capture_state(w, hwnd, "action-tabs-after-restart.png",
                              ["#executions-tab-strip", "#executions-table"], dpr, rec)
        frame["restore_ok"] = ok_restore
        meta["captures"].append(frame)
        meta["restore"] = rec
        meta["restore_ok"] = ok_restore
        meta["expected_execution_a"] = ex_a
        meta["expected_execution_b"] = ex_b

        # Open project C and capture the four concurrency rows.
        rec = {"action": "open project C"}
        open_project_in_ui(w, hwnd, dpr, c["slug"], c["name"], rec)
        meta["open_c"] = rec
        rec = {"action": "switch to project C operations"}
        click_tab_and_wait(w, hwnd, dpr, c["id"], "#project-tab-strip", rec)
        time.sleep(0.8)
        wait_js(w, "(() => { const rows=[...document.querySelectorAll('#executions-body tr')]; "
                   "return rows.length === 4 && rows.every(tr => tr.children[2] && "
                   "tr.children[2].textContent.trim() === 'succeeded'); })()", 20)
        time.sleep(0.8)
        meta["switch_c"] = rec
        rec = {"action": "capture four concurrency executions"}
        frame2 = capture_state(w, hwnd, "action-concurrency-four-rows.png",
                               ["#executions-tab-strip", "#executions-table"], dpr, rec)
        meta["captures"].append(frame2)
        meta["capture_c"] = rec

        with open(RESTART_META, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, sort_keys=True)
        time.sleep(0.5)
        try:
            w.destroy()
        except Exception:
            pass

    try:
        launch_window(base, lambda w: run_guarded(w, worker, meta, RESTART_META))
    finally:
        stop_launcher(launcher, thread)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def phase_recheck():
    with open(CONTEXT_PATH, "r", encoding="utf-8") as f:
        ctx = json.load(f)
    a = ctx["projects"]["a"]
    b = ctx["projects"]["b"]
    ex_a = ctx.get("execution_a")
    ex_b = ctx.get("execution_b")
    meta = {"phase": "recheck", "project_a": a, "project_b": b,
            "execution_a": ex_a, "execution_b": ex_b, "captures": []}
    launcher, thread, base = start_launcher()

    def worker(w):
        wait_ready(w)
        hwnd = user32.FindWindowW(None, "INQORIS")
        dpr = w.evaluate_js("window.devicePixelRatio") or 1
        meta["devicePixelRatio"] = dpr
        meta["window_handle"] = int(hwnd)
        meta["window_placement"] = move_window_onscreen(hwnd)
        meta["inner_size"] = w.evaluate_js(
            "({innerWidth: window.innerWidth, innerHeight: window.innerHeight, outerWidth: window.outerWidth, outerHeight: window.outerHeight})")

        rec = {"action": "login for recheck"}
        ui_login(w, hwnd, dpr, rec)
        meta["login"] = rec
        if not rec.get("reached_workspace"):
            meta["error"] = "login failed"
            with open(RECHECK_META, "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2, sort_keys=True)
            w.destroy()
            return

        wait_js(w, "document.querySelector('#executions-tab-strip button[data-tab-id=\"%s\"]') && "
                   "document.querySelector('#executions-tab-strip button[data-tab-id=\"%s\"]')"
                   % (a["id"], b["id"]), 20)

        rec = {"action": "switch to tab A for A-B-A recheck"}
        click_tab_and_wait(w, hwnd, dpr, a["id"], "#executions-tab-strip", rec)
        time.sleep(0.8)
        wait_js(w, "(() => { const rows=[...document.querySelectorAll('#executions-body tr')]; "
                   "return rows.length === 1 && rows[0].children[0].textContent.trim() === %s; })()"
                   % json.dumps(ex_a or ""), 15)
        meta["switch_a_first"] = rec

        rec = {"action": "open tab A execution detail with a real click"}
        ensure_foreground(hwnd, rec)
        scroll_union_until_fit(w, hwnd, ["#executions-body tr"], dpr, rec, top_margin=80)
        click_selector(w, hwnd, "#executions-body tr", dpr, rec)
        wait_js(w, "(() => { const d=document.getElementById('execution-detail'); "
                   "return d && !d.classList.contains('hidden') && "
                   "d.textContent.includes('Execution %s'); })()" % ex_a, 15)
        time.sleep(0.5)
        meta["open_a_detail"] = rec

        rec = {"action": "switch to tab B for A-B-A recheck"}
        click_tab_and_wait(w, hwnd, dpr, b["id"], "#executions-tab-strip", rec)
        time.sleep(0.8)
        rec["detail_after_switch"] = w.evaluate_js(
            "(() => { const e=document.getElementById('execution-detail'); "
            "return {hidden: e.classList.contains('hidden'), text: e.textContent.slice(0,120)}; })()")
        rec["state_after_switch"] = ui_state(w)
        meta["switch_b_recheck"] = rec

        rec = {"action": "open tab B execution detail with a real click"}
        ensure_foreground(hwnd, rec)
        wait_js(w, "(() => { const rows=[...document.querySelectorAll('#executions-body tr')]; "
                   "return rows.length === 1 && rows[0].children[0].textContent.trim() === %s; })()"
                   % json.dumps(ex_b or ""), 15)
        scroll_union_until_fit(w, hwnd, ["#executions-body tr"], dpr, rec, top_margin=80)
        click_selector(w, hwnd, "#executions-body tr", dpr, rec)
        wait_js(w, "(() => { const d=document.getElementById('execution-detail'); "
                   "return d && !d.classList.contains('hidden') && "
                   "d.textContent.includes('Execution %s'); })()" % ex_b, 15)
        time.sleep(0.5)
        meta["open_b_detail"] = rec

        rec = {"action": "switch back to tab A and restore its detail"}
        click_tab_and_wait(w, hwnd, dpr, a["id"], "#executions-tab-strip", rec)
        time.sleep(1.2)
        wait_js(w, "(() => { const d=document.getElementById('execution-detail'); "
                   "return d && !d.classList.contains('hidden') && "
                   "d.textContent.includes('Execution %s') && !d.textContent.includes(%s); })()"
                   % (ex_a, json.dumps(ex_b or "")), 15)
        rec["state_after_switch"] = ui_state(w)
        meta["switch_a_restored"] = rec

        rec = {"action": "capture restored tab A detail with the tab strip visible"}
        frame = capture_state(w, hwnd, "action-tab-a-detail-restored.png",
                              ["#executions-tab-strip", "#execution-detail h3"], dpr, rec,
                              wheel_step=120)
        frame["capture_sha256"] = sha256_file(
            os.path.join(EVIDENCE, "action-tab-a-detail-restored.png"))
        meta["captures"].append(frame)
        meta["restored_capture"] = rec
        with open(RECHECK_META, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, sort_keys=True)

        rec = {"action": "open settings after design system fix"}
        ensure_foreground(hwnd, rec)
        scroll_union_until_fit(w, hwnd, ["button[data-view='settings']"], dpr, rec, top_margin=80)
        click_selector(w, hwnd, "button[data-view='settings']", dpr, rec)
        loaded = wait_js(w, "document.getElementById('concurrency_value') !== null && "
                            "!document.getElementById('content').hidden", 15)
        time.sleep(0.8)
        rec["settings_loaded"] = loaded
        rec["href"] = w.evaluate_js("window.location.href")
        rec["theme_state"] = w.evaluate_js(
            "(() => { const body=getComputedStyle(document.body); "
            "const panel=getComputedStyle(document.getElementById('concurrency')); "
            "const h2=getComputedStyle(document.querySelector('#concurrency h2')); "
            "const btn=getComputedStyle(document.getElementById('save_concurrency')); "
            "return {dataTheme: document.documentElement.getAttribute('data-theme'), "
            "bodyBackground: body.backgroundColor, bodyColor: body.color, "
            "bodyFont: body.fontFamily, panelBackground: panel.backgroundColor, "
            "panelBorder: panel.borderColor, h2Font: h2.fontFamily, "
            "buttonBackground: btn.backgroundColor, "
            "stylesheets: [...document.styleSheets].map(s => s.href)}; })()")
        meta["open_settings"] = rec
        if not loaded:
            raise RuntimeError("settings did not load for recheck")

        rec = {"action": "set worker concurrency to 4 after design system fix"}
        ensure_foreground(hwnd, rec)
        scroll_union_until_fit(w, hwnd, ["#concurrency"], dpr, rec, top_margin=80)
        clear_and_type(w, hwnd, "#concurrency_value", "4", dpr, rec, 8)
        clear_and_type(w, hwnd, "#concurrency_password", PASSWORD, dpr, rec, 8)
        click_selector(w, hwnd, "#save_concurrency", dpr, rec)
        wait_js(w, "(document.getElementById('concurrency_info') || {}).textContent.includes('Saved: 4')", 15)
        time.sleep(0.8)
        rec["concurrency_info"] = w.evaluate_js(
            "(document.getElementById('concurrency_info') || {}).textContent || ''")
        rec["settings_error"] = w.evaluate_js(
            "(document.getElementById('error') || {}).textContent || ''")
        rec["concurrency_value_field"] = w.evaluate_js(
            "document.getElementById('concurrency_value').value")
        fit_ok = scroll_union_until_fit(w, hwnd, ["#concurrency"], dpr, rec, top_margin=80)
        rec["fit_ok"] = fit_ok
        capture(hwnd, "action-concurrency-setting.png")
        rec["capture"] = "action-concurrency-setting.png"
        rec["capture_sha256"] = sha256_file(
            os.path.join(EVIDENCE, "action-concurrency-setting.png"))
        rec["capture_state"] = {"action": rec["action"], "capture": rec["capture"],
                                "fit_ok": fit_ok, "wheel_steps": rec.get("wheel_steps"),
                                "fit": rec.get("fit"),
                                "state": {"concurrency_value": rec["concurrency_value_field"],
                                          "concurrency_info": rec["concurrency_info"],
                                          "href": loaded and rec.get("href"),
                                          "theme_state": meta["open_settings"].get("theme_state")}}
        meta["captures"].append(rec["capture_state"])
        meta["settings_capture"] = rec

        with open(RECHECK_META, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, sort_keys=True)
        time.sleep(0.5)
        try:
            w.destroy()
        except Exception:
            pass

    try:
        launch_window(base, lambda w: run_guarded(w, worker, meta, RECHECK_META))
    finally:
        stop_launcher(launcher, thread)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["setup", "main", "worker", "restart", "recheck"])
    args = parser.parse_args()
    if args.phase == "setup":
        phase_setup()
    elif args.phase == "main":
        phase_main()
    elif args.phase == "worker":
        phase_worker()
    elif args.phase == "restart":
        phase_restart()
    elif args.phase == "recheck":
        phase_recheck()


if __name__ == "__main__":
    main()
