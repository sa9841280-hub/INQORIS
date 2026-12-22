"""CLI for SQLite backup and restore.

Usage:
  python scripts/backup_db.py backup --source platform.db --dest backups/platform.db.bak
  python scripts/backup_db.py restore --backup backups/platform.db.bak --target platform.db --overwrite
"""

from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from chaosmind.collab.backup import backup_sqlite, restore_sqlite, BackupError


def main():
    parser = argparse.ArgumentParser(description="INQORIS SQLite backup/restore")
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("backup")
    b.add_argument("--source", required=True)
    b.add_argument("--dest", required=True)
    b.add_argument("--overwrite", action="store_true")

    r = sub.add_parser("restore")
    r.add_argument("--backup", required=True)
    r.add_argument("--target", required=True)
    r.add_argument("--overwrite", action="store_true")

    args = parser.parse_args()
    try:
        if args.command == "backup":
            path = backup_sqlite(args.source, args.dest, overwrite=args.overwrite)
            print("backup created:", path)
        else:
            path = restore_sqlite(args.backup, args.target, overwrite=args.overwrite)
            print("restored:", path)
    except BackupError as exc:
        print("error:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYEOF