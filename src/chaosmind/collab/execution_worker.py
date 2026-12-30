"""Background execution worker for ``workflow_executions`` rows.

SQLite only, standard library only, no network. This worker is an addition
beside the HTTP run route. The HTTP run route stays synchronous; the worker is
the asynchronous path. Neither path changes the other.

Behaviour
---------
- Poll ``workflow_executions`` for ``queued`` rows, oldest first. Optional
  project scope filter.
- Claim each row with the existing ``claim_execution``. A lost claim (two
  workers or two threads race for the same row) is skipped, not an error.
- Run the claimed row with the existing ``run_execution``, which uses the real
  ``run_domain_workflow``. Success and failure are written by the existing
  ``record_success`` and ``record_failure`` functions.
- Heartbeat ``workflow_executions.heartbeat_at`` while a job runs. A job that
  passes the job time limit is recorded ``failed`` with ``failure_code="timeout"``
  and a clear message. The worker stays alive and takes the next job. A late
  finish from the timed-out job thread cannot change the terminal status.
- Fixed number of worker threads (bounded concurrency).
- Safe shutdown on SIGINT and SIGTERM, and a ``stop()`` method: stop polling,
  let running jobs finish or hit their limit, then exit with no row left
  ``running``.
- Restart recovery on start: calls ``recover_stale_executions`` once with the
  configured stale timeout. A recovered stale ``running`` row goes to its
  documented state: ``unknown`` with reason ``stale heartbeat``. Unknown rows
  are never retried automatically.
- Failed rows are not retried automatically. Retry stays a manual API call.
- One log line per state change on stderr: execution id, status, attempt and
  elapsed seconds.

Configuration (environment variables)
-------------------------------------
- ``CHAOSMIND_WORKER_THREADS``: worker thread count, default ``2``.
- ``CHAOSMIND_WORKER_POLL_INTERVAL``: poll interval seconds, default ``0.5``.
- ``CHAOSMIND_WORKER_JOB_TIMEOUT``: job time limit seconds, default ``300``.
- ``CHAOSMIND_WORKER_STALE_SECONDS``: stale heartbeat timeout seconds for
  restart recovery, default ``300``.
- ``CHAOSMIND_WORKER_HEARTBEAT_INTERVAL``: heartbeat interval seconds,
  default ``1.0``.
- ``CHAOSMIND_WORKER_PROJECT``: optional project id or slug scope.
- Database path uses the standard app variable ``CHAOSMIND_DB_PATH``
  (default ``chaosmind_platform.db``), or the ``--db`` option.

Run by hand
-----------
::

    CHAOSMIND_DB_PATH=platform.db PYTHONPATH=src python -m chaosmind.collab.execution_worker --threads 2 --once
    PYTHONPATH=src python -m chaosmind.collab.execution_worker --once --project <project-id>
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from .db import Database
from .execution_lifecycle import (
    claim_execution,
    get_execution,
    record_failure,
    recover_stale_executions,
    run_execution,
)


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        return default


class WorkerConfig:
    """Worker settings. Values come from environment variables by default."""

    def __init__(
        self,
        threads: int = 2,
        poll_interval: float = 0.5,
        job_timeout: float = 300.0,
        stale_seconds: float = 300.0,
        heartbeat_interval: float = 1.0,
        project: Optional[str] = None,
    ):
        self.threads = max(1, int(threads))
        self.poll_interval = max(0.01, float(poll_interval))
        self.job_timeout = max(0.05, float(job_timeout))
        self.stale_seconds = max(0.0, float(stale_seconds))
        self.heartbeat_interval = max(0.05, float(heartbeat_interval))
        self.project = project or None

    @classmethod
    def from_env(cls) -> "WorkerConfig":
        return cls(
            threads=_env_int("CHAOSMIND_WORKER_THREADS", 2),
            poll_interval=_env_float("CHAOSMIND_WORKER_POLL_INTERVAL", 0.5),
            job_timeout=_env_float("CHAOSMIND_WORKER_JOB_TIMEOUT", 300.0),
            stale_seconds=_env_float("CHAOSMIND_WORKER_STALE_SECONDS", 300.0),
            heartbeat_interval=_env_float(
                "CHAOSMIND_WORKER_HEARTBEAT_INTERVAL", 1.0),
            project=os.environ.get("CHAOSMIND_WORKER_PROJECT") or None,
        )


class ExecutionWorker:
    """Claim and run queued workflow_executions rows in fixed worker threads.

    ``runner`` is a constructor seam for tests. When it is None, the worker
    uses the real ``run_domain_workflow`` path inside ``run_execution``.
    """

    def __init__(
        self,
        db: Database,
        config: Optional[WorkerConfig] = None,
        runner: Optional[Callable[[Dict[str, Any]], Any]] = None,
        log_stream: Any = None,
    ):
        self.db = db
        self.config = config or WorkerConfig.from_env()
        self._runner = runner
        self._log_stream = log_stream or sys.stderr
        self.worker_id = uuid.uuid4().hex[:12]
        self._state_lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._threads: List[threading.Thread] = []
        self._stats = {
            "claimed": 0,
            "succeeded": 0,
            "failed": 0,
            "timed_out": 0,
            "skipped": 0,
            "recovered": 0,
        }
        self._claimed_ids: List[str] = []
        self._once = False
        self._recovery_done = False

    # ------------------------------------------------------------------
    # Observability
    # ------------------------------------------------------------------
    def _log(self, execution_id: Optional[str], status: str,
             attempt: Any, elapsed: float) -> None:
        line = (
            "execution_worker worker=%s execution=%s status=%s attempt=%s elapsed=%.3fs"
            % (self.worker_id, execution_id or "-", status,
               attempt if attempt is not None else "-", float(elapsed))
        )
        with self._log_lock:
            try:
                self._log_stream.write(line + "\n")
                self._log_stream.flush()
            except Exception:
                pass

    def stats(self) -> Dict[str, int]:
        """Return the worker counters.

        The three outcome counters are read back from the database for the
        rows this worker claimed. The row is the single source of truth: a
        reader that sees a row in its final state always sees that row in the
        counts. A counter that is incremented after the row write leaves a
        window where the row says ``succeeded`` and the counter still says 0,
        which is what made the timeout test flaky.

        ``claimed``, ``skipped`` and ``recovered`` stay in memory: they are
        events, not row states.
        """
        with self._state_lock:
            claimed = self._stats["claimed"]
            skipped = self._stats["skipped"]
            recovered = self._stats["recovered"]
            claimed_ids = list(self._claimed_ids)
        succeeded = 0
        failed = 0
        timed_out = 0
        for execution_id in claimed_ids:
            try:
                row = get_execution(self.db, execution_id)
            except Exception:
                continue
            if not isinstance(row, dict):
                continue
            status = row.get("status")
            if status == "succeeded":
                succeeded += 1
            elif status == "failed":
                if row.get("failure_code") == "timeout":
                    timed_out += 1
                else:
                    failed += 1
        return {
            "claimed": claimed,
            "succeeded": succeeded,
            "failed": failed,
            "timed_out": timed_out,
            "skipped": skipped,
            "recovered": recovered,
        }

    @property
    def claimed_ids(self) -> List[str]:
        with self._state_lock:
            return list(self._claimed_ids)

    def is_alive(self) -> bool:
        return any(t.is_alive() for t in list(self._threads))

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def request_stop(self) -> None:
        self._stop_event.set()

    def stop(self) -> None:
        """Stop polling, wait for running jobs to finish or hit the limit."""
        self._stop_event.set()
        for t in list(self._threads):
            if t.is_alive():
                t.join(timeout=self.config.job_timeout + 5.0)

    def _recover_on_start(self) -> None:
        if self._recovery_done:
            return
        self._recovery_done = True
        try:
            recovered = recover_stale_executions(
                self.db, timeout_seconds=self.config.stale_seconds)
        except Exception:
            return
        for eid in recovered:
            attempt = 0
            try:
                row = get_execution(self.db, eid)
                attempt = row.get("attempt_count", 0)
            except Exception:
                pass
            with self._state_lock:
                self._stats["recovered"] += 1
            self._log(eid, "recovered", attempt, 0.0)

    def _scope_values(self) -> Optional[List[str]]:
        project = self.config.project
        if not project:
            return None
        values = {str(project)}
        try:
            with self.db.transaction() as conn:
                row = conn.execute(
                    "SELECT id FROM projects WHERE id = ? OR slug = ? COLLATE NOCASE",
                    (project, project),
                ).fetchone()
            if row is not None:
                values.add(row["id"])
        except Exception:
            pass
        return sorted(values)

    def _claim_next(self) -> Optional[str]:
        scope = self._scope_values()
        sql = "SELECT id FROM workflow_executions WHERE status = 'queued'"
        params: List[Any] = []
        if scope:
            sql += " AND project_id IN (%s)" % ",".join("?" for _ in scope)
            params.extend(scope)
        sql += " ORDER BY created_at ASC, id ASC LIMIT 25"
        try:
            with self.db.transaction() as conn:
                rows = conn.execute(sql, params).fetchall()
        except Exception:
            return None
        candidates = [r["id"] for r in rows]
        for eid in candidates:
            if self._stop_event.is_set():
                return None
            try:
                won = claim_execution(self.db, eid)
            except Exception:
                won = False
            if not won:
                with self._state_lock:
                    self._stats["skipped"] += 1
                self._log(eid, "skipped", 0, 0.0)
                continue
            with self._state_lock:
                self._stats["claimed"] += 1
                self._claimed_ids.append(eid)
            attempt = 0
            try:
                row = get_execution(self.db, eid)
                attempt = row.get("attempt_count", 0)
            except Exception:
                pass
            self._log(eid, "claimed", attempt, 0.0)
            return eid
        return None

    def _heartbeat_loop(self, execution_id: str, stop_event: threading.Event) -> None:
        while not stop_event.wait(self.config.heartbeat_interval):
            try:
                with self.db.immediate_transaction() as conn:
                    now = _now_iso()
                    conn.execute(
                        "UPDATE workflow_executions SET heartbeat_at = ?, updated_at = ? "
                        "WHERE id = ? AND status = 'running'",
                        (now, now, execution_id),
                    )
                    conn.commit()
            except Exception:
                return

    def _execute_job(self, execution_id: str) -> None:
        started = time.time()
        attempt = 0
        try:
            row = get_execution(self.db, execution_id)
            attempt = row.get("attempt_count", 0)
        except Exception:
            pass
        hb_stop = threading.Event()
        hb_thread = threading.Thread(
            target=self._heartbeat_loop, args=(execution_id, hb_stop),
            daemon=True, name="chaosmind-exec-heartbeat")
        hb_thread.start()
        holder: Dict[str, Any] = {"result": None, "exc": None}

        def job() -> None:
            try:
                holder["result"] = run_execution(
                    self.db, execution_id, runner=self._runner, claimed=True)
            except BaseException as exc:  # noqa: BLE001
                holder["exc"] = exc

        job_thread = threading.Thread(
            target=job, daemon=True, name="chaosmind-exec-job")
        job_thread.start()
        job_thread.join(self.config.job_timeout)
        timed_out = job_thread.is_alive()
        hb_stop.set()
        hb_thread.join(timeout=2.0)
        elapsed = time.time() - started

        if timed_out:
            exc = TimeoutError(
                "execution exceeded job time limit of %s seconds"
                % self.config.job_timeout)
            try:
                record_failure(self.db, execution_id, exc,
                               failure_code="timeout")
            except Exception:
                pass
            self._log(execution_id, "timed_out", attempt, elapsed)
            return

        if holder["exc"] is not None:
            exc = holder["exc"]
            try:
                record_failure(self.db, execution_id, exc)
            except Exception:
                pass
            self._log(execution_id, "failed", attempt, elapsed)
            return

        result = holder["result"]
        if isinstance(result, dict):
            status = result.get("status")
            attempt = result.get("attempt_count", attempt)
        else:
            status = None
        if status == "succeeded":
            # The count is read from the row in stats(), so a reader can never
            # see the final row before the count.
            self._log(execution_id, "succeeded", attempt, elapsed)
        elif status == "failed":
            self._log(execution_id, "failed", attempt, elapsed)
        else:
            self._log(execution_id, str(status or "unknown"), attempt, elapsed)

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            eid = self._claim_next()
            if eid is None:
                if self._once:
                    return
                self._stop_event.wait(self.config.poll_interval)
                continue
            self._execute_job(eid)

    def _spawn_threads(self, once: bool) -> None:
        self._stop_event.clear()
        self._once = once
        self._recover_on_start()
        self._threads = []
        for index in range(self.config.threads):
            t = threading.Thread(
                target=self._worker_loop, daemon=True,
                name="chaosmind-exec-worker-%d" % index)
            t.start()
            self._threads.append(t)

    def start(self) -> None:
        """Start polling in the background; returns when threads are up."""
        if any(t.is_alive() for t in list(self._threads)):
            return
        self._spawn_threads(once=False)

    def run_once(self) -> Dict[str, int]:
        """Drain queued rows and return when no queued work is left."""
        self._spawn_threads(once=True)
        for t in list(self._threads):
            t.join()
        return self.stats()


# ----------------------------------------------------------------------
# Command line entry
# ----------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m chaosmind.collab.execution_worker",
        description="Run queued workflow executions in this process.")
    parser.add_argument("--db", default=None,
                        help="SQLite DB path (default CHAOSMIND_DB_PATH).")
    parser.add_argument("--threads", type=int, default=None,
                        help="Worker thread count.")
    parser.add_argument("--poll-interval", type=float, default=None,
                        help="Poll interval seconds.")
    parser.add_argument("--job-timeout", type=float, default=None,
                        help="Job time limit seconds.")
    parser.add_argument("--stale-seconds", type=float, default=None,
                        help="Stale heartbeat timeout seconds for recovery.")
    parser.add_argument("--heartbeat-interval", type=float, default=None,
                        help="Heartbeat interval seconds.")
    parser.add_argument("--project", default=None,
                        help="Optional project id or slug scope.")
    parser.add_argument("--once", action="store_true",
                        help="Drain queued rows and exit.")
    return parser


def config_from_args(args: argparse.Namespace) -> WorkerConfig:
    cfg = WorkerConfig.from_env()
    if args.threads is not None:
        cfg.threads = max(1, int(args.threads))
    if args.poll_interval is not None:
        cfg.poll_interval = max(0.01, float(args.poll_interval))
    if args.job_timeout is not None:
        cfg.job_timeout = max(0.05, float(args.job_timeout))
    if args.stale_seconds is not None:
        cfg.stale_seconds = max(0.0, float(args.stale_seconds))
    if args.heartbeat_interval is not None:
        cfg.heartbeat_interval = max(0.05, float(args.heartbeat_interval))
    if args.project is not None:
        cfg.project = args.project or None
    return cfg




def _read_worker_concurrency(db) -> int:
    try:
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT value FROM user_preferences WHERE key = 'worker_concurrency' "
                "ORDER BY updated_at DESC LIMIT 1").fetchone()
        if row is not None:
            return max(1, min(4, int(row["value"])))
    except Exception:
        pass
    return 2

def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    cfg = config_from_args(args)
    db_path = (args.db or os.environ.get("CHAOSMIND_DB_PATH")
               or "chaosmind_platform.db")
    db = Database(db_path)
    if args.threads is None:
        cfg.threads = _read_worker_concurrency(db)
    worker = ExecutionWorker(db, config=cfg)
    stats: Dict[str, int] = {}
    stop_signal = threading.Event()
    previous: Dict[Any, Any] = {}

    def _handle(signum, frame):  # noqa: ARG001
        stop_signal.set()
        worker.request_stop()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            previous[sig] = signal.signal(sig, _handle)
        except Exception:
            pass

    try:
        if args.once:
            worker.run_once()
        else:
            worker.start()
            while not stop_signal.is_set() and worker.is_alive():
                time.sleep(0.1)
            worker.stop()
    except KeyboardInterrupt:
        worker.request_stop()
        worker.stop()
    finally:
        worker.request_stop()
        worker.stop()
        for sig, handler in previous.items():
            try:
                signal.signal(sig, handler)
            except Exception:
                pass
        stats = worker.stats()
        db.close()
    print(json.dumps(stats, sort_keys=True), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
