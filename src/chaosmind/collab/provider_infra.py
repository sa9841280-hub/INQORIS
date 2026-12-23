"""Durable provider infrastructure for Phase 19.2.

Persistent, provider-independent secret storage, usage/cost ledger, unknown
outcome reconciliation, request tracing, configuration versioning and tenant
quota controls. All persistence uses the shared SQLite ``Database``.
"""

from __future__ import annotations

import base64
import json
import os
import time
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .db import Database
from .errors import PlatformError

try:
    from cryptography.fernet import Fernet
except Exception:  # pragma: no cover
    Fernet = None


class ProviderInfraError(PlatformError):
    status = 500
    code = "provider_infra_error"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _uid() -> str:
    return str(uuid.uuid4())


class SecretStore(ABC):
    @abstractmethod
    def put_secret(self, tenant_id: str, provider_id: str, secret_name: str,
                   value: str, actor: Optional[str] = None) -> int:
        raise NotImplementedError

    @abstractmethod
    def get_secret(self, tenant_id: str, provider_id: str,
                   secret_name: str) -> Optional[str]:
        raise NotImplementedError

    @abstractmethod
    def revoke(self, tenant_id: str, provider_id: str, secret_name: str,
               version: Optional[int] = None, actor: Optional[str] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    def list_versions(self, tenant_id: str, provider_id: str,
                      secret_name: str) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def redact(self, text: str, tenant_id: Optional[str] = None,
               provider_id: Optional[str] = None) -> str:
        return text


class EncryptedSQLiteSecretStore(SecretStore):
    """SQLite-backed encrypted secret store (local development backend)."""

    def __init__(self, db: Database, master_key: Optional[Any] = None,
                 key_manager: Optional[Any] = None) -> None:
        self.db = db
        self._key_manager = key_manager
        if key_manager is not None:
            self._dev_key = None
            self._fernet = None
            return
        if master_key is None:
            master_key = os.environ.get("INQORIS_SECRET_MASTER_KEY")
        if master_key is None:
            raise ProviderInfraError(
                "missing secret master key; set INQORIS_SECRET_MASTER_KEY or pass key_manager")
        self._dev_key = None
        if isinstance(master_key, str):
            master_key = master_key.encode("utf-8")
        if Fernet is None:
            raise ProviderInfraError("cryptography is required for secret storage")
        try:
            self._fernet = Fernet(master_key)
        except Exception:
            digest_input = master_key
            import hashlib
            derived = base64.urlsafe_b64encode(
                hashlib.sha256(digest_input).digest())
            self._fernet = Fernet(derived)

    def _encrypt(self, value: str) -> str:
        if self._key_manager is not None:
            from .key_manager import encrypt_with_manager
            return encrypt_with_manager(self._key_manager, value)
        return self._fernet.encrypt(value.encode("utf-8")).decode("utf-8")

    def _decrypt(self, token: str) -> str:
        if self._key_manager is not None:
            from .key_manager import decrypt_with_manager
            return decrypt_with_manager(self._key_manager, token)
        return self._fernet.decrypt(token.encode("utf-8")).decode("utf-8")

    def _next_version(self, conn, tenant_id, provider_id, secret_name) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS v FROM provider_secret_versions "
            "WHERE tenant_id=? AND provider_id=? AND secret_name=?",
            (tenant_id, provider_id, secret_name),
        ).fetchone()
        return int(row["v"]) + 1 if row else 1

    def put_secret(self, tenant_id, provider_id, secret_name, value,
                   actor=None) -> int:
        if not value:
            raise ProviderInfraError("secret value must not be empty")
        with self.db.immediate_transaction() as conn:
            version = self._next_version(conn, tenant_id, provider_id, secret_name)
            # Revoke previous active versions (rotation).
            conn.execute(
                "UPDATE provider_secret_versions SET is_active=0, revoked_at=? "
                "WHERE tenant_id=? AND provider_id=? AND secret_name=? "
                "AND is_active=1",
                (_now(), tenant_id, provider_id, secret_name),
            )
            conn.execute(
                "INSERT INTO provider_secret_versions "
                "(id, tenant_id, provider_id, secret_name, version, ciphertext, "
                "created_at, created_by, is_active) VALUES (?,?,?,?,?,?,?,?,1)",
                (_uid(), tenant_id, provider_id, secret_name, version,
                 self._encrypt(value), _now(), actor),
            )
        return version

    def get_secret(self, tenant_id, provider_id, secret_name):
        with self.db._lock:
            row = self.db.conn.execute(
                "SELECT ciphertext FROM provider_secret_versions "
                "WHERE tenant_id=? AND provider_id=? AND secret_name=? "
                "AND is_active=1 AND revoked_at IS NULL "
                "ORDER BY version DESC LIMIT 1",
                (tenant_id, provider_id, secret_name),
            ).fetchone()
        if row is None:
            return None
        try:
            return self._decrypt(row["ciphertext"])
        except Exception:
            return None

    def revoke(self, tenant_id, provider_id, secret_name, version=None, actor=None):
        with self.db.immediate_transaction() as conn:
            if version is None:
                conn.execute(
                    "UPDATE provider_secret_versions SET is_active=0, revoked_at=? "
                    "WHERE tenant_id=? AND provider_id=? AND secret_name=?",
                    (_now(), tenant_id, provider_id, secret_name),
                )
            else:
                conn.execute(
                    "UPDATE provider_secret_versions SET is_active=0, revoked_at=? "
                    "WHERE tenant_id=? AND provider_id=? AND secret_name=? "
                    "AND version=?",
                    (_now(), tenant_id, provider_id, secret_name, version),
                )

    def list_versions(self, tenant_id, provider_id, secret_name):
        with self.db._lock:
            rows = self.db.conn.execute(
                "SELECT version, created_at, created_by, revoked_at, is_active "
                "FROM provider_secret_versions "
                "WHERE tenant_id=? AND provider_id=? AND secret_name=? "
                "ORDER BY version DESC",
                (tenant_id, provider_id, secret_name),
            ).fetchall()
        return [dict(r) for r in rows]

    def redact(self, text, tenant_id=None, provider_id=None):
        result = text
        if tenant_id is None or provider_id is None:
            return result
        # Redact all active secrets for the scope.
        with self.db._lock:
            rows = self.db.conn.execute(
                "SELECT ciphertext FROM provider_secret_versions "
                "WHERE tenant_id=? AND provider_id=? AND is_active=1",
                (tenant_id, provider_id),
            ).fetchall()
        for row in rows:
            try:
                value = self._decrypt(row["ciphertext"])
                if value:
                    result = result.replace(value, "[REDACTED]")
            except Exception:
                continue
        return result

    def get_all_values(self, tenant_id, provider_id):
        values = []
        with self.db._lock:
            rows = self.db.conn.execute(
                "SELECT ciphertext FROM provider_secret_versions "
                "WHERE tenant_id=? AND provider_id=? AND is_active=1",
                (tenant_id, provider_id),
            ).fetchall()
        for row in rows:
            try:
                values.append(self._decrypt(row["ciphertext"]))
            except Exception:
                continue
        return values


