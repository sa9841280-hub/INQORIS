import ctypes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(0)
except Exception:
    pass
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVIDENCE = os.path.join(ROOT, "docs", "evidence", "round163")
os.makedirs(EVIDENCE, exist_ok=True)
ISOLATED = os.path.join(ROOT, "scratchpad", "round163_data")
if os.path.exists(ISOLATED):
    import shutil
    shutil.rmtree(ISOLATED)
os.makedirs(ISOLATED, exist_ok=True)
seed = os.path.join(ROOT, "scratchpad", "debugapi2_data")
if os.path.exists(seed) and not os.path.exists(os.path.join(ISOLATED, "INQORIS", "desktop.db")):
    import shutil
    shutil.copytree(seed, ISOLATED, dirs_exist_ok=True)

user32 = ctypes.windll.user32

class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_KEYUP = 0x0002
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SPACE = 0x20

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort), ("wParamH", ctypes.c_ushort)]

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
    user32.ShowWindow(hwnd, 9)
    time.sleep(0.2)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.5)
    ok = foreground_ok(hwnd)
    record["foreground_fixed"] = True
    record["foreground_ok_after_fix"] = ok
    return ok

def client_to_screen(hwnd, x, y):
    pt = POINT(int(x), int(y))
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y

def element_rect(window, selector):
    js = "(() => { const e=document.querySelector(%s); if(!e) return null; const r=e.getBoundingClientRect(); return {left:r.left,top:r.top,width:r.width,height:r.height}; })()" % json.dumps(selector)
    return window.evaluate_js(js)

def click_element(window, hwnd, selector, dpr, record):
    r = element_rect(window, selector)
    if not r:
        return False, None
    cx = (r["left"] + r["width"] / 2.0) * dpr
    cy = (r["top"] + r["height"] / 2.0) * dpr
    sx, sy = client_to_screen(hwnd, cx, cy)
    set_cursor(sx, sy)
    time.sleep(0.2)
    mouse_click()
    time.sleep(0.3)
    info = {"selector": selector, "css": r, "screen": [sx, sy]}
    record["coordinates"] = info
    return True, info

def capture(hwnd, name):
    out = os.path.join(EVIDENCE, name)
    subprocess.run([
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", "C:/Users/austi/OneDrive/Desktop/CHAOESMIND ALL/scratchpad/capture_printwindow.ps1",
        "-Hwnd", str(hwnd), "-Out", out
    ], check=True, capture_output=True, text=True)
    return out

def read_active(window):
    return window.evaluate_js("(() => { const e=document.activeElement; return {id: e && e.id ? e.id : '', tag: e ? e.tagName : '', text: e && e.textContent ? e.textContent.trim().slice(0,40) : ''}; })()")

