from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from chaosmind.collab.db import Database
from chaosmind.collab.execution_lifecycle import (
    create_execution,
    run_execution,
    list_executions,
)
from chaosmind.collab.plans import update_plan
from chaosmind.collab.server import create_server


def peak_memory_bytes() -> int:
    try:
        usage = resource.getrusage(resource.RUSAGE_SELF)
        if sys.platform == "darwin":
            return int(usage.ru_maxrss)
        return int(usage.ru_maxrss) * 1024
    except Exception:
        pass
    if os.name == "nt":
        try:
            out = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command",
                 "(Get-Process -Id %d).PeakWorkingSet64" % os.getpid()],
                capture_output=True, text=True, timeout=30)
            value = int((out.stdout or "0").strip())
            if value > 0:
                return value
        except Exception:
            pass
    return 0


def remove_db(path):
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            os.remove(path + suffix)
        except FileNotFoundError:
            pass


def seed_project(db):
    now = "2026-01-01T00:00:00Z"
    with db.transaction() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, email, display_name, "
            "bio, password_hash, password_salt, password_iterations, is_active, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("bench-user", "bench", "bench@example.com", "Bench", "", "hash",
             "salt", 1000, 1, now, now))
        conn.execute(
            "INSERT OR IGNORE INTO projects (id, slug, name, description, "
            "owner_id, visibility, status, tags_json, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("bench-project", "bench-project", "Bench Project", "",
             "bench-user", "private", "active", "[]", now, now))
        conn.commit()


def open_db_and_service(db_path):
    started = time.perf_counter()
    httpd, svc = create_server(db_path=db_path, storage_dir=os.path.join(
        os.path.dirname(db_path), "uploads"), host="127.0.0.1", port=0)
    elapsed = time.perf_counter() - started
    # Keep server handles for cleanup by caller.
    return elapsed, httpd, svc


def run_single_operation(svc):
    started = time.perf_counter()
    execution = create_execution(
        svc.db,
        project_reference="bench-project",
        actor_id="bench-user",
        domain="software_debugging",
        request={"seed": 1},
        idempotency_key="single-op",
        operation="workflow.execution",
    )
    run_execution(svc.db, execution["id"])
    return time.perf_counter() - started


def run_bulk(svc, count=1000):
    write_started = time.perf_counter()
    ids = []
    for i in range(count):
        execution = create_execution(
            svc.db,
            project_reference="bench-project",
            actor_id="bench-user",
            domain="software_debugging",
            request={"seed": i},
            idempotency_key="bulk-op-%d" % i,
            operation="workflow.execution",
        )
        ids.append(execution["id"])
        run_execution(svc.db, execution["id"])
    write_elapsed = time.perf_counter() - write_started

    read_started = time.perf_counter()
    rows = list_executions(svc.db, "bench-project", limit=count)
    read_elapsed = time.perf_counter() - read_started
    return write_elapsed, read_elapsed, len(rows), ids


def run_doctor(db_path):
    started = time.perf_counter()
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [SRC_DIR] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p])
    proc = subprocess.run(
        [sys.executable, "-m", "inqoris", "doctor", "--db", db_path],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=300)
    elapsed = time.perf_counter() - started
    return elapsed, proc.returncode, (proc.stdout + proc.stderr).strip()


def summarise(values):
    ordered = sorted(values)
    middle = statistics.median(ordered)
    return {
        "values": [round(v, 6) for v in ordered],
        "middle": round(middle, 6),
        "min": round(min(ordered), 6),
        "max": round(max(ordered), 6),
        "range": round(max(ordered) - min(ordered), 6),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--bulk-count", type=int, default=1000)
    args = parser.parse_args()

    tmp_root = tempfile.mkdtemp(prefix="inqoris-bench-")
    results = {
        "machine": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
        "memory_total_bytes": None,
    }
    # Best-effort total memory on Windows.
    if os.name == "nt":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_uint32),
                    ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            results["memory_total_bytes"] = int(status.ullTotalPhys)
        except Exception:
            pass

    open_times = []
    single_times = []
    write_times = []
    read_times = []
    bulk_total_times = []
    sizes = []
    doctor_times = []
    doctor_results = []

    for run_index in range(args.runs):
        run_dir = os.path.join(tmp_root, "run-%d" % run_index)
        os.makedirs(run_dir, exist_ok=True)
        db_path = os.path.join(run_dir, "platform.db")

        # Open database and service.
        remove_db(db_path)
        elapsed, httpd, svc = open_db_and_service(db_path)
        open_times.append(elapsed)
        try:
            seed_project(svc.db)
            update_plan(svc.db, "starter", max_operations_per_month=1000000)

            # Single operation.
            single_times.append(run_single_operation(svc))

            # Bulk write/read.
            w, r, n, _ids = run_bulk(svc, args.bulk_count)
            write_times.append(w)
            read_times.append(r)
            bulk_total_times.append(w + r)
            sizes.append(os.path.getsize(db_path))
        finally:
            try:
                httpd.housekeeping_stop.set()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass
            try:
                svc.close()
            except Exception:
                pass

        # Doctor (initialised DB from this run).
        d_elapsed, d_rc, d_output = run_doctor(db_path)
        doctor_times.append(d_elapsed)
        doctor_results.append({"returncode": d_rc, "output": d_output})

    results["open_db_and_service_seconds"] = summarise(open_times)
    results["single_operation_seconds"] = summarise(single_times)
    results["write_1000_operations_seconds"] = summarise(write_times)
    results["read_1000_operations_seconds"] = summarise(read_times)
    results["write_plus_read_1000_operations_seconds"] = summarise(bulk_total_times)
    results["database_file_size_bytes"] = summarise(sizes)
    results["doctor_seconds"] = summarise(doctor_times)
    results["doctor_results"] = doctor_results
    results["peak_memory_bytes"] = peak_memory_bytes()

    print(json.dumps(results, indent=2, sort_keys=True))

    # Leave the last run's database in place for inspection.
    shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    main()
