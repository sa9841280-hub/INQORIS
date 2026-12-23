"""SDK error types. One class per documented API error shape."""

from __future__ import annotations

from typing import Any, Dict, Optional


class InqorisError(Exception):
    """Base class for every SDK error."""


class TransportError(InqorisError):
    """The request did not reach the server or the reply was unreadable."""


class InqorisTimeout(TransportError):
    """The request exceeded its deadline."""


class APIError(InqorisError):
    """The server answered with an error envelope."""

    status = 0
    code = "api_error"

    def __init__(self, message: str, *, status: int = 0, code: str = "api_error",
                 details: Optional[Dict[str, Any]] = None,
                 api_version: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.details = details or {}
        self.api_version = api_version

    def __str__(self) -> str:
        return "%s (%s %s)" % (self.message, self.status, self.code)


class ValidationError(APIError):
    status = 400
    code = "validation_error"


class AuthenticationError(APIError):
    status = 401
    code = "unauthorized"


class ForbiddenError(APIError):
    status = 403
    code = "forbidden"


class NotFoundError(APIError):
    status = 404
    code = "not_found"


class ConflictError(APIError):
    status = 409
    code = "conflict"


class RateLimitError(APIError):
    status = 429
    code = "rate_limited"


class ServerError(APIError):
    status = 500
    code = "internal_error"


_STATUS_CLASSES = {
    400: ValidationError,
    401: AuthenticationError,
    403: ForbiddenError,
    404: NotFoundError,
    409: ConflictError,
    413: ValidationError,
    422: ValidationError,
    429: RateLimitError,
}


def error_for_response(status: int, payload: Any,
                       api_version: Optional[str] = None) -> APIError:
    """Build the most specific error class for a status and error envelope."""
    error = {}
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        error = payload["error"]
    message = error.get("message") or ("server returned HTTP %d" % status)
    code = error.get("code") or "http_%d" % status
    details = error.get("details") or {}
    cls = _STATUS_CLASSES.get(status)
    if cls is None:
        cls = ServerError if status >= 500 else APIError
    return cls(message, status=status, code=code, details=details,
               api_version=api_version)
