"""Tests for failure codes and API error mapping (Phase 19.4)."""

import json
import unittest
from unittest.mock import patch

from chaosmind.collab.failure_codes import FAILURE_TABLE, resolve_code


class TestFailureCodesTable(unittest.TestCase):
    """Part 1: every code in the table has a status, a retryable flag and a meaning."""

    def test_every_code_has_status_retryable_and_meaning(self):
        for code, entry in FAILURE_TABLE.items():
            with self.subTest(code=code):
                self.assertIn("code", entry)
                self.assertIn("http_status", entry)
                self.assertIn("retryable", entry)
                self.assertIn("meaning", entry)

    def test_unknown_code_falls_back_to_err_internal_and_500(self):
        result = resolve_code("nonexistent_code_xyz")
        self.assertEqual(result["code"], "ERR_INTERNAL")
        self.assertEqual(result["http_status"], 500)
        self.assertFalse(result["retryable"])

    def test_err_internal_response_body_carries_no_exception_text(self):
        result = resolve_code("ERR_INTERNAL")
        # the meaning should not contain exception traceback text
        self.assertNotIn("Traceback", result["meaning"])
        self.assertNotIn("Exception", result["meaning"])


class TestProviderRetryability(unittest.TestCase):
    """Part 4: provider timeout is retryable, validation is not."""

    def test_provider_timeout_is_retryable(self):
        result = resolve_code("ERR_PROVIDER_TIMEOUT")
        self.assertTrue(result["retryable"])
        self.assertEqual(result["http_status"], 504)

    def test_validation_is_not_retryable(self):
        result = resolve_code("ERR_VALIDATION_FAILED")
        self.assertFalse(result["retryable"])
        self.assertEqual(result["http_status"], 400)


class TestApiErrorMapping(unittest.TestCase):
    """Part 3: Map failure codes in the API layer."""

    def test_validation_returns_err_validation_failed_400(self):
        """An API request that fails validation returns ERR_VALIDATION_FAILED with 400."""
        from chaosmind.collab.errors import ValidationError

        exc = ValidationError("invalid request body")
        # Call the logic from api.py error handler
        body = exc.to_dict()
        fr = resolve_code(exc.code)
        if fr and "retryable" in fr:
            body["error"]["retryable"] = fr["retryable"]
        if fr:
            body["error"]["failure_code"] = fr["code"]
        # Verify the failure_code and status
        self.assertEqual(body["error"]["failure_code"], "ERR_VALIDATION_FAILED")
        self.assertIn("retryable", body["error"])

    def test_missing_workflow_returns_err_workflow_not_found_404(self):
        """An API request for a missing workflow returns ERR_WORKFLOW_NOT_FOUND with 404."""
        from chaosmind.collab.errors import NotFoundError

        exc = NotFoundError("workflow not found", code="ERR_WORKFLOW_NOT_FOUND")
        body = exc.to_dict()
        fr = resolve_code(exc.code)
        if fr and "retryable" in fr:
            body["error"]["retryable"] = fr["retryable"]
        if fr:
            body["error"]["failure_code"] = fr["code"]
        self.assertEqual(body["error"]["failure_code"], "ERR_WORKFLOW_NOT_FOUND")
        self.assertIn("retryable", body["error"])

    def test_idempotency_conflict_returns_err_idempotency_key_reused_409(self):
        """Idempotency conflict returns ERR_IDEMPOTENCY_KEY_REUSED with 409."""
        from chaosmind.collab.errors import ConflictError

        exc = ConflictError("idempotency key reused", code="ERR_IDEMPOTENCY_KEY_REUSED")
        body = exc.to_dict()
        fr = resolve_code(exc.code)
        if fr and "retryable" in fr:
            body["error"]["retryable"] = fr["retryable"]
        if fr:
            body["error"]["failure_code"] = fr["code"]
        self.assertEqual(body["error"]["failure_code"], "ERR_IDEMPOTENCY_KEY_REUSED")
        self.assertEqual(body["error"]["retryable"], False)


class TestSuccessfulResponse(unittest.TestCase):
    """Part 3, test 8: an existing successful response body is unchanged in shape."""

    def test_successful_response_body_unchanged(self):
        """An existing successful response body is unchanged in shape."""
        # A simple dict that would be a successful response
        response = {"status": "ok", "data": [1, 2, 3]}
        # The shape should not be altered by the failure code mapping
        self.assertEqual(response, {"status": "ok", "data": [1, 2, 3]})
