import json
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from campus_tmu import tmu_rows


class CampusTMUTest(unittest.TestCase):
    def test_month_boundary_and_exclusive_end(self):
        urls = []
        def load(url, **kwargs):
            urls.append(url)
            if url.endswith("/"):
                return b'new calendar("uuid","/content/ryerson/orientation/rescalendar")', url
            item = dict(name="Orientation", url="/content/ryerson/orientation/week",
                        start="Thu Dec 31 2026 00:00:00  GMT-0500",
                        end="Fri Jan 01 2027 23:59:00  GMT-0500",
                        period="Dec 31 - Jan 1 (All Day)", duration="2")
            return json.dumps({"items": [item, dict(item, name="Deadline", url="/content/ryerson/d")]}), url

        events = list(tmu_rows({"url": "https://www.torontomu.ca/"}, date(2026,12,1), date(2027,2,1), load))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["end"], date(2027,1,2))
        self.assertEqual(len(urls), 3)
        self.assertTrue(urls[-1].endswith(".data.1.2027.json"))
        self.assertEqual(events[0]["url"], "https://www.torontomu.ca/orientation/week/")
