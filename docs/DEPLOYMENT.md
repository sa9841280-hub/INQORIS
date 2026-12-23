# INQORIS deployment (single machine)

## Development

    INQORIS_ENV=development
    PYTHONPATH=src python -m chaosmind.cli serve --host 127.0.0.1 --port 8000

## Production (SQLite)

    export INQORIS_ENV=production
    export INQORIS_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
    export CHAOSMIND_DB_PATH=/var/lib/inqoris/inqoris.db
    export CHAOSMIND_STORAGE_DIR=/var/lib/inqoris/uploads
    PYTHONPATH=src python -m chaosmind.cli serve --host 0.0.0.0 --port 8000

Secrets must be provided through environment or INQORIS_SECRET_FILE. Never
commit secrets.

## Backup

    PYTHONPATH=src python -c "from chaosmind.collab.backup import backup_sqlite; backup_sqlite('inqoris.db','inqoris.db.bak')"

## Restore (verify integrity before use)

    PYTHONPATH=src python -c "from chaosmind.collab.backup import restore_sqlite; restore_sqlite('inqoris.db.bak','inqoris.db', overwrite=True)"

## Health

    GET /api/health
    GET /api/ready

## Limitations

- PostgreSQL is staged but not implemented.
- Windows/Linux service managers are not included.
- Docker is optional and not required.