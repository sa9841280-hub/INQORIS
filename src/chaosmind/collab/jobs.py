"""Persistent background job queue for long-running work.

Single-instance SQLite deployment only. Job claiming uses atomic status
transitions; cooperative cancellation and heartbeats are process-local.
"""

from __future__ import annotations

import hmac
import inspect
import json
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from .errors import NotFoundError, ValidationError
from .security import hash_token, redact_text


ACTIVE_STATUSES = ("queued", "running")
TERMINAL_STATUSES = {"completed", "failed", "cancelled", "timed_out"}


class BackgroundJobManager:
    def __init__(self, db, clock, worker_count: int = 0,
                 worker_id: Optional[str] = None,
                 stale_after_seconds: int = 10,
                 heartbeat_interval: float = 0.5,
                 lease_seconds: int = 10):
        self.db = db
        self._clock = clock
        self._handlers: Dict[str, Callable] = {}
        self._handler_timeouts: Dict[str, Optional[int]] = {}
        self._stop = threading.Event()
        self._threads: List[threading.Thread] = []
        self.worker_id = worker_id or uuid.uuid4().hex[:12]
        self.stale_after_seconds = int(stale_after_seconds)
        self.heartbeat_interval = float(heartbeat_interval)
        self.lease_seconds = int(lease_seconds)
        self._cancelled: set = set()
        self._cancelled_lock = threading.Lock()
        if worker_count > 0:
            self.start_workers(worker_count)
        try:
            self.recover_abandoned()
        except Exception:
            pass

    def register(self, job_type: str, handler: Callable,
                 timeout_seconds: Optional[int] = None) -> None:
        self._handlers[job_type] = handler
        self._handler_timeouts[job_type] = timeout_seconds

    def _now(self) -> str:
        return datetime.fromtimestamp(self._clock(), timezone.utc).isoformat()

    def _now_dt(self) -> datetime:
        return datetime.fromtimestamp(self._clock(), timezone.utc)

    def _lease_expiry(self) -> str:
        return (self._now_dt() + timedelta(seconds=self.lease_seconds)).isoformat()

    def _parse_ts(self, value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        try:
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except (ValueError, TypeError):
            return None

    def submit(self, actor_id: str, job_type: str,
               payload: Optional[Dict[str, Any]] = None,
               dedupe_key: Optional[str] = None,
               timeout_seconds: Optional[int] = None,
               max_attempts: Optional[int] = None,
               idempotency_key: Optional[str] = None) -> Dict[str, Any]:
        if job_type not in self._handlers:
            raise ValidationError("unknown job type: " + job_type)
        if dedupe_key is None:
            dedupe_key = idempotency_key
        job_id = uuid.uuid4().hex
        now = self._now()
        attempts_max = int(max_attempts) if max_attempts else 3
        timeout = int(timeout_seconds) if timeout_seconds else (
            self._handler_timeouts.get(job_type) or 300)
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO background_jobs(id, job_type, status, payload_json, "
                    "created_by, created_at, max_attempts, dedupe_key, timeout_seconds, "
                    "heartbeat_at, worker_id, lease_token, lease_expires_at) "
                    "VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL)",
                    (job_id, job_type, json.dumps(payload or {}), actor_id, now,
                     attempts_max, dedupe_key, timeout, now),
                )
        except sqlite3.IntegrityError:
            # Database-enforced deduplication: return the existing active job.
            with self.db.transaction() as conn:
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE dedupe_key = ? "
                    "AND status IN ('queued', 'running') "
                    "ORDER BY created_at DESC, id DESC LIMIT 1",
                    (dedupe_key,),
                ).fetchone()
            if row is None:
                raise
            return self._row(row)
        return self.get(job_id, actor_id)

    def get(self, job_id: str, actor_id: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM background_jobs WHERE id = ?",
                               (job_id,)).fetchone()
        if row is None:
            raise NotFoundError("job not found")
        if actor_id is not None and row["created_by"] != actor_id:
            raise NotFoundError("job not found")
        return self._row(row)

    def list_jobs(self, actor_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM background_jobs WHERE created_by = ? "
                "ORDER BY created_at DESC LIMIT 100",
                (actor_id,),
            ).fetchall()
        return {"jobs": [self._row(r) for r in rows]}

    def cancel(self, job_id: str, actor_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM background_jobs WHERE id = ?",
                               (job_id,)).fetchone()
            if row is None or row["created_by"] != actor_id:
                raise NotFoundError("job not found")
            status = row["status"]
            if status in TERMINAL_STATUSES:
                return self._row(row)
            if status == "queued":
                conn.execute(
                    "UPDATE background_jobs SET status = 'cancelled', cancelled = 1, "
                    "completed_at = ?, cancellation_requested_at = ? WHERE id = ?",
                    (self._now(), self._now(), job_id),
                )
            else:
                conn.execute(
                    "UPDATE background_jobs SET cancelled = 1, "
                    "cancellation_requested_at = COALESCE(cancellation_requested_at, ?) "
                    "WHERE id = ?",
                    (self._now(), job_id),
                )
            conn.execute(
                "INSERT INTO background_job_runs(id, job_id, attempt, status, "
                "started_at, worker_id) VALUES (?, ?, ?, 'cancellation_requested', ?, ?)",
                (uuid.uuid4().hex, job_id, row["attempts"], self._now(), self.worker_id),
            )
        with self._cancelled_lock:
            self._cancelled.add(job_id)
        return self.get(job_id, actor_id)

    def is_cancelled(self, job_id: str) -> bool:
        try:
            with self.db.transaction() as conn:
                row = conn.execute(
                    "SELECT cancelled FROM background_jobs WHERE id = ?",
                    (job_id,)).fetchone()
            if row is None:
                return False
            return bool(row["cancelled"])
        except Exception:
            with self._cancelled_lock:
                return job_id in self._cancelled

    def _lease_matches(self, conn, job_id: str, lease_token: Any) -> bool:
        """Compare the stored lease hash with the in-memory raw token."""
        if not isinstance(lease_token, str) or not lease_token:
            return False
        row = conn.execute(
            "SELECT lease_token, status FROM background_jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
        if row is None or row["status"] != "running":
            return False
        stored = row["lease_token"]
        if not isinstance(stored, str) or not stored:
            return False
        return hmac.compare_digest(stored, hash_token(lease_token))

    def _row(self, row) -> Dict[str, Any]:
        keys = row.keys()
        return {
            "id": row["id"],
            "job_type": row["job_type"],
            "status": row["status"],
            "payload": json.loads(row["payload_json"] or "{}"),
            "result": json.loads(row["result_json"] or "{}"),
            "error": row["error"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "attempts": row["attempts"],
            "max_attempts": row["max_attempts"],
            "progress": row["progress"],
            "dedupe_key": row["dedupe_key"] if "dedupe_key" in keys else None,
            "timeout_seconds": row["timeout_seconds"] if "timeout_seconds" in keys else None,
            "heartbeat_at": row["heartbeat_at"] if "heartbeat_at" in keys else None,
            "worker_id": row["worker_id"] if "worker_id" in keys else None,
            "lease_token": None,
            "lease_expires_at": row["lease_expires_at"] if "lease_expires_at" in keys else None,
            "cancelled": bool(row["cancelled"]) if "cancelled" in keys else False,
            "cancellation_requested_at": (
                row["cancellation_requested_at"] if "cancellation_requested_at" in keys else None),
        }

    def start_workers(self, count: int = 1) -> None:
        for _ in range(max(1, count)):
            t = threading.Thread(target=self._worker_loop, daemon=True,
                                 name="chaosmind-job-worker")
            t.start()
            self._threads.append(t)

    def recover_abandoned(self, stale_seconds: Optional[int] = None) -> int:
        threshold = stale_seconds if stale_seconds is not None else self.stale_after_seconds
        now = self._now_dt()
        recovered = 0
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM background_jobs WHERE status = 'running'"
            ).fetchall()
            for row in rows:
                lease = self._parse_ts(row["lease_expires_at"]) or self._parse_ts(row["heartbeat_at"])
                if lease is not None and lease >= now:
                    continue
                hb = self._parse_ts(row["heartbeat_at"] or row["started_at"])
                if hb is not None and (now - hb).total_seconds() < threshold:
                    continue
                attempts = row["attempts"]
                max_attempts = row["max_attempts"]
                cancelled = bool(row["cancelled"])
                if cancelled:
                    new_status = "cancelled"
                elif attempts < max_attempts:
                    new_status = "queued"
                else:
                    new_status = "failed"
                conn.execute(
                    "UPDATE background_jobs SET status = ?, worker_id = NULL, "
                    "lease_token = NULL, lease_expires_at = NULL, "
                    "completed_at = COALESCE(completed_at, ?), "
                    "error = COALESCE(error, ?) "
                    "WHERE id = ? AND status = 'running'",
                    (new_status, self._now(),
                     "recovered after worker failure or lease expiry", row["id"]),
                )
                conn.execute(
                    "INSERT INTO background_job_runs(id, job_id, attempt, status, "
                    "started_at, completed_at, worker_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (uuid.uuid4().hex, row["id"], attempts, "recovered",
                     row["started_at"] or self._now(), self._now(), self.worker_id),
                )
                recovered += 1
        return recovered

    def process_pending(self, max_jobs: int = 10) -> int:
        processed = 0
        for _ in range(max_jobs):
            job = self._claim_next()
            if job is None:
                break
            self._execute(job)
            processed += 1
        return processed

    def _claim_next(self) -> Optional[Dict[str, Any]]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM background_jobs WHERE status = 'queued' "
                "ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            lease_token = uuid.uuid4().hex
            lease_hash = hash_token(lease_token)
            cur = conn.execute(
                "UPDATE background_jobs SET status = 'running', started_at = ?, "
                "attempts = attempts + 1, heartbeat_at = ?, worker_id = ?, "
                "lease_token = ?, lease_expires_at = ?, cancelled = cancelled "
                "WHERE id = ? AND status = 'queued'",
                (self._now(), self._now(), self.worker_id, lease_hash,
                 self._lease_expiry(), row["id"]),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM background_jobs WHERE id = ?",
                               (row["id"],)).fetchone()
            if row is None:
                return None
            claimed = dict(row)
            # The database stores only the hash; the worker keeps the raw token.
            claimed["lease_token"] = lease_token
            return claimed

    def _call_handler(self, handler, payload, job_id):
        try:
            sig = inspect.signature(handler)
            params = sig.parameters
        except (TypeError, ValueError):
            params = {}
        kwargs = {}
        if "is_cancelled" in params:
            kwargs["is_cancelled"] = lambda: self.is_cancelled(job_id)
        if kwargs:
            try:
                return handler(payload, job_id, **kwargs)
            except TypeError:
                pass
        return handler(payload, job_id)

    def _heartbeat_loop(self, job_id: str, lease_token: str, stop_event: threading.Event) -> None:
        while not stop_event.wait(self.heartbeat_interval):
            try:
                with self.db.transaction() as conn:
                    if not self._lease_matches(conn, job_id, lease_token):
                        return
                    cur = conn.execute(
                        "UPDATE background_jobs SET heartbeat_at = ?, "
                        "lease_expires_at = ? WHERE id = ? AND lease_token = ? "
                        "AND status = 'running'",
                        (self._now(), self._lease_expiry(), job_id,
                         hash_token(lease_token)),
                    )
                if cur.rowcount == 0:
                    return
            except Exception:
                return

    def _execute(self, job: Dict[str, Any]) -> None:
        job_id = job["id"]
        lease_token = job["lease_token"]
        # Fencing: a requeued job whose lease was taken by another worker
        # must abort before it runs its handler or writes any state.
        with self.db.transaction() as conn:
            if not self._lease_matches(conn, job_id, lease_token):
                return
        job_type = job["job_type"]
        handler = self._handlers.get(job_type)
        timeout = job.get("timeout_seconds") or 300
        try:
            timeout = int(timeout)
        except (TypeError, ValueError):
            timeout = 300
        started = self._now()
        run_id = uuid.uuid4().hex
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO background_job_runs(id, job_id, attempt, status, "
                    "started_at, worker_id) VALUES (?, ?, ?, 'running', ?, ?)",
                    (run_id, job_id, job["attempts"], started, self.worker_id),
                )
        except Exception:
            pass

        stop_event = threading.Event()
        hb_thread = threading.Thread(
            target=self._heartbeat_loop, args=(job_id, lease_token, stop_event),
            daemon=True, name="chaosmind-heartbeat")
        hb_thread.start()

        result_holder = {"result": None, "exc": None, "done": False}

        def runner():
            try:
                result_holder["result"] = self._call_handler(
                    handler, json.loads(job["payload_json"] or "{}"), job_id) if handler else {}
            except BaseException as exc:  # noqa: BLE001
                result_holder["exc"] = exc
            finally:
                result_holder["done"] = True

        t = threading.Thread(target=runner, daemon=True, name="chaosmind-job-exec")
        t.start()
        t.join(timeout)
        timed_out = t.is_alive()
        stop_event.set()
        hb_thread.join(timeout=2)

        if timed_out:
            # Cooperative timeout: the thread may still be running. Do not claim
            # that execution stopped. Mark the job failed with retry disabled so
            # it cannot be requeued while the original thread may still run.
            with self.db.transaction() as conn:
                if self._lease_matches(conn, job_id, lease_token):
                    conn.execute(
                        "UPDATE background_jobs SET status = 'failed', error = ?, "
                        "completed_at = ?, worker_id = NULL, lease_token = NULL, "
                        "lease_expires_at = NULL WHERE id = ? AND lease_token = ? "
                        "AND status = 'running'",
                        ("execution timed out after %d seconds; handler may still be "
                         "running (cooperative timeout, not forcibly terminated)" % timeout,
                         self._now(), job_id, hash_token(lease_token)),
                    )
                    # exhaust retries to prevent automatic requeue
                    conn.execute(
                        "UPDATE background_jobs SET attempts = max_attempts "
                        "WHERE id = ? AND lease_token IS NULL", (job_id,))
                    conn.execute(
                        "UPDATE background_job_runs SET status = 'timed_out', "
                        "completed_at = ?, error = ? WHERE id = ?",
                        (self._now(), "execution timed out", run_id),
                    )
            return

        exc = result_holder["exc"]
        if exc is not None:
            err = redact_text(str(exc))[:500]
            with self.db.transaction() as conn:
                if self._lease_matches(conn, job_id, lease_token):
                    row = conn.execute(
                        "SELECT attempts, max_attempts, cancelled FROM background_jobs "
                        "WHERE id = ?", (job_id,)).fetchone()
                    attempts = row["attempts"] if row else 1
                    max_attempts = row["max_attempts"] if row else 3
                    cancelled = bool(row["cancelled"]) if row else False
                    if cancelled:
                        new_status = "cancelled"
                    elif attempts < max_attempts:
                        new_status = "queued"
                    else:
                        new_status = "failed"
                    conn.execute(
                        "UPDATE background_jobs SET status = ?, error = ?, "
                        "completed_at = ?, worker_id = NULL, lease_token = NULL, "
                        "lease_expires_at = NULL WHERE id = ? AND lease_token = ? "
                        "AND status = 'running'",
                        (new_status, err,
                         (self._now() if new_status in ("failed", "cancelled") else None),
                         job_id, hash_token(lease_token)),
                    )
                    conn.execute(
                        "UPDATE background_job_runs SET status = ?, completed_at = ?, "
                        "error = ? WHERE id = ?",
                        (new_status, self._now(), err, run_id),
                    )
            return

        # handler returned successfully
        cancelled = self.is_cancelled(job_id)
        with self.db.transaction() as conn:
            if not self._lease_matches(conn, job_id, lease_token):
                return
            if cancelled:
                conn.execute(
                    "UPDATE background_jobs SET status = 'cancelled', "
                    "completed_at = ?, worker_id = NULL, lease_token = NULL, "
                    "lease_expires_at = NULL, progress = 1.0 "
                    "WHERE id = ? AND lease_token = ? AND status = 'running'",
                    (self._now(), job_id, hash_token(lease_token)),
                )
                conn.execute(
                    "UPDATE background_job_runs SET status = 'cancelled', "
                    "completed_at = ? WHERE id = ?", (self._now(), run_id))
            else:
                result = result_holder["result"]
                conn.execute(
                    "UPDATE background_jobs SET status = 'completed', "
                    "result_json = ?, completed_at = ?, progress = 1.0, "
                    "worker_id = NULL, lease_token = NULL, lease_expires_at = NULL, "
                    "heartbeat_at = ? WHERE id = ? AND lease_token = ? "
                    "AND status = 'running' AND cancelled = 0",
                    (json.dumps(result or {}), self._now(), self._now(), job_id,
                     hash_token(lease_token)),
                )
                conn.execute(
                    "UPDATE background_job_runs SET status = 'completed', "
                    "completed_at = ? WHERE id = ?", (self._now(), run_id))

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            job = self._claim_next()
            if job is None:
                time.sleep(0.5)
                continue
            self._execute(job)
            time.sleep(0.1)

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=2)

    def health(self) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            queued = conn.execute(
                "SELECT COUNT(*) AS c FROM background_jobs WHERE status = 'queued'"
            ).fetchone()["c"]
            running = conn.execute(
                "SELECT COUNT(*) AS c FROM background_jobs WHERE status = 'running'"
            ).fetchone()["c"]
        alive = sum(1 for t in self._threads if t.is_alive())
        return {
            "worker_id": self.worker_id,
            "worker_count": len(self._threads),
            "workers_alive": alive,
            "queued_jobs": queued,
            "running_jobs": running,
            "heartbeat_interval_seconds": self.heartbeat_interval,
            "lease_seconds": self.lease_seconds,
            "stale_after_seconds": self.stale_after_seconds,
            "single_instance_only": True,
            "timeout_model": "cooperative; Python threads are not forcibly terminated",
        }
