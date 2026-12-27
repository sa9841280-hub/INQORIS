"""Shared housekeeping logic for expired data."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone


def _table_exists(conn, name):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def _is_numeric_timestamp(conn, table, column):
    if not _table_exists(conn, table):
        return True
    try:
        row = conn.execute("SELECT %s FROM %s LIMIT 1" % (column, table)).fetchone()
    except sqlite3.Error:
        return True
    if row is None or row[0] is None:
        return True
    try:
        float(row[0])
        return True
    except (TypeError, ValueError):
        return False


def run_housekeeping(db_path, *, dry_run=False, keep_audit_days=None):
    if not os.path.exists(db_path):
        raise FileNotFoundError("database not found: %s" % db_path)

    conn = sqlite3.connect(db_path)
    try:
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
            schema_version = int(row[0]) if row else 0
        except sqlite3.Error:
            schema_version = 0
        if schema_version == 0:
            raise ValueError("database not initialised: %s" % db_path)

        now = datetime.now(timezone.utc).timestamp()
        now_iso = datetime.now(timezone.utc).isoformat()

        rules = []

        def add(table, condition, params):
            rules.append((table, condition, params))

        # tokens
        for tbl in ("email_verification_tokens", "password_reset_tokens",
                    "mfa_challenges"):
            if _table_exists(conn, tbl):
                numeric = _is_numeric_timestamp(conn, tbl, "expires_at")
                param = now if numeric else now_iso
                add(tbl, "expires_at <= ? OR used_at IS NOT NULL", (param,))

        # sessions
        if _table_exists(conn, "sessions"):
            numeric = _is_numeric_timestamp(conn, "sessions", "expires_at")
            param = now if numeric else now_iso
            add("sessions", "expires_at <= ? OR revoked_at IS NOT NULL", (param,))

        # login attempts (real expiry rule from auth._prune_login_attempts)
        if _table_exists(conn, "login_attempts"):
            try:
                idle = int(os.environ.get("CHAOSMIND_LOGIN_LOCKOUT_SECONDS", "300"))
            except (TypeError, ValueError):
                idle = 300
            if idle < 60:
                idle = 60
            cutoff = now - float(idle)
            add("login_attempts",
                "(locked_until IS NULL OR locked_until <= ?) AND updated_at <= ?",
                (now, cutoff))

        # rate limit buckets
        if _table_exists(conn, "http_rate_limit_buckets"):
            add("http_rate_limit_buckets", "expires_at <= ?", (now,))

        # idempotency keys
        for tbl in ("idempotency_keys", "workflow_execution_keys",
                    "agent_idempotency_keys"):
            if _table_exists(conn, tbl):
                numeric = _is_numeric_timestamp(conn, tbl, "expires_at")
                param = now if numeric else now_iso
                add(tbl, "expires_at <= ?", (param,))

        # audit / activity history only when requested
        if keep_audit_days is not None:
            try:
                days = int(keep_audit_days)
            except (TypeError, ValueError):
                days = 0
            if days < 0:
                days = 0
            cutoff_dt = datetime.now(timezone.utc) - timedelta(days=days)
            cutoff_iso = cutoff_dt.isoformat()
            cutoff_ts = cutoff_dt.timestamp()
            for tbl in ("audit_log", "activity_events"):
                if _table_exists(conn, tbl):
                    numeric = _is_numeric_timestamp(conn, tbl, "created_at")
                    param = cutoff_ts if numeric else cutoff_iso
                    add(tbl, "created_at <= ?", (param,))

        # count
        counts = {}
        total = 0
        for table, cond, params in rules:
            if not _table_exists(conn, table):
                counts[table] = 0
                continue
            row = conn.execute(
                "SELECT COUNT(*) FROM %s WHERE %s" % (table, cond), params).fetchone()
            c = int(row[0]) if row else 0
            counts[table] = c
            total += c

        if dry_run:
            return {"counts": counts, "total": total, "dry_run": True}

        try:
            conn.execute("BEGIN")
            for table, cond, params in rules:
                if counts.get(table, 0) == 0:
                    continue
                if not _table_exists(conn, table):
                    continue
                conn.execute("DELETE FROM %s WHERE %s" % (table, cond), params)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        return {"counts": counts, "total": total, "dry_run": False}
    finally:
        conn.close()
