"""Supervised local execution worker service.

The worker in ``execution_worker`` runs one process. This module adds a small
supervisor that runs the worker as a detached background service:

- ``start`` spawns a detached supervisor process. The supervisor writes a pid
  file, a state file and a log file under the worker state directory, then runs
  the real worker as its child process.
- ``status`` reads the state file and checks that the supervisor process is
  alive.
- ``stop`` asks the supervisor to stop, waits for it, and removes the pid file.
- The supervisor restarts the child when the child exits without a stop
  request. Each restart is written to the log and counted in the state file. A
  clean stop is not a restart.
- The child is the real ``chaosmind.collab.execution_worker`` module, so the
  existing recover-on-start step runs before the first poll.

State directory: ``CHAOSMIND_WORKER_STATE`` if set, else ``.inqoris/worker``
relative to the current directory.

Standard library only. Cross platform: Windows uses process creation flags and
``taskkill``; POSIX uses a new session and process groups.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

STATE_ENV = "CHAOSMIND_WORKER_STATE"
DEFAULT_STATE_DIR = os.path.join(".inqoris", "worker")
PID_FILE = "worker.pid"
STATE_FILE = "worker.json"
LOG_FILE = "worker.log"
STOP_FILE = "stop.request"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def state_dir() -> str:
    raw = os.environ.get(STATE_ENV)
    if raw is not None and raw.strip():
        return os.path.abspath(raw.strip())
    return os.path.abspath(DEFAULT_STATE_DIR)


def paths() -> dict:
    base = state_dir()
    return {
        "dir": base,
        "pid": os.path.join(base, PID_FILE),
        "state": os.path.join(base, STATE_FILE),
        "log": os.path.join(base, LOG_FILE),
        "stop": os.path.join(base, STOP_FILE),
    }


def project_root() -> str:
    # src/chaosmind/collab/worker_service.py -> repository root
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(os.path.dirname(os.path.dirname(here)))


def pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(
            process_query_limited_information, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def read_state() -> dict:
    target = paths()["state"]
    try:
        with open(target, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(state: dict) -> None:
    target = paths()["state"]
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(state, handle, sort_keys=True, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    # On Windows the atomic replace can fail with PermissionError when another
    # process briefly holds the target open; retry instead of crashing.
    for attempt in range(10):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.05)


def _log(message: str) -> None:
    line = "%s %s" % (_now_iso(), message)
    try:
        with open(paths()["log"], "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
    except OSError:
        pass


def _child_env() -> dict:
    env = os.environ.copy()
    root = project_root()
    src = os.path.join(root, "src")
    existing = env.get("PYTHONPATH", "")
    parts = [p for p in existing.split(os.pathsep) if p]
    if src not in parts:
        parts.insert(0, src)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


def _detached_flags() -> dict:
    if os.name == "nt":
        flags = 0
        for name in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP",
                     "CREATE_NO_WINDOW"):
            flags |= getattr(subprocess, name, 0)
        return {"creationflags": flags}
    return {"start_new_session": True}


def worker_command(threads: int, interval: float, db_path=None) -> list:
    cmd = [sys.executable, "-m", "chaosmind.collab.execution_worker",
           "--threads", str(threads),
           "--poll-interval", str(interval)]
    if db_path:
        cmd.extend(["--db", db_path])
    return cmd


def supervisor_command(threads: int, interval: float, db_path=None) -> list:
    cmd = [sys.executable, "-m", "chaosmind.collab.worker_service",
           "--supervise", "--threads", str(threads),
           "--interval", str(interval)]
    if db_path:
        cmd.extend(["--db", db_path])
    return cmd


def _terminate_process(proc: subprocess.Popen, timeout: float = 10.0) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
    except OSError:
        pass
    deadline = time.time() + timeout
    while time.time() < deadline and proc.poll() is None:
        time.sleep(0.1)
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False)
        except OSError:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


def _kill_pid(pid) -> None:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False)
        except OSError:
            pass
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except OSError:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass


def start_service(threads: int = 2, interval: float = 0.5,
                  db_path=None, wait_seconds: float = 15.0) -> dict:
    p = paths()
    os.makedirs(p["dir"], exist_ok=True)
    current = read_state()
    if current and pid_alive(current.get("supervisor_pid")):
        return {"started": False, "already_running": True, "state": current,
                "paths": p}
    if os.path.exists(p["pid"]):
        try:
            os.remove(p["pid"])
        except OSError:
            pass
    if os.path.exists(p["stop"]):
        try:
            os.remove(p["stop"])
        except OSError:
            pass
    log = open(p["log"], "a", encoding="utf-8")
    try:
        proc = subprocess.Popen(
            supervisor_command(threads, interval, db_path),
            cwd=project_root(), env=_child_env(),
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            close_fds=True, **_detached_flags())
    finally:
        log.close()
    deadline = time.time() + wait_seconds
    state = {}
    while time.time() < deadline:
        state = read_state()
        if state.get("supervisor_pid") == proc.pid and pid_alive(proc.pid):
            break
        time.sleep(0.1)
    return {"started": True, "already_running": False, "supervisor_pid": proc.pid,
            "state": state, "paths": p}


def status() -> dict:
    p = paths()
    state = read_state()
    pid = state.get("supervisor_pid")
    if not pid:
        try:
            with open(p["pid"], "r", encoding="utf-8") as handle:
                pid = int(handle.read().strip() or 0)
        except (OSError, ValueError):
            pid = None
    running = bool(pid) and pid_alive(pid) and state.get("status") != "stopped"
    return {"running": running, "pid": pid if running else None,
            "state": state, "paths": p}


def format_status(info: dict) -> list:
    state = info.get("state") or {}
    lines = ["status: %s" % ("running" if info["running"] else "stopped")]
    lines.append("pid: %s" % (info["pid"] if info["running"] else "-"))
    lines.append("started_at: %s" % (state.get("started_at") or "-"))
    lines.append("restarts: %s" % state.get("restarts", 0))
    lines.append("log: %s" % info["paths"]["log"])
    return lines


def stop_service(timeout: float = 25.0) -> dict:
    p = paths()
    info = status()
    pid = info["pid"]
    if not info["running"]:
        state = read_state()
        if state:
            state["status"] = "stopped"
            state["child_pid"] = None
            state["stopped_at"] = _now_iso()
            write_state(state)
        for target in (p["pid"], p["stop"]):
            try:
                os.remove(target)
            except OSError:
                pass
        return {"stopped": False, "was_running": False, "state": state,
                "paths": p}
    os.makedirs(p["dir"], exist_ok=True)
    with open(p["stop"], "w", encoding="utf-8") as handle:
        handle.write(_now_iso() + "\n")
    deadline = time.time() + timeout
    while time.time() < deadline and pid_alive(pid):
        time.sleep(0.1)
    if pid_alive(pid):
        _kill_pid(pid)
        deadline = time.time() + 5.0
        while time.time() < deadline and pid_alive(pid):
            time.sleep(0.1)
    try:
        os.remove(p["pid"])
    except OSError:
        pass
    try:
        os.remove(p["stop"])
    except OSError:
        pass
    state = read_state()
    if state:
        state["status"] = "stopped"
        state["child_pid"] = None
        state["stopped_at"] = _now_iso()
        write_state(state)
    return {"stopped": True, "was_running": True, "state": state, "paths": p}


# ----------------------------------------------------------------------
# Supervisor
# ----------------------------------------------------------------------

def run_supervisor(threads: int, interval: float, db_path=None) -> int:
    p = paths()
    os.makedirs(p["dir"], exist_ok=True)
    with open(p["pid"], "w", encoding="utf-8") as handle:
        handle.write("%d\n" % os.getpid())

    child_started_at = _now_iso()
    state = {
        "status": "running",
        "supervisor_pid": os.getpid(),
        "child_pid": None,
        "started_at": child_started_at,
        "restarts": 0,
        "log_path": p["log"],
        "threads": threads,
        "interval": interval,
        "db_path": db_path,
    }
    write_state(state)
    _log("supervisor started pid=%d threads=%d interval=%s"
         % (os.getpid(), threads, interval))

    stop_requested = False
    child = None

    def _stop_signal(signum, frame):  # noqa: ARG001
        nonlocal stop_requested
        stop_requested = True

    for sig_name in ("SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, _stop_signal)
        except (OSError, ValueError):
            pass

    try:
        while not stop_requested:
            if os.path.exists(p["stop"]):
                stop_requested = True
                break
            log_handle = open(p["log"], "a", encoding="utf-8")
            try:
                child = subprocess.Popen(
                    worker_command(threads, interval, db_path),
                    cwd=project_root(), env=_child_env(),
                    stdin=subprocess.DEVNULL, stdout=log_handle,
                    stderr=subprocess.STDOUT, close_fds=True,
                    **_detached_flags())
            finally:
                log_handle.close()
            state["child_pid"] = child.pid
            state["status"] = "running"
            write_state(state)
            _log("child started pid=%d" % child.pid)
            while True:
                if os.path.exists(p["stop"]):
                    stop_requested = True
                    break
                if stop_requested:
                    break
                if child.poll() is not None:
                    break
                time.sleep(0.2)
            if stop_requested:
                _terminate_process(child)
                _log("clean stop child pid=%d" % child.pid)
                break
            code = child.poll()
            _log("child exited pid=%s code=%s" % (child.pid, code))
            state["child_pid"] = None
            state["restarts"] = int(state.get("restarts", 0)) + 1
            state["last_restart_at"] = _now_iso()
            state["last_exit_code"] = code
            write_state(state)
            _log("restart %d after unexpected child exit"
                 % state["restarts"])
            # Brief pause, but stop requests still win.
            for _ in range(5):
                if os.path.exists(p["stop"]):
                    stop_requested = True
                    break
                time.sleep(0.1)
    finally:
        state["status"] = "stopped"
        state["child_pid"] = None
        state["stopped_at"] = _now_iso()
        state["stop_requested"] = stop_requested
        write_state(state)
        try:
            os.remove(p["pid"])
        except OSError:
            pass
        try:
            os.remove(p["stop"])
        except OSError:
            pass
        _log("supervisor stopped pid=%d restarts=%s"
             % (os.getpid(), state.get("restarts", 0)))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m chaosmind.collab.worker_service",
        description="Supervise the local execution worker.")
    parser.add_argument("--supervise", action="store_true",
                        help="Run the supervisor loop (used by worker start).")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--db", default=None)
    args = parser.parse_args(argv)
    if not args.supervise:
        parser.print_help()
        return 2
    return run_supervisor(max(1, args.threads), max(0.05, args.interval), args.db)


if __name__ == "__main__":
    raise SystemExit(main())
