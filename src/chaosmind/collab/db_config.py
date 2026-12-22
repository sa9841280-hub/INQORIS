"""Database configuration for local development and production deployment.

SQLite remains the default for local development and tests. PostgreSQL is the
target production backend. Direct PostgreSQL execution is intentionally staged:
the schema and queries are SQLite-oriented, so production PostgreSQL support is
provided through a documented migration path and a configuration surface rather
than a partially compatible adapter.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlparse


@dataclass
class DatabaseConfig:
    backend: str = "sqlite"
    sqlite_path: str = "chaosmind_platform.db"
    database_url: Optional[str] = None

    @classmethod
    def from_env(cls) -> "DatabaseConfig":
        backend = os.environ.get("CHAOSMIND_DB_BACKEND", "sqlite").strip().lower()
        url = os.environ.get("CHAOSMIND_DATABASE_URL") or os.environ.get("DATABASE_URL")
        sqlite_path = os.environ.get("CHAOSMIND_DB_PATH", "chaosmind_platform.db")
        return cls(backend=backend, sqlite_path=sqlite_path, database_url=url)

    def validate(self) -> None:
        if self.backend not in ("sqlite", "postgres", "postgresql"):
            raise ValueError("unsupported database backend: " + self.backend)
        if self.backend in ("postgres", "postgresql") and not self.database_url:
            raise ValueError("CHAOSMIND_DATABASE_URL is required for PostgreSQL")


def create_database(config: DatabaseConfig, **kwargs: Any):
    """Create a database instance for the configured backend.

    SQLite is fully supported. PostgreSQL raises a clear NotImplementedError
    until the staged migration is complete; see docs/DATABASE_PRODUCTION.md.
    """
    from .db import Database

    config.validate()
    if config.backend == "sqlite":
        path = config.sqlite_path
        if config.database_url:
            parsed = urlparse(config.database_url)
            if parsed.scheme.startswith("sqlite"):
                path = parsed.path or config.sqlite_path
        return Database(path, **kwargs)
    raise NotImplementedError(
        "PostgreSQL backend is staged but not yet implemented. "
        "See docs/DATABASE_PRODUCTION.md for the migration plan."
    )
