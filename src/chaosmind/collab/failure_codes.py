"""Failure codes mapped to HTTP status and retryability.

Rules:
- Provider codes are retryable.
- Validation and state codes are NOT retryable.
- Unknown code maps to ERR_INTERNAL with status 500.
- No exception text in API body for ERR_INTERNAL.
"""
from __future__ import annotations

from typing import TypedDict


class FailureCode(TypedDict):
    code: str
    http_status: int
    retryable: bool
    meaning: str


FAILURE_TABLE: dict[str, FailureCode] = {
    "ERR_IDEMPOTENCY_KEY_REUSED": {
        "code": "ERR_IDEMPOTENCY_KEY_REUSED",
        "http_status": 409,
        "retryable": False,
        "meaning": "idempotency key reused with a different request",
    },
    "ERR_EXECUTION_NOT_FOUND": {
        "code": "ERR_EXECUTION_NOT_FOUND",
        "http_status": 404,
        "retryable": False,
        "meaning": "execution record not found",
    },
    "ERR_EXECUTION_STATE_INVALID": {
        "code": "ERR_EXECUTION_STATE_INVALID",
        "http_status": 400,
        "retryable": False,
        "meaning": "execution in a state that cannot proceed",
    },
    "ERR_WORKFLOW_NOT_FOUND": {
        "code": "ERR_WORKFLOW_NOT_FOUND",
        "http_status": 404,
        "retryable": False,
        "meaning": "workflow record not found",
    },
    "ERR_VALIDATION_FAILED": {
        "code": "ERR_VALIDATION_FAILED",
        "http_status": 400,
        "retryable": False,
        "meaning": "request validation failed",
    },
    "ERR_PROVIDER_UNAVAILABLE": {
        "code": "ERR_PROVIDER_UNAVAILABLE",
        "http_status": 503,
        "retryable": True,
        "meaning": "provider service currently unavailable",
    },
    "ERR_PROVIDER_RATE_LIMITED": {
        "code": "ERR_PROVIDER_RATE_LIMITED",
        "http_status": 429,
        "retryable": True,
        "meaning": "provider rate limit exceeded",
    },
    "ERR_PROVIDER_TIMEOUT": {
        "code": "ERR_PROVIDER_TIMEOUT",
        "http_status": 504,
        "retryable": True,
        "meaning": "provider request timed out",
    },
    "ERR_BUDGET_EXCEEDED": {
        "code": "ERR_BUDGET_EXCEEDED",
        "http_status": 402,
        "retryable": False,
        "meaning": "budget or quota exceeded",
    },
    "ERR_UNKNOWN_OUTCOME": {
        "code": "ERR_UNKNOWN_OUTCOME",
        "http_status": 500,
        "retryable": False,
        "meaning": "outcome of execution is unknown",
    },
    "ERR_CANCELLED": {
        "code": "ERR_CANCELLED",
        "http_status": 499,
        "retryable": False,
        "meaning": "execution was cancelled",
    },
    "ERR_INTERNAL": {
        "code": "ERR_INTERNAL",
        "http_status": 500,
        "retryable": False,
        "meaning": "internal error",
    },
}

# Ensure no duplicate codes
assert len(FAILURE_TABLE) == len(set(code for code in FAILURE_TABLE)), "duplicate codes"



# Mapping from PlatformError codes to failure codes
PLATFORM_TO_FAILURE = {
    "validation_error": "ERR_VALIDATION_FAILED",
    "not_found": "ERR_EXECUTION_NOT_FOUND",
    "conflict": "ERR_IDEMPOTENCY_KEY_REUSED",
    "execution_error": "ERR_UNKNOWN_OUTCOME",
    "platform_error": "ERR_INTERNAL",
    "unauthorized": "ERR_INTERNAL",
    "forbidden": "ERR_INTERNAL",
    "version_conflict": "ERR_EXECUTION_STATE_INVALID",
    "payload_too_large": "ERR_VALIDATION_FAILED",
    "quota_exceeded": "ERR_BUDGET_EXCEEDED",
    "execution_error": "ERR_UNKNOWN_OUTCOME",
    "signature_error": "ERR_VALIDATION_FAILED",
}


def resolve_code(code: str) -> FailureCode:
    """Return the FailureCode for *code*, defaulting to ERR_INTERNAL."""
    # Try direct lookup first
    if code in FAILURE_TABLE:
        return FAILURE_TABLE[code]
    # Try mapping from PlatformError codes
    mapped = PLATFORM_TO_FAILURE.get(code)
    if mapped and mapped in FAILURE_TABLE:
        return FAILURE_TABLE[mapped]
    # Default to ERR_INTERNAL
    return FAILURE_TABLE["ERR_INTERNAL"]

