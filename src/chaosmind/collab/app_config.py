"""Application configuration and validation for INQORIS.

Centralizes development/production profiles, environment-based settings,
secret handling and safe diagnostics.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, List


class ConfigurationError(Exception):
    """Raised when configuration is invalid or insecure."""


@dataclass
class AppConfig:
    profile: str = "development"
    secret_key: str = ""
    db_backend: str = "sqlite"
    db_path: str = "chaosmind_platform.db"
    database_url: str = ""
    storage_dir: str = "uploads"
    log_level: str = "INFO"
    max_request_bytes: int = 12_000_000
    rate_limit_per_minute: int = 120
    rate_limit_burst: int = 30
    extension_worker_memory_mb: int = 256
    insecure_dev_mode: bool = False
    settings: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "AppConfig":
        profile = os.environ.get("INQORIS_ENV", os.environ.get(
            "CHAOSMIND_ENV", "development")).strip().lower()
        if profile not in ("development", "production", "test"):
            profile = "development"
        secret_key = os.environ.get("INQORIS_SECRET_KEY", "")
        secret_file = os.environ.get("INQORIS_SECRET_FILE", "")
        if secret_file and os.path.isfile(secret_file):
            try:
                with open(secret_file, "r", encoding="utf-8") as fh:
                    secret_key = fh.read().strip()
            except OSError:
                pass
        return cls(
            profile=profile,
            secret_key=secret_key,
            db_backend=os.environ.get("CHAOSMIND_DB_BACKEND", "sqlite").strip().lower(),
            db_path=os.environ.get("CHAOSMIND_DB_PATH", "chaosmind_platform.db"),
            database_url=os.environ.get(
                "CHAOSMIND_DATABASE_URL", os.environ.get("DATABASE_URL", "")),
            storage_dir=os.environ.get("CHAOSMIND_STORAGE_DIR", "uploads"),
            log_level=os.environ.get("INQORIS_LOG_LEVEL", "INFO").strip().upper(),
            max_request_bytes=int(os.environ.get(
                "INQORIS_MAX_REQUEST_BYTES", "12000000")),
            rate_limit_per_minute=int(os.environ.get(
                "INQORIS_RATE_LIMIT_PER_MINUTE", "120")),
            rate_limit_burst=int(os.environ.get(
                "INQORIS_RATE_LIMIT_BURST", "30")),
            extension_worker_memory_mb=int(os.environ.get(
                "INQORIS_EXT_WORKER_MEMORY_LIMIT_MB", "256")),
            insecure_dev_mode=os.environ.get(
                "INQORIS_INSECURE_DEV_MODE", "").strip().lower() in (
                "1", "true", "yes", "on"),
        )

    def validate(self) -> List[str]:
        warnings: List[str] = []
        if self.profile == "production":
            if not self.secret_key:
                raise ConfigurationError(
                    "INQORIS_SECRET_KEY is required in production")
            if len(self.secret_key) < 32:
                raise ConfigurationError(
                    "INQORIS_SECRET_KEY must be at least 32 characters")
            if self.db_backend not in ("sqlite",):
                # PostgreSQL is staged; only SQLite is implemented.
                raise ConfigurationError(
                    "production database backend %s is not implemented"
                    % self.db_backend)
            if self.insecure_dev_mode:
                raise ConfigurationError(
                    "insecure dev mode cannot be enabled in production")
        else:
            if not self.secret_key:
                warnings.append(
                    "INQORIS_SECRET_KEY is not set; using insecure "
                    "development defaults")
            if self.insecure_dev_mode:
                warnings.append(
                    "insecure development mode is enabled")
        if self.max_request_bytes < 1024:
            raise ConfigurationError("max_request_bytes too small")
        if self.rate_limit_per_minute < 1:
            raise ConfigurationError("rate_limit_per_minute must be positive")
        return warnings

    def safe_diagnostics(self) -> Dict[str, Any]:
        return {
            "profile": self.profile,
            "db_backend": self.db_backend,
            "db_path": self.db_path,
            "storage_dir": self.storage_dir,
            "log_level": self.log_level,
            "max_request_bytes": self.max_request_bytes,
            "rate_limit_per_minute": self.rate_limit_per_minute,
            "rate_limit_burst": self.rate_limit_burst,
            "extension_worker_memory_mb": self.extension_worker_memory_mb,
            "secret_configured": bool(self.secret_key),
            "insecure_dev_mode": self.insecure_dev_mode,
        }
