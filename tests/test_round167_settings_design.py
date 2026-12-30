from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS_HTML = ROOT / "src" / "chaosmind" / "collab" / "static" / "settings.html"


class Round167SettingsDesignTests(unittest.TestCase):
    def test_settings_html_links_app_stylesheet(self):
        html = SETTINGS_HTML.read_text(encoding="utf-8")
        self.assertIn('href="/static/styles.css"', html)
        self.assertIn('href="/static/settings.css"', html)
        self.assertLess(html.index('href="/static/styles.css"'),
                        html.index('href="/static/settings.css"'))


if __name__ == "__main__":
    unittest.main()
