"""INQORIS collaborative platform.

The collaborative layer adds accounts, organizations, teams, project
workspaces, artifacts, discussions, tasks, reviews, version history,
notifications, public discovery and project-linked INQORIS investigations.
All state is stored in SQLite and uploaded files use a replaceable storage
abstraction (local filesystem by default).
"""

from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PlatformError,
    TooLargeError,
    UnauthorizedError,
    ValidationError,
)
from .service import PlatformService

__all__ = [
    "PlatformService",
    "PlatformError",
    "ValidationError",
    "UnauthorizedError",
    "ForbiddenError",
    "NotFoundError",
    "ConflictError",
    "TooLargeError",
]
