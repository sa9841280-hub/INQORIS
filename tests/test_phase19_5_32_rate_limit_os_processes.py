"""Phase 19.5.32 OS-process SQLite HTTP rate limiter proof (Round 68)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest

from chaosmind.collab.db import Database


def _can_spawn_python_child() -> bool:
    try:
        proc = subprocess.Popen(
            [sys.executable, "-c", "print('ok')"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        out, _err = proc.communicate(timeout=10)
        return proc.returncode == 0 and out.strip() == "ok"
    except (OSError, subprocess.SubprocessError):
        return False


_CAN_SPAWN = _can_spawn_python_child()

_CHILD_CODE = (
    "import os, sys, time\n"
    "from chaosmind.collab.db import Database\n"
    "from chaosmind.collab.rate_limit import SQLiteRateLimiter\n"
    "db_path, ready_path, go_path, limit_s, win_s = sys.argv[1:6]\n"
    "db = Database(db_path)\n"
    "limiter = SQLiteRateLimiter(db, limit=int(limit_s), window_seconds=float(win_s))\n"
    "try:\n"
    "    open(ready_path, 'w', encoding='utf-8').write('ready')\n"
    "    deadline = time.monotonic() + 15.0\n"
    "    while not os.path.exists(go_path):\n"
    "        if time.monotonic() > deadline:\n"
    "            raise TimeoutError('barrier wait timed out')\n"
    "        time.sleep(0.01)\n"
    "    for idx in range(4):\n"
    "        print(f'{idx}:{limiter.allow(\"shared-key\")}', flush=True)\n"
    "finally:\n"
    "    db.close()\n"
)


class RateLimitOSProcessTests(unittest.TestCase):
    @unittest.skipUnless(_CAN_SPAWN, "platform cannot spawn Python child processes")
    def test_limit_enforced_across_two_os_processes(self):
        with tempfile.TemporaryDirectory(
            prefix="p19-5-32-ratelimit-os-", ignore_cleanup_errors=True
        ) as tmp:
            db_path = os.path.join(tmp, "platform.db")
            go_path = os.path.join(tmp, "go.marker")
            db = Database(db_path)
            try:
                self.assertEqual(db.schema_version(), 36)
            finally:
                db.close()

            src_dir = os.path.abspath(
                os.path.join(os.path.dirname(__file__), "..", "src")
            )
            env = dict(os.environ)
            env["PYTHONPATH"] = (
                src_dir + os.pathsep + env["PYTHONPATH"]
                if env.get("PYTHONPATH") else src_dir
            )

            ready_paths = [os.path.join(tmp, f"ready-{i}.marker") for i in range(2)]
            procs = [
                subprocess.Popen(
                    [sys.executable, "-c", _CHILD_CODE, db_path, rp, go_path, "4", "60.0"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
                )
                for rp in ready_paths
            ]
            try:
                deadline = time.monotonic() + 15.0
                while not all(os.path.exists(p) for p in ready_paths):
                    if time.monotonic() > deadline:
                        self.fail("child processes did not reach startup barrier")
                    time.sleep(0.01)
                with open(go_path, "w", encoding="utf-8") as f:
                    f.write("go")
                outputs = [proc.communicate(timeout=20) for proc in procs]
            finally:
                for proc in procs:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=5)

            all_lines = []
            for idx, (proc, (out, err)) in enumerate(zip(procs, outputs)):
                self.assertEqual(proc.returncode, 0, f"child {idx} failed: {err}")
                lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
                self.assertEqual(len(lines), 4, f"child {idx} stdout: {out!r}")
                all_lines.extend(lines)

            self.assertEqual(len(all_lines), 8)
            results = []
            for line in all_lines:
                req_idx, allowed_text = line.split(":", 1)
                self.assertIn(req_idx, {"0", "1", "2", "3"})
                self.assertIn(allowed_text, {"True", "False"})
                results.append(allowed_text == "True")
            self.assertEqual(results.count(True), 4)
            self.assertEqual(results.count(False), 4)

            db_after = Database(db_path)
            try:
                self.assertEqual(db_after.schema_version(), 36)
            finally:
                db_after.close()


if __name__ == "__main__":
    unittest.main()