class UsageLedger:
    def __init__(self, db: Database) -> None:
        self.db = db

    def reserve(self, tenant_id, provider_id, model_id, request_id,
                pricing_version, est_prompt_tokens, est_completion_tokens,
                est_cost_usd, usage_known=True) -> str:
        # Idempotent: return existing id if present.
        with self.db._lock:
            row = self.db.conn.execute(
                "SELECT id FROM provider_usage_ledger "
                "WHERE tenant_id=? AND provider_id=? AND request_id=?",
                (tenant_id, provider_id, request_id),
            ).fetchone()
            if row is not None:
                return row["id"]
        ledger_id = _uid()
        with self.db.immediate_transaction() as conn:
            # Re-check inside transaction.
            row = conn.execute(
                "SELECT id FROM provider_usage_ledger "
                "WHERE tenant_id=? AND provider_id=? AND request_id=?",
                (tenant_id, provider_id, request_id),
            ).fetchone()
            if row is not None:
                return row["id"]
            conn.execute(
                "INSERT INTO provider_usage_ledger "
                "(id, tenant_id, provider_id, model_id, request_id, "
                "pricing_version, prompt_tokens, completion_tokens, "
                "estimated_cost_usd, usage_known, reservation_status, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?, ?,?)",
                (ledger_id, tenant_id, provider_id, model_id, request_id,
                 pricing_version, est_prompt_tokens, est_completion_tokens,
                 est_cost_usd, 1 if usage_known else 0, "reserved",
                 _now(), _now()),
            )
        return ledger_id

    def reconcile(self, tenant_id, provider_id, request_id,
                  actual_prompt_tokens, actual_completion_tokens,
                  actual_cost_usd, usage_known=True):
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE provider_usage_ledger SET prompt_tokens=?, "
                "completion_tokens=?, actual_cost_usd=?, usage_known=?, "
                "reservation_status='reconciled', updated_at=? "
                "WHERE tenant_id=? AND provider_id=? AND request_id=?",
                (actual_prompt_tokens, actual_completion_tokens,
                 actual_cost_usd, 1 if usage_known else 0, _now(),
                 tenant_id, provider_id, request_id),
            )

    def release(self, tenant_id, provider_id, request_id):
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE provider_usage_ledger SET reservation_status='released', "
                "updated_at=? WHERE tenant_id=? AND provider_id=? "
                "AND request_id=?",
                (_now(), tenant_id, provider_id, request_id),
            )

    def record_unknown(self, tenant_id, provider_id, request_id,
                       estimated_exposure_usd, estimated_tokens):
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE provider_usage_ledger SET reservation_status='unknown', "
                "updated_at=? WHERE tenant_id=? AND provider_id=? "
                "AND request_id=?",
                (_now(), tenant_id, provider_id, request_id),
            )

    def get(self, tenant_id, provider_id, request_id):
        with self.db._lock:
            row = self.db.conn.execute(
                "SELECT * FROM provider_usage_ledger "
                "WHERE tenant_id=? AND provider_id=? AND request_id=?",
                (tenant_id, provider_id, request_id),
            ).fetchone()
        return dict(row) if row else None

    def list_by_tenant(self, tenant_id):
        with self.db._lock:
            rows = self.db.conn.execute(
                "SELECT * FROM provider_usage_ledger WHERE tenant_id=? "
                "ORDER BY created_at DESC", (tenant_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def sum_tokens(self, tenant_id, provider_id=None):
        sql = "SELECT COALESCE(SUM(prompt_tokens+completion_tokens),0) AS t " \
              "FROM provider_usage_ledger WHERE tenant_id=? " \
              "AND reservation_status IN ('reserved','reconciled','unknown')"
        params = [tenant_id]
        if provider_id is not None:
            sql += " AND provider_id=?"
            params.append(provider_id)
        with self.db._lock:
            row = self.db.conn.execute(sql, params).fetchone()
        return int(row["t"]) if row else 0

    def sum_cost(self, tenant_id, provider_id=None):
        sql = (
            "SELECT COALESCE(SUM(COALESCE(actual_cost_usd, "
            "estimated_cost_usd)),0) AS c "
            "FROM provider_usage_ledger WHERE tenant_id=? "
            "AND reservation_status IN ('reserved','reconciled','unknown')"
        )
        params = [tenant_id]
        if provider_id is not None:
            sql += " AND provider_id=?"
            params.append(provider_id)
        with self.db._lock:
            row = self.db.conn.execute(sql, params).fetchone()
        return float(row["c"]) if row else 0.0


class UnknownOutcomeStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    def persist(self, request_id, tenant_id, provider_id, model_id,
                attempt=1, last_state="unknown",
                estimated_exposure_usd=0.0, estimated_tokens=0,
                evidence=None):
        eid = _uid()
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO provider_unknown_outcomes "
                "(id, request_id, tenant_id, provider_id, model_id, attempt, "
                "last_state, estimated_exposure_usd, estimated_tokens, "
                "reconciliation_state, evidence_json, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?, ?,?)",
                (eid, request_id, tenant_id, provider_id, model_id, attempt,
                 last_state, estimated_exposure_usd, estimated_tokens,
                 "unresolved", json.dumps(evidence or {}), _now(), _now()),
            )
        return eid

    def list_unresolved(self, tenant_id=None):
        sql = ("SELECT * FROM provider_unknown_outcomes "
               "WHERE reconciliation_state='unresolved'")
        params = []
        if tenant_id is not None:
            sql += " AND tenant_id=?"
            params.append(tenant_id)
        sql += " ORDER BY created_at DESC"
        with self.db._lock:
            rows = self.db.conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def reconcile(self, request_id, attempt=1, reconciliation_state="reconciled",
                  evidence=None):
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE provider_unknown_outcomes SET reconciliation_state=?, "
                "evidence_json=?, updated_at=? WHERE request_id=? AND attempt=?",
                (reconciliation_state, json.dumps(evidence or {}), _now(),
                 request_id, attempt),
            )

    def get(self, request_id, attempt=1):
        with self.db._lock:
            row = self.db.conn.execute(
                "SELECT * FROM provider_unknown_outcomes "
                "WHERE request_id=? AND attempt=?", (request_id, attempt),
            ).fetchone()
        return dict(row) if row else None