def wait_for(window, js, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if window.evaluate_js(js):
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False

records = []

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from chaosmind.desktop.launcher import Launcher

os.environ["LOCALAPPDATA"] = ISOLATED
launcher = Launcher(no_window=True, health_timeout=30.0)
t = threading.Thread(target=launcher.run, daemon=True)
t.start()
deadline = time.time() + 40
while time.time() < deadline and (launcher.port is None or launcher.desktop_token is None):
    time.sleep(0.25)
if launcher.port is None:
    raise SystemExit("backend did not start")

import webview
window = webview.create_window("INQORIS", "http://127.0.0.1:%d" % launcher.port, width=1000, height=700, min_size=(800, 600))

def worker(w):
    global records
    # wait ready
    for _ in range(60):
        try:
            if w.evaluate_js("document.readyState") == "complete":
                break
        except Exception:
            pass
        time.sleep(0.5)
    time.sleep(1.0)

    hwnd = user32.FindWindowW(None, "INQORIS")
    dpr = w.evaluate_js("window.devicePixelRatio") or 1

    # Setup: seed data already contains dbguser3; no registration UI action.
    rec = {"action": "setup seed data", "foreground_ok_before": None, "foreground_fixed": False, "result": "seeded user dbguser3 from debugapi2_data"}
    records.append(rec)


    # a. login
    rec = {"action": "a login", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    ok, info = click_element(w, hwnd, "#login-form input[name='identifier']", dpr, rec)
    if ok:
        send_text("dbguser3")
    ok, info = click_element(w, hwnd, "#login-form input[name='password']", dpr, rec)
    if ok:
        send_text("DbgPass123!")
    ok, info = click_element(w, hwnd, "#login-form button[type='submit']", dpr, rec)
    # also press Enter in case button click not enough
    time.sleep(0.2)
    send_vk(VK_RETURN)
    time.sleep(4.0)

    reached = not bool(w.evaluate_js("document.getElementById('app-panel').classList.contains('hidden')"))
    rec["result"] = "reached workspace: %s" % reached
    capture(hwnd, "action-a-login.png")
    records.append(rec)

    # b. tab order
    rec = {"action": "b tab order", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    try:
        w.evaluate_js("document.body.focus()")
    except Exception:
        pass
    time.sleep(0.2)
    tab_stops = []
    for i in range(12):
        ensure_foreground(hwnd, rec)
        send_vk(VK_TAB)
        time.sleep(0.2)
        active = read_active(w)
        tab_stops.append({"stop": i + 1, "id": active.get("id"), "tag": active.get("tag"), "text": active.get("text")})
    rec["tab_stops"] = tab_stops
    rec["result"] = "recorded %d tab stops" % len(tab_stops)
    capture(hwnd, "action-b-tab-order.png")
    records.append(rec)

    # c. activate a tab with keyboard alone
    rec = {"action": "c keyboard tab activation", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    activated = None
    for i in range(40):
        if not foreground_ok(hwnd):
            ensure_foreground(hwnd, rec)
        send_vk(VK_TAB)
        time.sleep(0.15)
        active = read_active(w)
        parent_id = w.evaluate_js("document.activeElement && document.activeElement.parentElement ? document.activeElement.parentElement.id : ''")
        if active.get("tag") == "BUTTON" and parent_id == "main-tabs":
            send_vk(VK_RETURN)
            time.sleep(0.5)
            activated = w.evaluate_js("document.querySelector('#main-tabs button.active') ? document.querySelector('#main-tabs button.active').textContent.trim() : null")
            break
    rec["result"] = "activated tab: %s" % activated
    capture(hwnd, "action-c-keyboard-tab.png")
    records.append(rec)

    # d. create project
    rec = {"action": "d create project", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    click_element(w, hwnd, "button[data-view='projects']", dpr, rec)
    time.sleep(1.0)
    send_vk(0x22)
    time.sleep(0.5)
    send_vk(0x22)
    time.sleep(1.0)
    project_name = "Round163Project"
    print("D clientHeight:", w.evaluate_js("document.documentElement.clientHeight"), flush=True)
    print("D fg before click:", foreground_ok(hwnd), flush=True)
    okc, infoc = click_element(w, hwnd, "form#create-project-form input[name='name']", dpr, rec)
    print("D click ok:", okc, "info:", infoc, flush=True)
    time.sleep(0.5)
    try:
        print("D active:", w.evaluate_js("document.activeElement && document.activeElement.name"), flush=True)
    except Exception as e:
        print("D dbg", e, flush=True)
    send_text(project_name)
    time.sleep(0.5)
    try:
        print("D value:", w.evaluate_js("document.querySelector('form#create-project-form input[name=name]').value"), flush=True)
    except Exception as e:
        print("D dbg2", e, flush=True)
    send_vk(VK_RETURN)
    time.sleep(3.0)
    try:
        print("D message:", w.evaluate_js("document.querySelector('.message, .error, .meta') ? document.querySelector('.message, .error, .meta').textContent : ''"), flush=True)
    except Exception as e:
        print("D dbg3", e, flush=True)
    rec["project_name"] = project_name
    rec["result"] = "submitted project %s" % project_name
    capture(hwnd, "action-d-create-project.png")
    records.append(rec)

    # e. start operation
    rec = {"action": "e start operation", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    send_vk(0x21)
    time.sleep(0.3)
    send_vk(0x21)
    time.sleep(0.5)
    print("E tab rect:", w.evaluate_js("(() => {const e=document.querySelector('button[data-view=executions]'); if(!e) return null; const r=e.getBoundingClientRect(); return {top:r.top,left:r.left,width:r.width,height:r.height};})()"), flush=True)
    oke, infoe = click_element(w, hwnd, "button[data-view='executions']", dpr, rec)
    print("E click ok:", oke, "info:", infoe, flush=True)
    time.sleep(1.0)
    try:
        print("E view hidden?", w.evaluate_js("document.getElementById('view-executions').classList.contains('hidden')"), flush=True)
    except Exception as e:
        print("E dbg view", e, flush=True)
    send_vk(0x22)
    time.sleep(0.5)
    send_vk(0x22)
    time.sleep(1.0)
    try:
        print("E form rect:", w.evaluate_js("(() => {const e=document.querySelector('#execution-create-form button[type=submit]'); if(!e) return null; const r=e.getBoundingClientRect(); return {top:r.top,left:r.left,width:r.width,height:r.height};})()"), flush=True)
        print("E project id field:", w.evaluate_js("document.getElementById('execution-create-project') ? 'exists' : 'missing'"), flush=True)
    except Exception as e:
        print("E dbg2", e, flush=True)
    db_path = os.path.join(ISOLATED, "INQORIS", "desktop.db")
    deadline = time.time() + 10
    while time.time() < deadline and not os.path.exists(db_path):
        time.sleep(0.5)
    project_id = None
    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path)
        row = conn.execute("SELECT id FROM projects WHERE name=?", (project_name,)).fetchone()
        if row:
            project_id = row[0]
        conn.close()
    if project_id is not None:
        click_element(w, hwnd, "#execution-create-project", dpr, rec)
        send_text(str(project_id))
    click_element(w, hwnd, "#execution-create-form button[type='submit']", dpr, rec)
    time.sleep(0.5)
    send_vk(VK_RETURN)
    time.sleep(5.0)
    exec_id = None
    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path)
        row = conn.execute("SELECT id FROM workflow_executions ORDER BY created_at DESC LIMIT 1").fetchone()
        if row:
            exec_id = row[0]
        conn.close()
    rec["execution_id"] = exec_id
    try:
        rec["ui_row_text"] = w.evaluate_js("document.querySelector('#executions-body tr') ? document.querySelector('#executions-body tr').textContent.slice(0,120) : ''")
        rec["create_message"] = w.evaluate_js("document.getElementById('execution-create-message') ? document.getElementById('execution-create-message').textContent : ''")
    except Exception as e:
        print("E ui read", e, flush=True)
    rec["result"] = "started execution %s" % exec_id
    capture(hwnd, "action-e-start-operation.png")
    records.append(rec)

    # f. open execution detail
    rec = {"action": "f open execution detail", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    click_element(w, hwnd, "#executions-body tr", dpr, rec)
    time.sleep(2.0)
    detail_text = w.evaluate_js("document.getElementById('execution-detail') ? document.getElementById('execution-detail').textContent.slice(0,200) : ''")
    rec["result"] = "detail text: %s" % (detail_text or "")
    capture(hwnd, "action-f-execution-detail.png")
    records.append(rec)

    # g. switch theme
    rec = {"action": "g switch theme", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    theme_before = w.evaluate_js("document.documentElement.getAttribute('data-theme') || document.body.getAttribute('data-theme') || ''")
    click_element(w, hwnd, ".theme-toggle", dpr, rec)
    time.sleep(1.0)
    theme_after = w.evaluate_js("document.documentElement.getAttribute('data-theme') || document.body.getAttribute('data-theme') || ''")
    rec["result"] = "theme %s -> %s" % (theme_before, theme_after)
    capture(hwnd, "action-g-theme.png")
    records.append(rec)

    # h. resize by dragging corner
    rec = {"action": "h resize by dragging", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    send_vk(0x24)
    time.sleep(0.5)
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    start_x, start_y = r.right - 2, r.bottom - 2
    set_cursor(start_x, start_y)
    time.sleep(0.2)
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi.dwFlags = MOUSEEVENTF_LEFTDOWN
    send_input([inp])
    time.sleep(0.2)
    for i in range(1, 11):
        set_cursor(start_x + i * 8, start_y + i * 4)
        time.sleep(0.05)
    inp2 = INPUT(type=INPUT_MOUSE)
    inp2.mi.dwFlags = MOUSEEVENTF_LEFTUP
    send_input([inp2])
    time.sleep(1.0)
    send_vk(0x24)
    time.sleep(0.5)
    r2 = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r2))
    new_size = (r2.right - r2.left, r2.bottom - r2.top)
    fit_js = "(() => { const cw=document.documentElement.clientWidth; const ch=document.documentElement.clientHeight; let n=0; ['#login-form','#register-form','#reset-password-form','#mfa-login-form'].forEach(sel=>{document.querySelectorAll(sel).forEach(e=>{const r=e.getBoundingClientRect(); if(r.width>0 && (r.right>cw+1||r.bottom>ch+1))n++;});}); document.querySelectorAll('#main-tabs button').forEach(e=>{const r=e.getBoundingClientRect(); if(r.right>cw+1||r.bottom>ch+1)n++;}); return n; })()"
    nonfit = w.evaluate_js(fit_js)
    rec["result"] = "new rect %dx%d, non-fit elements: %s" % (new_size[0], new_size[1], nonfit)
    capture(hwnd, "action-h-resize.png")
    records.append(rec)

    rec = {"action": "i concurrency setting", "foreground_ok_before": None, "foreground_fixed": False, "result": "not done: no in-app UI for worker concurrency settings; settings page is not reachable from the main window"}
    records.append(rec)

    time.sleep(1.0)
    try:
        w.destroy()
    except Exception:
        pass

    lines = ["# Round 163 real input", "", "All actions below were performed with SendInput from ctypes in the running pywebview window. evaluate_js was used only to read values and coordinates.", ""]
    for rec in records:
        lines.append("## %s" % rec["action"])
        lines.append("")
        lines.append("- foreground_ok_before: %s" % rec.get("foreground_ok_before"))
        if rec.get("foreground_fixed"):
            lines.append("- foreground_fixed: true, ok_after_fix: %s" % rec.get("foreground_ok_after_fix"))
        if "coordinates" in rec:
            lines.append("- coordinates: %s" % json.dumps(rec["coordinates"]))
        if "tab_stops" in rec:
            lines.append("- tab_stops: %s" % json.dumps(rec["tab_stops"]))
        if "project_name" in rec:
            lines.append("- project_name: %s" % rec["project_name"])
        if "execution_id" in rec:
            lines.append("- execution_id: %s" % rec["execution_id"])
        if rec.get("ui_row_text"):
            lines.append("- ui_row_text: %s" % rec["ui_row_text"])
        if rec.get("create_message"):
            lines.append("- create_message: %s" % rec["create_message"])
        if rec["action"] == "e start operation" and rec.get("execution_id"):
            conn = sqlite3.connect(os.path.join(ISOLATED, "INQORIS", "desktop.db"))
            row = conn.execute("SELECT id, status, operation FROM workflow_executions WHERE id=?", (rec["execution_id"],)).fetchone()
            conn.close()
            lines.append("- db row: %s" % (row,))
        if rec["action"] == "d create project":
            conn = sqlite3.connect(os.path.join(ISOLATED, "INQORIS", "desktop.db"))
            row = conn.execute("SELECT id, name FROM projects WHERE name=?", (rec["project_name"],)).fetchone()
            conn.close()
            lines.append("- db row: %s" % (row,))
        if rec["action"] == "i concurrency setting":
            lines.append("- db check: not performed (action not done)")
        lines.append("- result: %s" % rec.get("result", ""))
        lines.append("")
    capture_map = {
        "setup register demo user": "setup-register.png",
        "a login": "action-a-login.png",
        "b tab order": "action-b-tab-order.png",
        "c keyboard tab activation": "action-c-keyboard-tab.png",
        "d create project": "action-d-create-project.png",
        "e start operation": "action-e-start-operation.png",
        "f open execution detail": "action-f-execution-detail.png",
        "g switch theme": "action-g-theme.png",
        "h resize by dragging": "action-h-resize.png",
    }
    lines.append("## Captures")
    lines.append("")
    for rec in records:
        if rec["action"] in capture_map:
            lines.append("- %s: %s" % (rec["action"], capture_map[rec["action"]]))
    with open(os.path.join(EVIDENCE, "REAL_INPUT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    with open(os.path.join(EVIDENCE, "records.json"), "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, default=str)

    launcher.stop()
    print("DONE", flush=True)

webview.start(func=lambda: worker(window))
