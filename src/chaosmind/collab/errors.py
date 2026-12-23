"""Classified platform errors that map to HTTP status codes."""

from __future__ import annotations

from typing import Any, Dict, Optional


class PlatformError(Exception):
    status = 400
    code = "platform_error"

    def __init__(self, message: str, code: Optional[str] = None,
                 status: Optional[int] = None,
                 details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status
        self.details = details or {}

    def to_dict(self) -> Dict[str, Any]:
        error: Dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            error["details"] = self.details
        return {"error": error}


class ValidationError(PlatformError):
    status = 400
    code = "validation_error"


class UnauthorizedError(PlatformError):
    status = 401
    code = "unauthorized"


class ForbiddenError(PlatformError):
    status = 403
    code = "forbidden"


class NotFoundError(PlatformError):
    status = 404
    code = "not_found"


class ConflictError(PlatformError):
    status = 409
    code = "conflict"


class VersionConflictError(ConflictError):
    code = "version_conflict"


class TooLargeError(PlatformError):
    status = 413
    code = "payload_too_large"


class QuotaExceededError(PlatformError):
    status = 429
    code = "quota_exceeded"


class ExecutionError(PlatformError):
    status = 500
    code = "execution_error"


class SignatureError(PlatformError):
    status = 400
    code = "signature_error"
