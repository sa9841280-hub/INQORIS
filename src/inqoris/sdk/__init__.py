"""Public Python SDK for INQORIS.

The SDK is a thin, typed client over the versioned public HTTP API. It has no
third-party dependency, no database access and no privileged operation.
"""

from .client import InqorisClient
from .errors import (
    APIError,
    AuthenticationError,
    ConflictError,
    ForbiddenError,
    InqorisError,
    InqorisTimeout,
    NotFoundError,
    RateLimitError,
    ServerError,
    TransportError,
    ValidationError,
)
from .models import (
    Agent,
    EvidenceBundle,
    Extension,
    Investigation,
    Orchestration,
    Page,
    Project,
)
from .transport import HTTPTransport, Response

__version__ = "0.1.0rc2"

__all__ = [
    "InqorisClient",
    "HTTPTransport",
    "Response",
    "APIError",
    "AuthenticationError",
    "ConflictError",
    "ForbiddenError",
    "InqorisError",
    "InqorisTimeout",
    "NotFoundError",
    "RateLimitError",
    "ServerError",
    "TransportError",
    "ValidationError",
    "Agent",
    "EvidenceBundle",
    "Extension",
    "Investigation",
    "Orchestration",
    "Page",
    "Project",
    "__version__",
]
