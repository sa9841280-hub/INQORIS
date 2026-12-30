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
EVIDENCE = os.path.join(ROOT, "docs", "evidence", "round164")
os.makedirs(EVIDENCE, exist_ok=True)
ISOLATED = os.path.join(ROOT, "scratchpad", "round164_data")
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
MOUSEEVENTF_WHEEL = 0x0800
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

def element_rect(window, selector):
    js = "(() => { const e=document.querySelector(%s); if(!e) return null; const r=e.getBoundingClientRect(); return {left:r.left,top:r.top,width:r.width,height:r.height}; })()" % json.dumps(selector)
    return window.evaluate_js(js)

def measure_in_view(window, selector):
    js = "(() => { const e=document.querySelector(%s); if(!e) return null; const r=e.getBoundingClientRect(); return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,width:r.width,height:r.height,innerWidth:window.innerWidth,innerHeight:window.innerHeight,scrollY:window.scrollY}; })()" % json.dumps(selector)
    return window.evaluate_js(js)

def fits_in_view(r, margin=2.0):
    return bool(r) and r["top"] >= margin and r["bottom"] <= r["innerHeight"] - margin and r["left"] >= margin and r["right"] <= r["innerWidth"] - margin

def scroll_until_fit(window, hwnd, selector, focus_selector, dpr, record, max_steps=40):
    r = measure_in_view(window, selector)
    if r:
        sx, sy = client_to_screen(hwnd, (r["innerWidth"] / 2.0) * dpr, (r["innerHeight"] / 2.0) * dpr)
    else:
        sx, sy = client_to_screen(hwnd, 492 * dpr, 330 * dpr)
    set_cursor(sx, sy)
    time.sleep(0.2)
    steps = 0
    while steps < max_steps and r is not None and not fits_in_view(r):
        if r["bottom"] > r["innerHeight"] - 2.0:
            mouse_wheel(-240)
        elif r["top"] < 2.0:
            mouse_wheel(240)
        else:
            break
        time.sleep(0.3)
        steps += 1
        r = measure_in_view(window, selector)
    record["page_downs"] = steps
    record["fit"] = r
    return fits_in_view(r)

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
    helper = os.path.join(ROOT, "scripts", "capture_printwindow.ps1")
    subprocess.run([
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", helper,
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

    records.append({"action": "setup seed data", "foreground_ok_before": None, "foreground_fixed": False,
                    "result": "seeded user dbguser3 from debugapi2_data"})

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
    time.sleep(0.2)
    send_vk(VK_RETURN)
    time.sleep(4.0)
    reached = not bool(w.evaluate_js("document.getElementById('app-panel').classList.contains('hidden')"))
    rec["result"] = "reached workspace: %s" % reached
    capture(hwnd, "action-a-login.png")
    records.append(rec)

    # create project
    rec = {"action": "d create project", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    click_element(w, hwnd, "button[data-view='projects']", dpr, rec)
    time.sleep(1.0)
    send_vk(0x22)
    time.sleep(0.5)
    send_vk(0x22)
    time.sleep(1.0)
    project_name = "Round164Project"
    click_element(w, hwnd, "form#create-project-form input[name='name']", dpr, rec)
    time.sleep(0.5)
    send_text(project_name)
    time.sleep(0.5)
    send_vk(VK_RETURN)
    time.sleep(3.0)
    db_path = os.path.join(ISOLATED, "INQORIS", "desktop.db")
    project_id = None
    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path)
        row = conn.execute("SELECT id FROM projects WHERE name=?", (project_name,)).fetchone()
        if row:
            project_id = row[0]
        conn.close()
    rec["project_name"] = project_name
    rec["project_id"] = project_id
    rec["result"] = "submitted project %s" % project_name
    capture(hwnd, "action-d-create-project.png")
    records.append(rec)

    # execution action
    rec = {"action": "e start operation", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    send_vk(0x21)
    time.sleep(0.3)
    send_vk(0x21)
    time.sleep(0.5)
    click_element(w, hwnd, "button[data-view='executions']", dpr, rec)
    time.sleep(1.0)
    send_vk(0x22)
    time.sleep(0.5)
    send_vk(0x22)
    time.sleep(1.0)
    if project_id is not None:
        click_element(w, hwnd, "#execution-create-project", dpr, rec)
        send_text(str(project_id))
    click_element(w, hwnd, "#execution-create-form button[type='submit']", dpr, rec)
    time.sleep(5.0)
    send_vk(0x24)
    time.sleep(0.5)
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
    except Exception:
        pass
    rec["result"] = "started execution %s" % exec_id
    rec["fit_ok"] = scroll_until_fit(w, hwnd, "#executions-body tr", "#view-executions h2", dpr, rec)
    capture(hwnd, "action-e-start-operation.png")
    records.append(rec)

    # f. open execution detail
    rec = {"action": "f open execution detail", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    click_element(w, hwnd, "#executions-body tr", dpr, rec)
    time.sleep(2.0)
    rec["fit_ok"] = scroll_until_fit(w, hwnd, "#execution-detail", "#executions-body tr", dpr, rec)
    detail_text = w.evaluate_js("document.getElementById('execution-detail') ? document.getElementById('execution-detail').textContent.slice(0,240) : ''")
    rec["result"] = "detail text: %s" % detail_text
    capture(hwnd, "action-f-execution-detail.png")
    records.append(rec)

    # settings action (navigate to settings in same window)
    rec = {"action": "settings concurrency", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    click_element(w, hwnd, "button[data-view='settings']", dpr, rec)
    time.sleep(4.0)
    # wait for settings page
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            if w.evaluate_js("!!document.getElementById('concurrency_value')"):
                break
        except Exception:
            pass
        time.sleep(0.5)
    # scroll to concurrency section
    for _ in range(8):
        send_vk(0x22)
        time.sleep(0.3)
    time.sleep(0.5)
    # focus concurrency field via real click and type 2
    click_element(w, hwnd, "#concurrency_value", dpr, rec)
    time.sleep(0.3)
    # clear field
    send_vk(0x2E)  # delete not reliable; use backspace a few times
    for _ in range(4):
        send_vk(0x08)
    send_text("2")
    time.sleep(0.3)
    click_element(w, hwnd, "#concurrency_password", dpr, rec)
    time.sleep(0.3)
    send_text("DbgPass123!")
    time.sleep(0.3)
    click_element(w, hwnd, "#save_concurrency", dpr, rec)
    time.sleep(2.0)
    try:
        rec["concurrency_info"] = w.evaluate_js("document.getElementById('concurrency_info') ? document.getElementById('concurrency_info').textContent : ''")
        rec["settings_error"] = w.evaluate_js("document.getElementById('error') ? document.getElementById('error').textContent : ''")
        rec["concurrency_value"] = w.evaluate_js("document.getElementById('concurrency_value') ? document.getElementById('concurrency_value').value : ''")
        rec["password_value_length"] = w.evaluate_js("document.getElementById('concurrency_password') ? document.getElementById('concurrency_password').value.length : 0")
    except Exception:
        pass
    # read saved value from sqlite
    saved_value = None
    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path)
        row = conn.execute("SELECT id FROM users WHERE username='dbguser3'").fetchone()
        if row:
            uid = row[0]
            prow = conn.execute("SELECT value FROM user_preferences WHERE user_id=? AND key='worker_concurrency'", (uid,)).fetchone()
            if prow:
                saved_value = prow[0]
        conn.close()
    rec["saved_value"] = saved_value
    rec["result"] = "saved concurrency value: %s" % saved_value
    capture(hwnd, "action-settings-concurrency.png")
    records.append(rec)

    time.sleep(1.0)
    try:
        w.destroy()
    except Exception:
        pass

    # write REAL_INPUT.md
    lines = ["# Round 164 real input", "", "All actions below were performed with SendInput from ctypes in the running pywebview window. evaluate_js was used only to read values and coordinates.", ""]
    for rec in records:
        lines.append("## %s" % rec["action"])
        lines.append("")
        lines.append("- foreground_ok_before: %s" % rec.get("foreground_ok_before"))
        if rec.get("foreground_fixed"):
            lines.append("- foreground_fixed: true, ok_after_fix: %s" % rec.get("foreground_ok_after_fix"))
        if "coordinates" in rec:
            lines.append("- coordinates: %s" % json.dumps(rec["coordinates"]))
        if "project_name" in rec:
            lines.append("- project_name: %s" % rec["project_name"])
        if "project_id" in rec:
            lines.append("- project_id: %s" % rec["project_id"])
        if "execution_id" in rec:
            lines.append("- execution_id: %s" % rec["execution_id"])
        if rec.get("ui_row_text"):
            lines.append("- ui_row_text: %s" % rec["ui_row_text"])
        if rec.get("create_message"):
            lines.append("- create_message: %s" % rec["create_message"])
        if rec.get("concurrency_info"):
            lines.append("- concurrency_info: %s" % rec["concurrency_info"])
        if rec.get("settings_error"):
            lines.append("- settings_error: %s" % rec["settings_error"])
        if "concurrency_value" in rec:
            lines.append("- concurrency_value_field: %s" % rec["concurrency_value"])
        if "password_value_length" in rec:
            lines.append("- password_value_length: %s" % rec["password_value_length"])
        if rec.get("saved_value") is not None:
            lines.append("- saved_value: %s" % rec["saved_value"])
        if rec.get("fit") is not None:
            lines.append("- page_downs: %s" % rec.get("page_downs"))
            lines.append("- fit_ok: %s" % rec.get("fit_ok"))
            lines.append("- fit_rect: %s" % json.dumps(rec["fit"]))
        if rec["action"] == "e start operation" and rec.get("execution_id"):
            conn = sqlite3.connect(db_path)
            row = conn.execute("SELECT id, status, operation FROM workflow_executions WHERE id=?", (rec["execution_id"],)).fetchone()
            conn.close()
            lines.append("- db row: %s" % (row,))
        if rec["action"] == "d create project":
            conn = sqlite3.connect(db_path)
            row = conn.execute("SELECT id, name FROM projects WHERE name=?", (rec["project_name"],)).fetchone()
            conn.close()
            lines.append("- db row: %s" % (row,))
        lines.append("- result: %s" % rec.get("result", ""))
        lines.append("")
    capture_map = {
        "a login": "action-a-login.png",
        "d create project": "action-d-create-project.png",
        "e start operation": "action-e-start-operation.png",
        "f open execution detail": "action-f-execution-detail.png",
        "settings concurrency": "action-settings-concurrency.png",
    }
    lines.append("## Captures")
    lines.append("")
    for rec in records:
        if rec["action"] in capture_map:
            lines.append("- %s: %s" % (rec["action"], capture_map[rec["action"]]))
    with open(os.path.join(EVIDENCE, "REAL_INPUT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

webview.start(func=lambda: worker(window))

