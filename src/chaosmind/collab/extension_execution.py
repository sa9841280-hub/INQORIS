"""Phase 17 extension execution runtime.

This module turns registered and authorized extensions into controlled,
executable capabilities. External extension work runs in a supervised separate
process. The main INQORIS process remains the authority for authorization,
quotas, audit and evidence acceptance.

See architecture/ADR-017-EXTENSION-EXECUTION.md.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .errors import (
    ConflictError,
    ExecutionError,
    ForbiddenError,
    NotFoundError,
    PlatformError,
    QuotaExceededError,
    ValidationError,
)
from .extension_schema import ensure_extension_schema
from .security import seal_secret, unseal_secret

PROTOCOL_VERSION = "1"

# Defaults (overridable via env).
DEFAULT_MAX_CONCURRENT = int(os.environ.get("INQORIS_EXT_MAX_CONCURRENT", "4"))
DEFAULT_MAX_PER_MINUTE = int(os.environ.get("INQORIS_EXT_MAX_PER_MINUTE", "60"))
DEFAULT_MAX_DURATION = int(os.environ.get("INQORIS_EXT_MAX_DURATION", "15"))
DEFAULT_MAX_INPUT_BYTES = int(os.environ.get("INQORIS_EXT_MAX_INPUT_BYTES", "262144"))
DEFAULT_MAX_OUTPUT_BYTES = int(os.environ.get("INQORIS_EXT_MAX_OUTPUT_BYTES", "262144"))
DEFAULT_MAX_EXTENSION_CONCURRENT = int(
    os.environ.get("INQORIS_EXT_MAX_EXTENSION_CONCURRENT", "2"))
DEFAULT_MAX_STDERR_BYTES = int(
    os.environ.get("INQORIS_EXT_MAX_STDERR_BYTES", "65536"))


class _OrgQuota:
    def __init__(self, org_id: str):
        self.org_id = org_id
        self.lock = threading.Lock()
        self.concurrent = 0
        self.extension_concurrent: Dict[str, int] = {}
        self.recent: List[float] = []  # timestamps of starts in last 60s
        self.total_duration_ms = 0


class ExtensionSupervisor:
    """Supervises external extension worker processes."""

    def __init__(self, max_concurrent: int = DEFAULT_MAX_CONCURRENT):
        self.global_sem = threading.Semaphore(max_concurrent)
        self._quotas: Dict[str, _OrgQuota] = {}
        self._quotas_lock = threading.Lock()

    def _quota(self, org_id: str) -> _OrgQuota:
        with self._quotas_lock:
            q = self._quotas.get(org_id)
            if q is None:
                q = _OrgQuota(org_id)
                self._quotas[org_id] = q
            return q

    def check_quota(self, org_id: str, extension_id: str,
                    input_bytes: int, max_duration: int,
                    max_concurrent: int = DEFAULT_MAX_CONCURRENT,
                    max_per_minute: int = DEFAULT_MAX_PER_MINUTE,
                    max_input_bytes: int = DEFAULT_MAX_INPUT_BYTES) -> None:
        q = self._quota(org_id)
        now = time.time()
        with q.lock:
            if q.concurrent >= max_concurrent:
                raise QuotaExceededError("organization concurrent execution limit reached")
            if q.extension_concurrent.get(extension_id, 0) >= DEFAULT_MAX_EXTENSION_CONCURRENT:
                raise QuotaExceededError(
                    "extension concurrent execution limit reached")
            q.recent = [t for t in q.recent if now - t < 60.0]
            if len(q.recent) >= max_per_minute:
                raise QuotaExceededError("organization execution frequency limit reached")
            if input_bytes > max_input_bytes:
                raise QuotaExceededError("input exceeds size limit")

    def acquire(self, org_id: str, extension_id: str) -> None:
        q = self._quota(org_id)
        with q.lock:
            q.concurrent += 1
            q.extension_concurrent[extension_id] = (
                q.extension_concurrent.get(extension_id, 0) + 1)
            q.recent.append(time.time())

    def release(self, org_id: str, extension_id: str, duration_ms: int) -> None:
        q = self._quota(org_id)
        with q.lock:
            q.concurrent = max(0, q.concurrent - 1)
            q.extension_concurrent[extension_id] = max(
                0, q.extension_concurrent.get(extension_id, 0) - 1)
            q.total_duration_ms += duration_ms

    def run_worker(self, request: Dict[str, Any],
                   timeout_seconds: int,
                   max_output_bytes: int) -> Dict[str, Any]:
        """Spawn the worker, send request, return parsed response dict."""
        # Minimal environment for the worker: do not leak the host process's
        # secrets or unrelated configuration into the extension process.
        allowed_keys = {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR",
            "PYTHONPATH", "PYTHONHOME", "LANG", "LC_ALL", "LC_CTYPE",
        }
        env = {k: v for k, v in os.environ.items()
               if k.upper() in allowed_keys}
        src_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), "..", ".."))
        # ensure src on path
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = src_path + (os.pathsep + existing if existing else "")
        worker_module = "chaosmind.collab.extension_worker"
        proc = None
        job_handle = None
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", worker_module],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, env=env, text=False,
            )
            if os.name == "nt":
                job_handle = self._create_windows_job()
                if job_handle is not None:
                    self._assign_process_to_job(job_handle, proc.pid)
            payload = (json.dumps(request, separators=(",", ":")) + "\n").encode(
                "utf-8")
            if len(payload) > DEFAULT_MAX_INPUT_BYTES + 4096:
                self._kill(proc)
                raise QuotaExceededError("request payload too large")

            # Write the request, then close stdin so the worker sees EOF.
            try:
                proc.stdin.write(payload)
                proc.stdin.close()
            except (BrokenPipeError, OSError):
                try:
                    proc.stdin.close()
                except Exception:  # noqa: BLE001
                    pass

            stderr_limit = min(max_output_bytes,
                               DEFAULT_MAX_STDERR_BYTES)
            combined_limit = max_output_bytes + stderr_limit

            stdout_chunks: List[bytes] = []
            stderr_chunks: List[bytes] = []
            stdout_bytes = 0
            stderr_bytes = 0
            exceeded = {"stream": None}
            state_lock = threading.Lock()

            def _read_stream(pipe: Any, chunks: List[bytes],
                             is_stdout: bool) -> None:
                nonlocal stdout_bytes, stderr_bytes
                try:
                    while True:
                        data = pipe.read(4096)
                        if not data:
                            break
                        with state_lock:
                            if is_stdout:
                                stdout_bytes += len(data)
                                over = stdout_bytes > max_output_bytes
                            else:
                                stderr_bytes += len(data)
                                over = stderr_bytes > stderr_limit
                            total = stdout_bytes + stderr_bytes
                            combined_over = total > combined_limit
                        chunks.append(data)
                        if over or combined_over:
                            with state_lock:
                                if exceeded["stream"] is None:
                                    exceeded["stream"] = (
                                        "stdout" if is_stdout else "stderr")
                                    if combined_over and not over:
                                        exceeded["stream"] = "combined"
                            self._kill(proc)
                            break
                finally:
                    try:
                        pipe.close()
                    except Exception:  # noqa: BLE001
                        pass

            t_out = threading.Thread(
                target=_read_stream,
                args=(proc.stdout, stdout_chunks, True), daemon=True)
            t_err = threading.Thread(
                target=_read_stream,
                args=(proc.stderr, stderr_chunks, False), daemon=True)
            t_out.start()
            t_err.start()

            # Wait for both readers to finish or for a timeout.
            deadline = time.time() + max(1, int(timeout_seconds))
            timed_out = False
            while t_out.is_alive() or t_err.is_alive():
                if time.time() >= deadline:
                    timed_out = True
                    self._kill(proc)
                    break
                t_out.join(timeout=0.1)
                t_err.join(timeout=0.1)
            # Final join to collect remaining output.
            t_out.join(timeout=5)
            t_err.join(timeout=5)

            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._kill(proc)
                try:
                    proc.wait(timeout=5)
                except Exception:  # noqa: BLE001
                    pass

            stdout = b"".join(stdout_chunks)
            stderr = b"".join(stderr_chunks)

            if timed_out:
                return {"status": "failure",
                        "error": {"code": "timeout",
                                  "message": "extension execution timed out"},
                        "result": None, "metrics": {}}
            if exceeded["stream"] is not None:
                return {"status": "failure",
                        "error": {"code": "oversized_output",
                                  "message": "extension output exceeded limit (%s)"
                                  % exceeded["stream"]},
                        "result": None, "metrics": {}}
            if proc.returncode not in (0, None) and proc.returncode != 0:
                msg = stderr.decode("utf-8", "replace")[:500]
                return {"status": "failure",
                        "error": {"code": "worker_crash",
                                  "message": "worker exited %d: %s"
                                  % (proc.returncode, msg)},
                        "result": None, "metrics": {}}
            if not stdout.strip():
                if proc.returncode not in (0, None):
                    msg = stderr.decode("utf-8", "replace")[:500]
                    return {"status": "failure",
                            "error": {"code": "worker_crash",
                                      "message": "worker exited %d: %s"
                                      % (proc.returncode, msg)},
                            "result": None, "metrics": {}}
                return {"status": "failure",
                        "error": {"code": "invalid_output",
                                  "message": "worker returned no output"},
                        "result": None, "metrics": {}}
            try:
                response = json.loads(stdout.decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                return {"status": "failure",
                        "error": {"code": "invalid_output",
                                  "message": "worker returned invalid JSON: %s"
                                  % exc},
                        "result": None, "metrics": {}}
            if not isinstance(response, dict):
                return {"status": "failure",
                        "error": {"code": "invalid_output",
                                  "message": "worker response is not an object"},
                        "result": None, "metrics": {}}
            return response
        except Exception as exc:  # noqa: BLE001
            if proc is not None:
                self._kill(proc)
            return {"status": "failure",
                    "error": {"code": "execution_error",
                              "message": str(exc)},
                    "result": None, "metrics": {}}
        finally:
            if job_handle is not None:
                try:
                    ctypes.windll.kernel32.CloseHandle(job_handle)
                except Exception:  # noqa: BLE001
                    pass

    @staticmethod
    def _create_windows_job() -> Any:
        if os.name != "nt":
            return None
        try:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.windll.kernel32
            job = kernel32.CreateJobObjectW(None, None)
            if not job:
                return None
            # Configure: kill on close, one active process, memory limit.
            class _IOCounters(ctypes.Structure):
                _fields_ = [("ReadOperationCount", ctypes.c_ulonglong),
                            ("WriteOperationCount", ctypes.c_ulonglong),
                            ("OtherOperationCount", ctypes.c_ulonglong),
                            ("ReadTransferCount", ctypes.c_ulonglong),
                            ("WriteTransferCount", ctypes.c_ulonglong),
                            ("OtherTransferCount", ctypes.c_ulonglong)]
            class _BasicLimit(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                            ("PerJobUserTimeLimit", ctypes.c_longlong),
                            ("LimitFlags", ctypes.c_uint32),
                            ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t),
                            ("ActiveProcessLimit", ctypes.c_uint32),
                            ("Affinity", ctypes.c_size_t),
                            ("PriorityClass", ctypes.c_uint32),
                            ("SchedulingClass", ctypes.c_uint32)]
            class _ExtLimit(ctypes.Structure):
                _fields_ = [("BasicLimitInformation", _BasicLimit),
                            ("IoInfo", _IOCounters),
                            ("ProcessMemoryLimit", ctypes.c_size_t),
                            ("JobMemoryLimit", ctypes.c_size_t),
                            ("PeakProcessMemoryUsed", ctypes.c_size_t),
                            ("PeakJobMemoryUsed", ctypes.c_size_t)]
            limit = _ExtLimit()
            flags = 0x2000 | 0x8  # KILL_ON_JOB_CLOSE | ACTIVE_PROCESS
            try:
                mem_mb = int(os.environ.get(
                    "INQORIS_EXT_WORKER_MEMORY_LIMIT_MB", "256"))
            except ValueError:
                mem_mb = 256
            limit.BasicLimitInformation.LimitFlags = flags | 0x100  # PROCESS_MEMORY
            limit.BasicLimitInformation.ActiveProcessLimit = 1
            limit.ProcessMemoryLimit = mem_mb * 1024 * 1024
            info_class = 9  # JobObjectExtendedLimitInformation
            ok = kernel32.SetInformationJobObject(
                job, info_class, ctypes.byref(limit),
                ctypes.sizeof(limit))
            if not ok:
                kernel32.CloseHandle(job)
                return None
            return job
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _assign_process_to_job(job_handle: Any, pid: int) -> bool:
        if os.name != "nt" or not job_handle:
            return False
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            # Open the process with PROCESS_SET_QUOTA | PROCESS_TERMINATE.
            handle = kernel32.OpenProcess(0x0200 | 0x0001, False, pid)
            if not handle:
                return False
            try:
                ok = kernel32.AssignProcessToJobObject(job_handle, handle)
                return bool(ok)
            finally:
                kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _kill(proc: Any) -> None:
        # Best-effort termination of the worker and any child processes it
        # may have spawned. Ordinary process termination only; this is not
        # an OS-enforced sandbox.
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=5,
                )
            else:
                try:
                    os.killpg(proc.pid, 9)
                except Exception:  # noqa: BLE001
                    proc.kill()
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ExtensionExecutionMixin:
    """Execution, quotas and signature-aware governance for extensions."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.extension_supervisor = ExtensionSupervisor()

    # ------------------------------------------------------------------
    # Quota config (DB-backed limits, org-scoped)
    # ------------------------------------------------------------------
    def _ensure_quota_row(self, conn: Any, org_id: str) -> Any:
        row = conn.execute(
            "SELECT * FROM extension_quotas WHERE org_id = ?", (org_id,)).fetchone()
        if row is None:
            now = _now()
            conn.execute(
                "INSERT INTO extension_quotas (org_id, max_concurrent, "
                "max_per_minute, max_duration_seconds, max_input_bytes, "
                "max_output_bytes, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (org_id, DEFAULT_MAX_CONCURRENT, DEFAULT_MAX_PER_MINUTE,
                 DEFAULT_MAX_DURATION, DEFAULT_MAX_INPUT_BYTES,
                 DEFAULT_MAX_OUTPUT_BYTES, now),
            )
            row = conn.execute(
                "SELECT * FROM extension_quotas WHERE org_id = ?", (org_id,)).fetchone()
        return row

    def get_extension_quota(self, actor_id: Optional[str],
                            org_reference: str) -> Dict[str, Any]:
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "viewer")
            row = self._ensure_quota_row(conn, org["id"])
            return {"quota": {
                "organization_id": org["id"],
                "max_concurrent": row["max_concurrent"],
                "max_per_minute": row["max_per_minute"],
                "max_duration_seconds": row["max_duration_seconds"],
                "max_input_bytes": row["max_input_bytes"],
                "max_output_bytes": row["max_output_bytes"],
                "updated_at": row["updated_at"],
            }}

    def set_extension_quota(self, actor_id: Optional[str],
                            org_reference: str, **limits: Any) -> Dict[str, Any]:
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            org = self._require_org_role(conn, org_reference, actor_id, "admin")
            row = self._ensure_quota_row(conn, org["id"])
            fields = {}
            for key in ("max_concurrent", "max_per_minute",
                        "max_duration_seconds", "max_input_bytes",
                        "max_output_bytes"):
                if key in limits and limits[key] is not None:
                    val = limits[key]
                    if not isinstance(val, int) or isinstance(val, bool) or val < 1:
                        raise ValidationError("%s must be a positive integer" % key)
                    fields[key] = val
            if fields:
                fields["updated_at"] = _now()
                assignments = ", ".join("%s = ?" % k for k in fields)
                params = list(fields.values()) + [org["id"]]
                conn.execute(
                    "UPDATE extension_quotas SET %s WHERE org_id = ?" % assignments,
                    params)
            row = conn.execute(
                "SELECT * FROM extension_quotas WHERE org_id = ?", (org["id"],)).fetchone()
            return {"quota": {
                "organization_id": org["id"],
                "max_concurrent": row["max_concurrent"],
                "max_per_minute": row["max_per_minute"],
                "max_duration_seconds": row["max_duration_seconds"],
                "max_input_bytes": row["max_input_bytes"],
                "max_output_bytes": row["max_output_bytes"],
                "updated_at": row["updated_at"],
            }}

    # ------------------------------------------------------------------
    # Trusted signers
    # ------------------------------------------------------------------
    def list_trusted_signers(self, actor_id: Optional[str],
                             org_reference: Optional[str] = None) -> Dict[str, Any]:
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            if org_reference is not None:
                self._require_org_role(conn, org_reference, actor_id, "viewer")
            rows = conn.execute(
                "SELECT key_id, label, created_at, revoked_at "
                "FROM extension_trusted_signers ORDER BY key_id").fetchall()
            return {"signers": [
                {"key_id": r["key_id"], "label": r["label"],
                 "created_at": r["created_at"], "revoked_at": r["revoked_at"],
                 "active": r["revoked_at"] is None} for r in rows]}

    def add_trusted_signer(self, actor_id: Optional[str], key_id: str,
                           secret: Optional[str] = None,
                           label: Optional[str] = None,
                           key_type: str = "hmac",
                           public_key: Optional[str] = None) -> Dict[str, Any]:
        if not isinstance(key_id, str) or not key_id.strip():
            raise ValidationError("key_id is required")
        if key_type not in ("hmac", "ed25519"):
            raise ValidationError("unsupported key_type")
        if key_type == "hmac":
            if not isinstance(secret, str) or not secret:
                raise ValidationError("secret is required")
            material = seal_secret(secret, self.db)
        else:
            if not isinstance(public_key, str) or not public_key:
                raise ValidationError("public_key is required")
            material = public_key
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            now = _now()
            conn.execute(
                "INSERT INTO extension_trusted_signers (key_id, secret, label, "
                "created_at, revoked_at, key_type) VALUES (?, ?, ?, ?, NULL, ?) "
                "ON CONFLICT(key_id) DO UPDATE SET secret=excluded.secret, "
                "label=excluded.label, revoked_at=NULL, key_type=excluded.key_type",
                (key_id.strip(), material, (label or "").strip() or None,
                 now, key_type),
            )
            self._activity(conn, actor_id, "extension.signer_added",
                           target_type="extension_signer", target_id=key_id.strip(),
                           summary="trusted signer %s" % key_id.strip())
        return {"key_id": key_id.strip(), "label": label}

    def revoke_trusted_signer(self, actor_id: Optional[str],
                              key_id: str) -> Dict[str, Any]:
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            conn.execute(
                "UPDATE extension_trusted_signers SET revoked_at = ? "
                "WHERE key_id = ?", (_now(), key_id))
            self._activity(conn, actor_id, "extension.signer_revoked",
                           target_type="extension_signer", target_id=key_id,
                           summary="revoked signer %s" % key_id)
        return {"key_id": key_id, "revoked": True}

    def _trusted_keys_map(self) -> Dict[str, str]:
        keys: Dict[str, str] = {}
        # From DB.
        try:
            ensure_extension_schema(self.db)
            with self.db.transaction() as conn:
                rows = conn.execute(
                    "SELECT key_id, secret, key_type FROM extension_trusted_signers "
                    "WHERE revoked_at IS NULL").fetchall()
            for r in rows:
                ktype = (r["key_type"] or "hmac").lower()
                if ktype == "ed25519":
                    keys[r["key_id"]] = r["secret"]
                else:
                    keys[r["key_id"]] = unseal_secret(r["secret"], self.db)
        except PlatformError:
            raise
        except Exception:  # noqa: BLE001
            pass
        # From env (overrides/adds).
        keys.update(__import__("chaosmind.collab.extension_signatures",
                               fromlist=["x"]).trusted_keys_from_env())
        return keys

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------
    def _validate_inputs(self, inputs: Any, max_bytes: int) -> Dict[str, Any]:
        if inputs is None:
            inputs = {}
        if not isinstance(inputs, dict):
            raise ValidationError("inputs must be a JSON object")
        encoded = json.dumps(inputs, sort_keys=True, separators=(",", ":"),
                             allow_nan=False)
        if len(encoded.encode("utf-8")) > max_bytes:
            raise ValidationError("inputs are too large")
        return json.loads(encoded)

    def _validate_evidence_outputs(self, findings: Any) -> List[Dict[str, Any]]:
        if findings is None:
            return []
        if not isinstance(findings, list):
            raise ValidationError("findings must be a list")
        cleaned: List[Dict[str, Any]] = []
        for item in findings:
            if not isinstance(item, dict):
                raise ValidationError("each finding must be an object")
            required = ("finding_type", "summary")
            for field in required:
                if field not in item:
                    raise ValidationError("finding missing %s" % field)
            finding_type = item.get("finding_type")
            if not isinstance(finding_type, str) or not finding_type.strip():
                raise ValidationError("finding_type must be a non-empty string")
            summary = item.get("summary")
            if not isinstance(summary, str) or not summary.strip():
                raise ValidationError("summary must be a non-empty string")
            evidence_ids = item.get("evidence_ids", [])
            if not isinstance(evidence_ids, list):
                raise ValidationError("evidence_ids must be a list")
            confidence = item.get("confidence", 0.5)
            if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
                raise ValidationError("confidence must be a number")
            confidence = max(0.0, min(1.0, float(confidence)))
            cleaned.append({
                "finding_type": finding_type.strip(),
                "summary": summary.strip()[:2000],
                "evidence_ids": [str(x) for x in evidence_ids][:50],
                "confidence": confidence,
                # Provenance: never upgraded to independently verified.
                "generated_by_extension": True,
                "verified": False,
                "authority": "generated",
            })
        return cleaned

    def _acquire_quota_lease(self, org_id: str, extension_id: str,
                            execution_id: str, input_bytes: int,
                            max_concurrent: int, max_per_minute: int,
                            max_input_bytes: int, max_duration: int) -> None:
        """Atomically reserve a cross-process quota slot.

        Uses a SQLite ``BEGIN IMMEDIATE`` transaction so that concurrent
        processes (and threads) cannot both pass the limit check. The lease
        expires after ``max_duration`` plus a grace period so that a crashed
        worker does not permanently consume the quota.
        """
        if input_bytes > max_input_bytes:
            raise QuotaExceededError("input exceeds size limit")
        ensure_extension_schema(self.db)
        grace = max(30, max_duration)
        now = time.time()
        expires = now + max_duration + grace
        # Rate-limit window: last 60 seconds.
        window_start = now - 60.0
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS extension_quota_leases ("
                "id TEXT PRIMARY KEY, org_id TEXT NOT NULL, "
                "extension_id TEXT NOT NULL, execution_id TEXT, "
                "acquired_at REAL NOT NULL, expires_at REAL NOT NULL, "
                "released_at REAL, duration_ms INTEGER)"
            )
            # Active concurrent leases (not released and not expired).
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM extension_quota_leases "
                "WHERE org_id = ? AND released_at IS NULL "
                "AND expires_at > ?", (org_id, now),
            ).fetchone()
            if int(row["c"]) >= max_concurrent:
                raise QuotaExceededError(
                    "organization concurrent execution limit reached")
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM extension_quota_leases "
                "WHERE org_id = ? AND extension_id = ? "
                "AND released_at IS NULL AND expires_at > ?",
                (org_id, extension_id, now),
            ).fetchone()
            if int(row["c"]) >= DEFAULT_MAX_EXTENSION_CONCURRENT:
                raise QuotaExceededError(
                    "extension concurrent execution limit reached")
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM extension_quota_leases "
                "WHERE org_id = ? AND acquired_at >= ?",
                (org_id, window_start),
            ).fetchone()
            if int(row["c"]) >= max_per_minute:
                raise QuotaExceededError(
                    "organization execution frequency limit reached")
            conn.execute(
                "INSERT INTO extension_quota_leases "
                "(id, org_id, extension_id, execution_id, acquired_at, "
                "expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                (execution_id, org_id, extension_id, execution_id, now, expires),
            )

    def cleanup_stale_quota_leases(self) -> int:
        """Remove expired quota leases. Returns number removed."""
        try:
            ensure_extension_schema(self.db)
        except Exception:  # noqa: BLE001
            return 0
        now = time.time()
        try:
            with self.db.transaction() as conn:
                cur = conn.execute(
                    "DELETE FROM extension_quota_leases "
                    "WHERE released_at IS NULL AND expires_at <= ?", (now,))
                return int(cur.rowcount or 0)
        except Exception:  # noqa: BLE001
            return 0

    def recover_stale_executions(self) -> int:
        """Recover interrupted extension executions.

        Extension execution records are written only after completion, so there
        are no 'running' rows. This method cleans stale quota leases and
        returns the number of leases removed.
        """
        return self.cleanup_stale_quota_leases()

    def _release_quota_lease(self, execution_id: str, duration_ms: int) -> None:
        now = time.time()
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "UPDATE extension_quota_leases SET released_at = ?, "
                    "duration_ms = ? WHERE execution_id = ? "
                    "AND released_at IS NULL",
                    (now, int(duration_ms), execution_id),
                )
        except Exception:  # noqa: BLE001
            # Best-effort release; lease still expires by time.
            pass

    def _ensure_idempotency_table(self, conn: Any) -> None:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS idempotency_keys ("
            "org_id TEXT NOT NULL, key TEXT NOT NULL, "
            "request_hash TEXT NOT NULL, status TEXT NOT NULL, "
            "response_json TEXT, created_at REAL NOT NULL, "
            "expires_at REAL NOT NULL, PRIMARY KEY (org_id, key))"
        )

    def _idempotency_reserve(self, org_id: str, key: str,
                             request_hash: str,
                             ttl_seconds: int = 3600) -> Any:
        """Reserve an idempotency key. Returns ('replay', obj) or ('new', None)."""
        ensure_extension_schema(self.db)
        now = time.time()
        expires = now + ttl_seconds
        try:
            with self.db.immediate_transaction() as conn:
                self._ensure_idempotency_table(conn)
                row = conn.execute(
                    "SELECT request_hash, response_json, expires_at "
                    "FROM idempotency_keys WHERE org_id = ? AND key = ?",
                    (org_id, key),
                ).fetchone()
                if row is not None:
                    if float(row["expires_at"]) <= now:
                        conn.execute(
                            "DELETE FROM idempotency_keys "
                            "WHERE org_id = ? AND key = ?", (org_id, key))
                    else:
                        if row["request_hash"] != request_hash:
                            raise ConflictError(
                                "idempotency key reused with a different request")
                        if row["response_json"] is not None:
                            return ("replay",
                                    json.loads(row["response_json"]))
                        raise ConflictError(
                            "request with this idempotency key is in progress")
                conn.execute(
                    "INSERT INTO idempotency_keys (org_id, key, request_hash, "
                    "status, response_json, created_at, expires_at) "
                    "VALUES (?, ?, ?, 'in_progress', NULL, ?, ?)",
                    (org_id, key, request_hash, now, expires),
                )
            return ("new", None)
        except sqlite3.IntegrityError:
            # Concurrent insert; re-read.
            with self.db.transaction() as conn:
                row = conn.execute(
                    "SELECT request_hash, response_json, expires_at "
                    "FROM idempotency_keys WHERE org_id = ? AND key = ?",
                    (org_id, key),
                ).fetchone()
            if row is None:
                raise
            if row["request_hash"] != request_hash:
                raise ConflictError(
                    "idempotency key reused with a different request")
            if row["response_json"] is not None:
                return ("replay", json.loads(row["response_json"]))
            raise ConflictError(
                "request with this idempotency key is in progress")

    def _idempotency_complete(self, org_id: str, key: str,
                              response: Any) -> None:
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "UPDATE idempotency_keys SET response_json = ?, "
                    "status = 'completed' WHERE org_id = ? AND key = ?",
                    (json.dumps(response, sort_keys=True), org_id, key),
                )
        except Exception:  # noqa: BLE001
            pass

    def execute_extension(self, actor_id: Optional[str],
                          extension_id: str,
                          capability: str,
                          permission: str,
                          inputs: Any = None,
                          required_version: Optional[str] = None,
                          timeout_seconds: Optional[int] = None,
                          correlation_id: Optional[str] = None,
                          idempotency_key: Optional[str] = None) -> Dict[str, Any]:
        ensure_extension_schema(self.db)

        # Authorization (membership, capability, permission, active status).
        auth = self.authorize_extension_operation(
            actor_id, extension_id, capability, permission)
        # authorize returns dict; re-read row for manifest.
        with self.db.transaction() as conn:
            row, org = self._require_extension(conn, actor_id, extension_id, "viewer")
            # Version compatibility.
            if required_version is not None and row["version"] != required_version:
                raise ConflictError(
                    "extension version %s does not match required %s"
                    % (row["version"], required_version))
            extension = self._extension_dict(row)
            org_id = org["id"]

        # Quota config.
        with self.db.transaction() as conn:
            qrow = self._ensure_quota_row(conn, org_id)
            max_duration = qrow["max_duration_seconds"]
            max_input = qrow["max_input_bytes"]
            max_output = qrow["max_output_bytes"]
            max_concurrent_org = qrow["max_concurrent"]

        if timeout_seconds is None:
            timeout_seconds = max_duration
        timeout_seconds = max(1, min(int(timeout_seconds), max_duration))

        validated_inputs = self._validate_inputs(inputs, max_input)
        input_bytes = len(json.dumps(validated_inputs).encode("utf-8"))

        if idempotency_key:
            request_hash = hashlib.sha256(json.dumps({
                "extension_id": extension_id,
                "capability": capability,
                "permission": permission,
                "inputs": validated_inputs,
                "required_version": required_version,
            }, sort_keys=True).encode("utf-8")).hexdigest()
            status, replay = self._idempotency_reserve(
                org_id, idempotency_key, request_hash)
            if status == "replay" and replay is not None:
                return replay

        trust_state = extension.get("trust_state", "unsigned")
        from . import extension_signatures as es
        if es.require_signed() or es.is_production_mode():
            if trust_state != "signed-trusted":
                raise SignatureError(
                    "extension is not trusted for execution: " + trust_state)

        execution_id = self.new_id()
        corr = correlation_id or execution_id

        quota_acquired = False
        # Quota check + atomic cross-process lease acquisition.
        self._acquire_quota_lease(
            org_id, extension_id, execution_id, input_bytes,
            max_concurrent=max_concurrent_org,
            max_per_minute=qrow["max_per_minute"],
            max_input_bytes=max_input,
            max_duration=max_duration,
        )
        quota_acquired = True

        started = _now()
        started_ts = time.time()

        # Build request.
        request = {
            "protocol_version": PROTOCOL_VERSION,
            "execution_id": execution_id,
            "correlation_id": corr,
            "extension": {
                "id": extension["id"],
                "name": extension["name"],
                "version": extension["version"],
                "kind": extension["kind"],
                "capabilities": extension["capabilities"],
                "permissions": extension["permissions"],
                "config": extension["config"],
                "integration": extension["integration"],
                "trust_level": extension["trust_level"],
                "trust_state": trust_state,
                "manifest_digest": extension["manifest_digest"],
            },
            "capability": capability,
            "permission": permission,
            "inputs": validated_inputs,
            "limits": {
                "timeout_seconds": timeout_seconds,
                "max_output_bytes": max_output,
                "max_input_bytes": max_input,
            },
            "context": {
                "organization_id": org_id,
                "actor_id": actor_id,
                # Minimal context; no secrets, no DB handle.
            },
        }

        duration_ms = 0
        try:
            response = self.extension_supervisor.run_worker(
                request, timeout_seconds, max_output)
            duration_ms = int((time.time() - started_ts) * 1000)
        finally:
            if quota_acquired:
                self._release_quota_lease(execution_id, duration_ms)
                quota_acquired = False

        status = response.get("status", "failure")
        if status not in ("success", "failure"):
            status = "failure"
        result = response.get("result")
        error = response.get("error")
        metrics = response.get("metrics") or {}
        output_bytes = int(metrics.get("output_bytes", 0))
        if output_bytes == 0 and result is not None:
            try:
                output_bytes = len(json.dumps(result).encode("utf-8"))
            except (TypeError, ValueError):
                output_bytes = 0
        if output_bytes > max_output:
            status = "failure"
            error = {"code": "oversized_output",
                    "message": "extension output exceeded limit"}
            result = None

        # Evidence output validation.
        findings: List[Dict[str, Any]] = []
        if capability == "evidence_processor" and status == "success":
            raw_findings = (result or {}).get("findings", [])
            try:
                findings = self._validate_evidence_outputs(raw_findings)
            except ValidationError as exc:
                status = "failure"
                error = {"code": "invalid_evidence_output",
                        "message": str(exc)}
                result = None
                findings = []

        # Record execution.
        finished = _now()
        error_code = None
        error_message = None
        if error:
            error_code = error.get("code")
            error_message = error.get("message")
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO extension_executions (id, org_id, extension_id, "
                "actor_id, capability, permission, status, correlation_id, "
                "started_at, finished_at, duration_ms, input_bytes, "
                "output_bytes, worker_pid, error_code, error_message, "
                "result_json, findings_count, quota_decision) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (execution_id, org_id, extension_id, actor_id, capability,
                 permission, status, corr, started, finished, duration_ms,
                 input_bytes, output_bytes, None, error_code, error_message,
                 json.dumps(result, sort_keys=True) if result is not None else None,
                 len(findings), "allowed"),
            )
            self._activity(conn, actor_id, "extension.executed",
                           org_id=org_id, target_type="extension",
                           target_id=extension_id,
                           summary="executed %s (%s)" % (extension["name"], status),
                           metadata={"execution_id": execution_id,
                                     "capability": capability,
                                     "permission": permission,
                                     "status": status,
                                     "duration_ms": duration_ms})

        out: Dict[str, Any] = {
            "execution_id": execution_id,
            "correlation_id": corr,
            "extension_id": extension_id,
            "organization_id": org_id,
            "capability": capability,
            "permission": permission,
            "status": status,
            "duration_ms": duration_ms,
            "input_bytes": input_bytes,
            "output_bytes": output_bytes,
        }
        if status == "success":
            if capability == "evidence_processor":
                out["findings"] = findings
                out["result"] = {"findings": findings,
                                 "processed_count": (result or {}).get(
                                     "processed_count", len(findings))}
            else:
                out["result"] = result
        else:
            out["error"] = error or {"code": "execution_failed",
                                     "message": "execution failed"}
        if idempotency_key:
            self._idempotency_complete(org_id, idempotency_key, out)
        return out

    def list_extension_executions(self, actor_id: Optional[str],
                                  extension_id: str,
                                  limit: int = 50) -> Dict[str, Any]:
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            row, org = self._require_extension(conn, actor_id, extension_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM extension_executions WHERE extension_id = ? "
                "AND org_id = ? ORDER BY started_at DESC LIMIT ?",
                (extension_id, org["id"], max(1, min(limit, 200))),
            ).fetchall()
            items = []
            for r in rows:
                items.append({
                    "id": r["id"],
                    "organization_id": r["org_id"],
                    "extension_id": r["extension_id"],
                    "actor_id": r["actor_id"],
                    "capability": r["capability"],
                    "permission": r["permission"],
                    "status": r["status"],
                    "correlation_id": r["correlation_id"],
                    "started_at": r["started_at"],
                    "finished_at": r["finished_at"],
                    "duration_ms": r["duration_ms"],
                    "input_bytes": r["input_bytes"],
                    "output_bytes": r["output_bytes"],
                    "error_code": r["error_code"],
                    "error_message": r["error_message"],
                    "findings_count": r["findings_count"],
                })
            return {"executions": items, "count": len(items)}

    def get_extension_execution(self, actor_id: Optional[str],
                                execution_id: str) -> Dict[str, Any]:
        ensure_extension_schema(self.db)
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM extension_executions WHERE id = ?",
                (execution_id,)).fetchone()
            if row is None:
                raise NotFoundError("execution not found")
            # org check
            self._require_org_role(conn, row["org_id"], actor_id, "viewer")
            return {"execution": {
                "id": row["id"],
                "organization_id": row["org_id"],
                "extension_id": row["extension_id"],
                "actor_id": row["actor_id"],
                "capability": row["capability"],
                "permission": row["permission"],
                "status": row["status"],
                "correlation_id": row["correlation_id"],
                "started_at": row["started_at"],
                "finished_at": row["finished_at"],
                "duration_ms": row["duration_ms"],
                "input_bytes": row["input_bytes"],
                "output_bytes": row["output_bytes"],
                "error_code": row["error_code"],
                "error_message": row["error_message"],
                "findings_count": row["findings_count"],
            }}