class RequestTracer:
    def __init__(self, db: Database) -> None:
        self.db = db

    def trace(self, request_id, event, correlation_id=None, tenant_id=None,
              provider_id=None, model_id=None, outcome=None, details=None):
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "INSERT INTO provider_request_traces "
                "(id, request_id, correlation_id, tenant_id, provider_id, "
                "model_id, event, outcome, details_json, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (_uid(), request_id, correlation_id, tenant_id, provider_id,
                 model_id, event, outcome, json.dumps(details or {}), _now()),
            )

    def list(self, request_id):
        with self.db._lock:
            rows = self.db.conn.execute(
                "SELECT * FROM provider_request_traces WHERE request_id=? "
                "ORDER BY created_at ASC", (request_id,),
            ).fetchall()
        return [dict(r) for r in rows]


class ConfigVersionStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    def save_config(self, scope, payload):
        with self.db._lock:
            row = self.db.conn.execute(
                "SELECT COALESCE(MAX(version),0) AS v FROM provider_config_versions "
                "WHERE scope=?", (scope,),
            ).fetchone()
            version = int(row["v"]) + 1 if row else 1
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "INSERT INTO provider_config_versions "
                "(id, scope, version, payload_json, created_at) VALUES (?,?,?,?,?)",
                (_uid(), scope, version, json.dumps(payload), _now()),
            )
        return version

    def get_latest_config(self, scope):
        with self.db._lock:
            row = self.db.conn.execute(
                "SELECT * FROM provider_config_versions WHERE scope=? "
                "ORDER BY version DESC LIMIT 1", (scope,),
            ).fetchone()
        if row is None:
            return None
        return {"version": row["version"],
                "payload": json.loads(row["payload_json"]),
                "created_at": row["created_at"]}

    def save_pricing(self, model_id, input_usd_per_1m, output_usd_per_1m):
        with self.db._lock:
            row = self.db.conn.execute(
                "SELECT COALESCE(MAX(version),0) AS v FROM provider_pricing_versions "
                "WHERE model_id=?", (model_id,),
            ).fetchone()
            version = int(row["v"]) + 1 if row else 1
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "INSERT INTO provider_pricing_versions "
                "(id, model_id, version, input_usd_per_1m, output_usd_per_1m, "
                "created_at) VALUES (?,?,?,?,?,?)",
                (_uid(), model_id, version, input_usd_per_1m,
                 output_usd_per_1m, _now()),
            )
        return version

    def get_pricing(self, model_id, version=None):
        with self.db._lock:
            if version is None:
                row = self.db.conn.execute(
                    "SELECT * FROM provider_pricing_versions WHERE model_id=? "
                    "ORDER BY version DESC LIMIT 1", (model_id,),
                ).fetchone()
            else:
                row = self.db.conn.execute(
                    "SELECT * FROM provider_pricing_versions "
                    "WHERE model_id=? AND version=?", (model_id, version),
                ).fetchone()
        if row is None:
            return None
        return {"version": row["version"],
                "input_usd_per_1m": row["input_usd_per_1m"],
                "output_usd_per_1m": row["output_usd_per_1m"]}

    def save_budget_policy(self, tenant_id, provider_id, max_cost_usd,
                           max_tokens):
        with self.db._lock:
            row = self.db.conn.execute(
                "SELECT COALESCE(MAX(version),0) AS v FROM provider_budget_policies "
                "WHERE tenant_id=? AND provider_id=?",
                (tenant_id, provider_id),
            ).fetchone()
            version = int(row["v"]) + 1 if row else 1
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "INSERT INTO provider_budget_policies "
                "(id, tenant_id, provider_id, max_cost_usd, max_tokens, version, "
                "created_at) VALUES (?,?,?,?,?,?,?)",
                (_uid(), tenant_id, provider_id, max_cost_usd, max_tokens,
                 version, _now()),
            )
        return version

    def get_budget_policy(self, tenant_id, provider_id, version=None):
        with self.db._lock:
            if version is None:
                row = self.db.conn.execute(
                    "SELECT * FROM provider_budget_policies "
                    "WHERE tenant_id=? AND provider_id=? ORDER BY version DESC "
                    "LIMIT 1", (tenant_id, provider_id),
                ).fetchone()
            else:
                row = self.db.conn.execute(
                    "SELECT * FROM provider_budget_policies "
                    "WHERE tenant_id=? AND provider_id=? AND version=?",
                    (tenant_id, provider_id, version),
                ).fetchone()
        return dict(row) if row else None


