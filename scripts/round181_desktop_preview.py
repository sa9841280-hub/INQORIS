"""Round 181 Part 3: Extract the Cycle 9 portable preview zip to a clean folder,
seed a local user + project + run via the packaged backend, launch INQORIS.exe
(real pywebview window), and capture real desktop window screenshots using PrintWindow.
"""

from __future__ import annotations

import ctypes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZIP_PATH = ROOT / "dist" / "INQORIS-0.1.0rc9-design-preview-x64-portable.zip"
CLEAN_BASE = Path(os.environ["TEMP"]) / "inqoris-cycle9-preview"
APP_DIR = CLEAN_BASE / "app"
LOCALAPPDATA_DIR = CLEAN_BASE / "localappdata"
DATA_DIR = LOCALAPPDATA_DIR / "INQORIS"
OUT_DIR = ROOT / "docs" / "evidence" / "design01" / "cycle9" / "desktop"
PRINTWINDOW = ROOT / "scratchpad" / "capture_pw_dpi.ps1"

PS_CAPTURE = r"""param([int]$Hwnd,[string]$Out)
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class PW {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
  [DllImport("user32.dll")] public static extern IntPtr GetWindowDC(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);
  [DllImport("gdi32.dll")] public static extern IntPtr CreateCompatibleDC(IntPtr hdc);
  [DllImport("gdi32.dll")] public static extern IntPtr CreateCompatibleBitmap(IntPtr hdc, int nWidth, int nHeight);
  [DllImport("gdi32.dll")] public static extern IntPtr SelectObject(IntPtr hdc, IntPtr hgdiobj);
  [DllImport("gdi32.dll")] public static extern bool DeleteObject(IntPtr hObject);
  [DllImport("gdi32.dll")] public static extern bool DeleteDC(IntPtr hdc);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint nFlags);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left,Top,Right,Bottom; }
}
"@
[PW]::SetProcessDPIAware() | Out-Null
$rect = New-Object PW+RECT
[PW]::GetWindowRect([IntPtr]$Hwnd, [ref]$rect) | Out-Null
$w = $rect.Right - $rect.Left
$h = $rect.Bottom - $rect.Top
$hdcWindow = [PW]::GetWindowDC([IntPtr]$Hwnd)
$hdcMem = [PW]::CreateCompatibleDC($hdcWindow)
$hBitmap = [PW]::CreateCompatibleBitmap($hdcWindow, $w, $h)
$old = [PW]::SelectObject($hdcMem, $hBitmap)
[PW]::PrintWindow([IntPtr]$Hwnd, $hdcMem, 2) | Out-Null
[PW]::SelectObject($hdcMem, $old) | Out-Null
$bmp = [System.Drawing.Image]::FromHbitmap($hBitmap)
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
[PW]::DeleteObject($hBitmap) | Out-Null
[PW]::DeleteDC($hdcMem) | Out-Null
[PW]::ReleaseDC([IntPtr]$Hwnd, $hdcWindow) | Out-Null
Write-Host "saved $Out ${w}x${h}"
"""

USER = "previewuser"
PASSWORD = "Password123!"
PROJECT_NAME = "Checkout Service Audit"

user32 = ctypes.windll.user32

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_KEYUP = 0x0002
VK_CONTROL = 0x11
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_K = 0x4B


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort), ("wParamH", ctypes.c_ushort)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _U)]


def _send(inputs):
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def _vk(vk):
    _send([INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk))])
    time.sleep(0.03)
    _send([INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, dwFlags=KEYEVENTF_KEYUP))])
    time.sleep(0.05)


def _ctrl_k():
    _send([INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=VK_CONTROL))])
    time.sleep(0.03)
    _send([INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=VK_K))])
    time.sleep(0.03)
    _send([INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=VK_K, dwFlags=KEYEVENTF_KEYUP))])
    time.sleep(0.03)
    _send([INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=VK_CONTROL, dwFlags=KEYEVENTF_KEYUP))])
    time.sleep(0.2)


def _text(s: str):
    for ch in s:
        _send([
            INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wScan=ord(ch), dwFlags=KEYEVENTF_UNICODE)),
            INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wScan=ord(ch), dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)),
        ])
        time.sleep(0.015)


