"""Guard tests for Round 110 pricing page limits."""

from __future__ import annotations

import os
import unittest


class PricingLimitsGuardTests(unittest.TestCase):
    def test_pricing_js_reads_limits_from_plan_record(self):
        path = os.path.join("src", "chaosmind", "collab", "static", "pricing.js")
        text = open(path, encoding="utf-8").read()
        self.assertIn("limits.max_seats", text)
        self.assertIn("limits.max_operations_per_month", text)
        self.assertNotIn("5 seats per organisation", text)
        self.assertNotIn("100 operations per month", text)

    def test_pricing_html_mentions_unverified_items(self):
        path = os.path.join("src", "chaosmind", "collab", "static", "pricing.html")
        text = open(path, encoding="utf-8").read()
        self.assertIn("Not yet proven", text)
        self.assertIn("real email delivery", text)


if __name__ == "__main__":
    unittest.main()
