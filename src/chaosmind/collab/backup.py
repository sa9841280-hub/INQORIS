"""SQLite backup and restore helpers.

Uses the SQLite online backup API so the database can be backed up
consistently. Backups are never overwritten unless explicitly requested.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from typing import Optional

from .db import secure_sqlite_path


class BackupError(Exception):
    pass


def _validate_sqlite(path: str) -> None:
    try:
        conn = sqlite3.connect(path)
    except sqlite3.DatabaseError as exc:
        raise BackupError("invalid database: " + str(exc))
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.DatabaseError as exc:
        raise BackupError("invalid database: " + str(exc))
    finally:
        conn.close()
    if not row or row[0] != "ok":
        raise BackupError("backup integrity check failed: %s" % (row[0] if row else "unknown"))


def backup_sqlite(source_path: str, destination_path: str,
                  *, overwrite: bool = False) -> str:
    source_path = os.path.abspath(str(source_path))
    destination_path = os.path.abspath(str(destination_path))
    if not os.path.isfile(source_path):
        raise BackupError("source database not found: " + source_path)
    if os.path.exists(destination_path) and not overwrite:
        raise BackupError("destination already exists: " + destination_path)
    os.makedirs(os.path.dirname(destination_path) or ".", exist_ok=True)
    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=os.path.dirname(destination_path) or ".", prefix=".backup-")
    os.close(tmp_fd)
    if os.path.exists(tmp_path):
        os.unlink(tmp_path)
    try:
        src = sqlite3.connect("file:%s?mode=ro" % source_path, uri=True)
        dst = sqlite3.connect(tmp_path)
        try:
            src.backup(dst)
            dst.commit()
        finally:
            dst.close()
            src.close()
        _validate_sqlite(tmp_path)
        # preserve mode best-effort
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        if os.path.exists(destination_path):
            if not overwrite:
                raise BackupError("destination already exists: " + destination_path)
            os.unlink(destination_path)
        os.replace(tmp_path, destination_path)
        secure_sqlite_path(destination_path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return destination_path


def restore_sqlite(backup_path: str, target_path: str,
                   *, overwrite: bool = False) -> str:
    backup_path = os.path.abspath(str(backup_path))
    target_path = os.path.abspath(str(target_path))
    if not os.path.isfile(backup_path):
        raise BackupError("backup not found: " + backup_path)
    _validate_sqlite(backup_path)
    if os.path.exists(target_path) and not overwrite:
        raise BackupError("target already exists: " + target_path)
    os.makedirs(os.path.dirname(target_path) or ".", exist_ok=True)
    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=os.path.dirname(target_path) or ".", prefix=".restore-")
    os.close(tmp_fd)
    if os.path.exists(tmp_path):
        os.unlink(tmp_path)
    safety = None
    try:
        src = sqlite3.connect("file:%s?mode=ro" % backup_path, uri=True)
        dst = sqlite3.connect(tmp_path)
        try:
            src.backup(dst)
            dst.commit()
        finally:
            dst.close()
            src.close()
        _validate_sqlite(tmp_path)
        if os.path.exists(target_path):
            if not overwrite:
                raise BackupError("target already exists: " + target_path)
            # keep a safety copy
            safety = target_path + ".pre-restore"
            try:
                if os.path.exists(safety):
                    os.unlink(safety)
                os.replace(target_path, safety)
            except OSError:
                pass
        os.replace(tmp_path, target_path)
        secure_sqlite_path(target_path)
        if safety is not None and os.path.exists(safety):
            try:
                os.unlink(safety)
            except OSError:
                pass
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return target_path