def _click_at(x: int, y: int):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    _send([INPUT(type=INPUT_MOUSE, ki=KEYBDINPUT())]) if False else None
    down = INPUT(type=INPUT_MOUSE)
    down.mi.dwFlags = MOUSEEVENTF_LEFTDOWN
    up = INPUT(type=INPUT_MOUSE)
    up.mi.dwFlags = MOUSEEVENTF_LEFTUP
    _send([down])
    time.sleep(0.05)
    _send([up])
    time.sleep(0.08)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _api(base: str, method: str, path: str, body=None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _seed_db(exe: Path) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db_path = DATA_DIR / "desktop.db"
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["LOCALAPPDATA"] = str(LOCALAPPDATA_DIR)
    proc = subprocess.Popen(
        [str(exe), "serve-backend", "serve", "--db", str(db_path), "--host", "127.0.0.1", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                urllib.request.urlopen(base + "/api/health", timeout=2).read()
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("Seed backend did not answer /api/health")
        reg = _api(base, "POST", "/api/auth/register", {
            "username": USER, "email": f"{USER}@example.com", "display_name": "Preview Owner", "password": PASSWORD
        })
        tok = reg["token"]
        proj = _api(base, "POST", "/api/projects", {"name": PROJECT_NAME, "visibility": "private"}, token=tok)
        _api(base, "POST", f"/api/projects/{proj['id']}/executions", {
            "domain": "software_debugging", "operation": "workflow.execution", "request": {}, "idempotency_key": "desk-seed-1"
        }, token=tok)
        # Seed dark theme in localStorage via webview later; DB stays fresh & real.
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def _find_window(pid: int, timeout: float = 30.0) -> int:
    matched = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        proc_id = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
        if proc_id.value == pid:
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value
                if "INQORIS" in title:
                    matched.append(hwnd)
        return True

    deadline = time.time() + timeout
    while time.time() < deadline:
        matched.clear()
        user32.EnumWindows(EnumWindowsProc(cb), 0)
        if matched:
            return int(matched[0])
        time.sleep(0.3)
    raise RuntimeError("Could not find visible INQORIS desktop window")


def _png_size(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _capture(hwnd: int, name: str) -> dict:
    PRINTWINDOW.parent.mkdir(parents=True, exist_ok=True)
    if not PRINTWINDOW.is_file():
        PRINTWINDOW.write_text(PS_CAPTURE, encoding="utf-8")
    out = OUT_DIR / f"{name}.png"
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PRINTWINDOW), "-Hwnd", str(hwnd), "-Out", str(out)],
        capture_output=True, text=True, check=True,
    )
    w, h = _png_size(out)
    digest = _sha256(out)
    print(f"captured {out.name}: {w}x{h} sha={digest[:12]} ({res.stdout.strip()})")
    return {"file": out.name, "width": w, "height": h, "sha256": digest}


def main() -> None:
    if not ZIP_PATH.is_file():
        raise FileNotFoundError(ZIP_PATH)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.png"):
        old.unlink()
    if CLEAN_BASE.exists():
        shutil.rmtree(CLEAN_BASE, ignore_errors=True)
    APP_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ZIP_PATH, "r") as zf:
        zf.extractall(APP_DIR)
    exe = APP_DIR / "INQORIS.exe"
    if not exe.is_file():
        raise FileNotFoundError(exe)

    _seed_db(exe)

    env = os.environ.copy()
    env["LOCALAPPDATA"] = str(LOCALAPPDATA_DIR)
    env["APPDATA"] = str(LOCALAPPDATA_DIR)
    proc = subprocess.Popen([str(exe)], cwd=str(APP_DIR), env=env)
    records = []
    try:
        hwnd = _find_window(proc.pid, timeout=35)
        time.sleep(3.5)
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.8)
        rect = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        ww = rect.right - rect.left
        wh = rect.bottom - rect.top
        print(f"window rect: ({rect.left},{rect.top}) {ww}x{wh}")

        # 1. Redesigned sign-in screen in real desktop window
        records.append({**_capture(hwnd, "desktop-signin"), "state": "Real pywebview window on redesigned Sign in screen"})

        # Click identifier input on the right card (approx 72% across, 50% down)
        # Better: click inside window center-right first, then send Tab chain? Actually click near identifier input directly.
        _click_at(rect.left + int(ww * 0.72), rect.top + int(wh * 0.49))
        time.sleep(0.15)
        _text(USER)
        _vk(VK_TAB)
        _text(PASSWORD)
        _vk(VK_RETURN)
        time.sleep(2.5)
        records.append({**_capture(hwnd, "desktop-home"), "state": "Real pywebview window on redesigned Home dashboard"})

        # 3. Open project via Ctrl+K command palette
        _ctrl_k()
        time.sleep(0.4)
        _text(PROJECT_NAME)
        time.sleep(0.4)
        _vk(VK_RETURN)
        time.sleep(2.0)
        records.append({**_capture(hwnd, "desktop-project"), "state": f"Real pywebview window with project '{PROJECT_NAME}' open"})

        # 4. Open operation via Ctrl+K command palette
        _ctrl_k()
        time.sleep(0.4)
        _text("Code review workflow")
        time.sleep(0.4)
        _vk(VK_RETURN)
        time.sleep(1.8)
        records.append({**_capture(hwnd, "desktop-operation"), "state": "Real pywebview window with 'Code review workflow' operation open"})
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        # Clean up any leftover serve-backend child from this temp app dir
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-Process INQORIS -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '*inqoris-cycle9-preview*' } | Stop-Process -Force"],
            check=False,
        )

    zip_bytes = ZIP_PATH.stat().st_size
    zip_sha = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()
    meta = {
        "round": 181,
        "cycle": 9,
        "zip_file": ZIP_PATH.name,
        "zip_size_bytes": zip_bytes,
        "zip_sha256": zip_sha,
        "extracted_to": str(APP_DIR),
        "unsigned": True,
        "local_only": True,
        "captures": records,
    }
    (OUT_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"desktop preview captures: {len(records)} saved in {OUT_DIR}")


if __name__ == "__main__":
    main()
