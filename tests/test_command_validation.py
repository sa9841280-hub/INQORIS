"""Tests for sandbox command validation."""

import unittest

from chaosmind.sandbox.command import validate_command


class TestCommandValidation(unittest.TestCase):
    def test_valid_list(self):
        self.assertEqual(validate_command(["python", "-m", "pytest"]), [])

    def test_reject_string(self):
        self.assertGreater(len(validate_command("python -m pytest")), 0)

    def test_reject_shell_meta(self):
        self.assertGreater(len(validate_command(["sh", "-c", "rm -rf /"])), 0)

    def test_reject_empty(self):
        self.assertGreater(len(validate_command([])), 0)

    def test_reject_traversal(self):
        self.assertGreater(len(validate_command(["python", "../evil.py"])), 0)

    def test_reject_none_token(self):
        self.assertGreater(len(validate_command([None])), 0)