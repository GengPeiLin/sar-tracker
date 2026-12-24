"""Runs date helpers from app.js under node, in several time zones.

Run with:  python -m unittest discover -s tests
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP_JS = Path(__file__).resolve().parent.parent / "app.js"
FUNCTIONS = ("tzOffsetMinutes", "toDisplayDate", "displayDateKey", "defaultCustomChartRange")


def extract(source: str, name: str) -> str:
    match = re.search(rf"^function {name}\(.*?^}}", source, re.M | re.S)
    assert match, f"{name}() not found in app.js"
    return match.group(0)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class CustomRangeTests(unittest.TestCase):
    def range(self, instant: str, display: str, browser: str) -> dict:
        source = APP_JS.read_text(encoding="utf-8")
        script = "\n".join([
            f"const getDisplayTZ = () => {json.dumps(display)};",
            *(extract(source, name) for name in FUNCTIONS),
            f"console.log(JSON.stringify(defaultCustomChartRange(Date.parse({json.dumps(instant)}))));",
        ])
        run = subprocess.run(["node", "-"], input=script, capture_output=True, text=True,
                             env={**os.environ, "TZ": browser}, check=True)
        return json.loads(run.stdout)

    def test_ends_today_in_the_display_zone(self):
        cases = [
            # 14:30 in Taiwan: the end used to come out as the 23rd.
            ("2026-12-24T06:30:00Z", "Asia/Taipei", "2026-09-24", "2026-12-24"),
            # Already the 25th in Taiwan, still the 24th in UTC and New York.
            ("2026-12-24T17:00:00Z", "Asia/Taipei", "2026-09-25", "2026-12-25"),
            ("2026-12-24T17:00:00Z", "UTC", "2026-09-24", "2026-12-24"),
            ("2026-12-24T03:00:00Z", "America/New_York", "2026-09-23", "2026-12-23"),
            # Across a year boundary.
            ("2027-01-31T06:30:00Z", "Asia/Taipei", "2026-10-31", "2027-01-31"),
        ]
        for instant, display, start, end in cases:
            for browser in ("Asia/Taipei", "America/New_York"):
                with self.subTest(instant=instant, display=display, browser=browser):
                    self.assertEqual(self.range(instant, display, browser),
                                     {"chartStart": start, "chartEnd": end})


if __name__ == "__main__":
    unittest.main()
