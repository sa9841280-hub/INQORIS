"""Tests for the CHAOSMIND to INQORIS identity transition."""

from __future__ import annotations

import unittest
from pathlib import Path

import chaosmind
import inqoris


ROOT = Path(__file__).resolve().parents[1]


class IdentityTransitionTests(unittest.TestCase):
    def test_package_alias_matches_legacy_namespace(self):
        self.assertEqual(inqoris.__version__, chaosmind.__version__)

    def test_cli_uses_active_identity_and_legacy_alias(self):
        from chaosmind.cli import build_parser

        parser = build_parser()
        self.assertEqual(parser.prog, "inqoris")
        self.assertIn("INQORIS", parser.description)
        self.assertIn("Collaborative Problem-Solving Infrastructure",
                      parser.description)
        self.assertIn("chaosmind", parser.epilog)

    def test_web_application_uses_active_identity(self):
        html = (ROOT / "src" / "chaosmind" / "collab" / "static" /
                "index.html").read_text(encoding="utf-8")
        self.assertIn("INQORIS", html)
        self.assertIn("Collaborative Problem-Solving Infrastructure", html)
        self.assertNotIn("CHAOSMIND", html)

    def test_package_metadata_uses_active_identity(self):
        metadata = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('name = "inqoris"', metadata)
        self.assertIn("Collaborative Problem-Solving Infrastructure", metadata)
        self.assertIn('inqoris = "chaosmind.cli:main"', metadata)
        self.assertIn('chaosmind = "chaosmind.cli:main"', metadata)


if __name__ == "__main__":
    unittest.main()
