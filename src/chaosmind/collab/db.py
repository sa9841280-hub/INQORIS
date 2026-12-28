"""SQLite database wrapper and migration runner."""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterator

from .errors import PlatformError
from .migrations import MIGRATIONS, PYTHON_MIGRATIONS


def secure_sqlite_path(path: str, runner: Any = None) -> list:
    """Best-effort owner-only permissions for a local SQLite file and its folder.

    On Windows this uses icacls through restrict_to_current_user. Permission
    failures are returned as strings instead of raising, so callers can report
    them and keep working.
    """
    failures = []
    if not path or str(path) == ":memory:":
        return failures
    try:
        from .security import restrict_to_current_user
    except Exception:
        restrict_to_current_user = None
    db_file = os.path.abspath(str(path))
    parent = os.path.dirname(db_file) or "."
    candidates = [db_file, db_file + "-wal", db_file + "-shm"]
    for candidate in candidates:
        if not os.path.exists(candidate):
            continue
        try:
            if os.name == "nt" and restrict_to_current_user is not None:
                restrict_to_current_user(candidate, is_dir=False, runner=runner)
            else:
                os.chmod(candidate, 0o600)
        except Exception as exc:
            failures.append("%s: %s" % (candidate, exc))
    try:
        if os.path.exists(parent):
            if os.name == "nt" and restrict_to_current_user is not None:
                restrict_to_current_user(parent, is_dir=True, runner=runner)
            else:
                os.chmod(parent, 0o700)
    except Exception as exc:
        failures.append("%s: %s" % (parent, exc))
    return failures


class Database:
    """One SQLite connection guarded by an RLock.

    A single guarded connection keeps transactions simple and safe for the
    threaded HTTP server. Foreign keys are enforced on every connection.
    """

    def __init__(self, path: str):
        self.path = str(path)
        if self.path != ":memory:":
            parent = os.path.dirname(os.path.abspath(self.path))
            if parent:
                os.makedirs(parent, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            try:
                self.conn.execute("PRAGMA journal_mode = WAL")
            except sqlite3.DatabaseError:
                pass
        self.migrate()
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO users (id, username, email, display_name, "
                "bio, password_hash, password_salt, password_iterations, "
                "is_active, created_at, updated_at) VALUES "
                "('system:federation-transport', 'federation-transport', "
                "'system@federation-transport.invalid', 'Federation transport (system)', "
                "'', '', '', 0, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
            )
            self.conn.commit()
        secure_sqlite_path(self.path)

    def migrate(self) -> list[int]:
        applied: list[int] = []
        with self._lock:
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
            )
            self.conn.commit()
            existing = {
                row["version"] for row in
                self.conn.execute("SELECT version FROM schema_migrations").fetchall()
            }
            for version, name, sql in MIGRATIONS:
                if version in existing:
                    continue
                try:
                    step = PYTHON_MIGRATIONS.get(version)
                    if step is not None:
                        self.conn.execute("BEGIN IMMEDIATE")
                        step(self.conn)
                    else:
                        self.conn.executescript(sql)
                    self.conn.execute(
                        "INSERT INTO schema_migrations(version, name, applied_at) "
                        "VALUES (?, ?, datetime('now'))",
                        (version, name),
                    )
                    self.conn.commit()
                    applied.append(version)
                except BaseException as exc:
                    if self.conn.in_transaction:
                        self.conn.rollback()
                    if isinstance(exc, sqlite3.DatabaseError):
                        raise PlatformError("migration %d failed: %s" % (version, exc),
                                            code="migration_error", status=500) from exc
                    raise
        from .security import seal_existing_plaintext_secrets
        seal_existing_plaintext_secrets(self)
        secure_sqlite_path(getattr(self, "path", ""))
        return applied

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    @contextmanager
    def immediate_transaction(self) -> Iterator[sqlite3.Connection]:
        """Transaction that acquires the SQLite write lock up front.

        Use this for read-modify-write sequences that must be atomic across
        processes (for example quota lease acquisition).
        """
        with self._lock:
            try:
                self.conn.execute("BEGIN IMMEDIATE")
                yield self.conn
                self.conn.commit()
            except Exception:
                try:
                    self.conn.rollback()
                except sqlite3.Error:
                    pass
                raise

    def schema_version(self) -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations"
            ).fetchone()
            return int(row["v"]) if row else 0

    def connect(self):
        return self.conn

    def close(self) -> None:
        with self._lock:
            try:
                self.conn.close()
            except sqlite3.Error:
                pass
