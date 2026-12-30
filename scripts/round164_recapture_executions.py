import ctypes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(0)
except Exception:
    pass
import json
import os
import shutil
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVIDENCE = os.path.join(ROOT, "docs", "evidence", "round164")
SOURCE = os.path.join(ROOT, "scratchpad", "round164_data")
ISOLATED = os.path.join(ROOT, "scratchpad", "round165_recapture_data")
if os.path.exists(ISOLATED):
    shutil.rmtree(ISOLATED)
shutil.copytree(SOURCE, ISOLATED)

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
    meta = {}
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

    rec = {"action": "login", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    click_element(w, hwnd, "#login-form input[name='identifier']", dpr, rec)
    for _ in range(24):
        send_vk(0x08)
    send_text("dbguser3")
    click_element(w, hwnd, "#login-form input[name='password']", dpr, rec)
    for _ in range(24):
        send_vk(0x08)
    send_text("DbgPass123!")
    click_element(w, hwnd, "#login-form button[type='submit']", dpr, rec)
    time.sleep(0.2)
    send_vk(VK_RETURN)
    time.sleep(4.0)
    rec["reached_workspace"] = not bool(w.evaluate_js("document.getElementById('app-panel').classList.contains('hidden')"))
    rec["login_error"] = w.evaluate_js("document.getElementById('error') ? document.getElementById('error').textContent : ''")
    meta["login"] = rec

    rec = {"action": "e start operation", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    hidden = True
    for attempt in range(3):
        click_element(w, hwnd, "button[data-view='executions']", dpr, rec)
        time.sleep(1.0)
        hidden = bool(w.evaluate_js("document.getElementById('view-executions').classList.contains('hidden')"))
        if not hidden:
            break
    rec["executions_attempts"] = attempt + 1
    rec["executions_hidden"] = hidden
    project_id = "258165be01b6b55edb89ad605882f7ee"
    rec["form_scroll_ok"] = scroll_until_fit(w, hwnd, "#executions-project", "", dpr, {})
    field_click = click_element(w, hwnd, "#executions-project", dpr, {})
    rec["project_field_click"] = field_click[1]
    rec["active_after_project_click"] = w.evaluate_js("document.activeElement ? (document.activeElement.id || document.activeElement.tagName) : ''")
    for _ in range(50):
        send_vk(0x08)
    send_text(project_id)
    time.sleep(0.3)
    rec["active_after_typing"] = w.evaluate_js("document.activeElement ? (document.activeElement.id || document.activeElement.tagName) : ''")
    rec["project_input_value"] = w.evaluate_js("document.getElementById('executions-project') ? document.getElementById('executions-project').value : ''")
    click_element(w, hwnd, "#executions-refresh-btn", dpr, {})
    time.sleep(2.5)
    rec["executions_message"] = w.evaluate_js("document.getElementById('executions-message') ? document.getElementById('executions-message').textContent : ''")
    rec["ui_row_text"] = w.evaluate_js("document.querySelector('#executions-body tr') ? document.querySelector('#executions-body tr').textContent.slice(0,160) : ''")
    rec["execution_id"] = "c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c"
    rec["fit_ok"] = scroll_until_fit(w, hwnd, "#executions-body tr", "#view-executions h2", dpr, rec)
    rec["result"] = "captured executions row"
    capture(hwnd, "action-e-start-operation.png")
    meta["e"] = rec

    rec = {"action": "f open execution detail", "foreground_ok_before": None, "foreground_fixed": False}
    ensure_foreground(hwnd, rec)
    click_element(w, hwnd, "#executions-body tr", dpr, rec)
    time.sleep(2.0)
    rec["fit_ok"] = scroll_until_fit(w, hwnd, "#execution-detail", "#executions-body tr", dpr, rec)
    rec["detail_text"] = w.evaluate_js("document.getElementById('execution-detail') ? document.getElementById('execution-detail').textContent.slice(0,400) : ''")
    rec["result"] = "captured execution detail"
    capture(hwnd, "action-f-execution-detail.png")
    meta["f"] = rec

    with open(os.path.join(ROOT, "scratchpad", "round165_capture_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, sort_keys=True)
    time.sleep(0.5)
    try:
        w.destroy()
    except Exception:
        pass

webview.start(func=lambda: worker(window))