class TenantQuotaManager:
    def __init__(self, db: Database) -> None:
        self.db = db

    def acquire_rate_limit(self, tenant_id, provider_id, limit_per_minute):
        # Returns True if allowed, False if exceeded.
        window = time.strftime("%Y-%m-%dT%H:%M", time.gmtime())
        with self.db.immediate_transaction() as conn:
            row = conn.execute(
                "SELECT request_count FROM provider_rate_windows "
                "WHERE tenant_id=? AND provider_id=? AND window_start=?",
                (tenant_id, provider_id, window),
            ).fetchone()
            count = int(row["request_count"]) if row else 0
            if count >= limit_per_minute:
                return False
            if row is None:
                conn.execute(
                    "INSERT INTO provider_rate_windows "
                    "(tenant_id, provider_id, window_start, request_count) "
                    "VALUES (?,?,?,1)",
                    (tenant_id, provider_id, window),
                )
            else:
                conn.execute(
                    "UPDATE provider_rate_windows SET request_count=request_count+1 "
                    "WHERE tenant_id=? AND provider_id=? AND window_start=?",
                    (tenant_id, provider_id, window),
                )
        return True

    def acquire_concurrency(self, tenant_id, provider_id, lease_key,
                            max_concurrent, ttl_seconds=60):
        # Returns lease_id if acquired else None.
        now = time.time()
        expires = datetime.fromtimestamp(now + ttl_seconds, tz=timezone.utc).isoformat()
        with self.db.immediate_transaction() as conn:
            # Clean expired.
            conn.execute(
                "DELETE FROM tenant_quota_leases WHERE tenant_id=? "
                "AND provider_id=? AND lease_type='concurrency' "
                "AND expires_at <= ?", (tenant_id, provider_id, _now()),
            )
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM tenant_quota_leases "
                "WHERE tenant_id=? AND provider_id=? AND lease_type='concurrency'",
                (tenant_id, provider_id),
            ).fetchone()
            current = int(row["c"]) if row else 0
            if current >= max_concurrent:
                return None
            lease_id = _uid()
            conn.execute(
                "INSERT INTO tenant_quota_leases "
                "(id, tenant_id, provider_id, lease_type, lease_key, "
                "acquired_at, expires_at) VALUES (?,?,?,?,?,?,?)",
                (lease_id, tenant_id, provider_id, "concurrency", lease_key,
                 _now(), expires),
            )
        return lease_id

    def release_concurrency(self, lease_id):
        with self.db.immediate_transaction() as conn:
            conn.execute(
                "DELETE FROM tenant_quota_leases WHERE id=?", (lease_id,),
            )

    def check_token_budget(self, tenant_id, provider_id, additional_tokens,
                           max_tokens):
        ledger = UsageLedger(self.db)
        used = ledger.sum_tokens(tenant_id, provider_id)
        return (used + additional_tokens) <= max_tokens


# Convenience re-exports.
__all__ = [
    "SecretStore", "EncryptedSQLiteSecretStore",
    "UsageLedger", "UnknownOutcomeStore", "RequestTracer",
    "ConfigVersionStore", "TenantQuotaManager",
    "ProviderInfraError",
]
