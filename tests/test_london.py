from datetime import date, datetime
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError
from london_source import london_rows


class LondonEventsTests(unittest.TestCase):
    def test_tourism_date_ranges_are_inclusive_and_navigation_is_bounded(self):
        base = "https://www.londontourism.ca/events/special-events"
        source = {"id": "tourism-london-special-events", "url": base}
        def card(title, when):
            return f'''<li class="before-slide">
            <a href="https://www.londontourism.ca/events/boat-show">
            <time><strong>{when}</strong></time>
            <h3>{title}</h3><p class="location">Western Fair District</p></a></li>'''
        pages = {
            base: card('Boat &amp; Sports Show', 'February 19 - 21, 2027')
            + card('Bad', 'Date to be confirmed')
            + f'<a href="{base}/page/2">2</a>',
            base + '/page/2': card('Winter lights', 'November 20, 2026 - January 2, 2027')
            + card('Play', 'January 25 - February 7, 2027') + card('Gala', 'Sunday, March 7, 2027')
            + '<a href="https://outside.invalid/page/3">3</a>'
        }
        rows = london_rows(source, lambda url: (pages[url].encode(), url))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["title"], "Boat & Sports Show")
        self.assertEqual(rows[0]["venue"], "Western Fair District")
        self.assertEqual(rows[0]["start"], date(2027, 2, 19))
        self.assertEqual(rows[0]["end"], date(2027, 2, 22))
        self.assertEqual(rows[1]["end"], date(2027, 1, 3))
        self.assertEqual(rows[2]["start"], date(2027, 1, 25))
        self.assertIsNone(rows[3]["end"])

    def test_economic_calendar_handles_time_ranges_and_date_only_rows(self):
        source = {"id": "london-economic-development", "url": "https://www.ledc.com/events"}
        def card(when):
            return f'''<article class="event has-image calendar-card">
            <div class="event-date">{when}</div><h2><a href="/event/expo">Expo</a></h2></article>'''
        html = card('Dec 31, 2026 7:00:pm &nbsp;&ndash;<br>Jan 01, 2027 12:30:am') + card('Feb 09, 2027')
        rows = london_rows(source, lambda url: (html.encode(), url))
        self.assertEqual(rows[0]['url'], 'https://www.ledc.com/event/expo')
        self.assertEqual(rows[0]['start'], datetime(2026, 12, 31, 19))
        self.assertEqual(rows[0]['end'], datetime(2027, 1, 1, 0, 30))
        self.assertEqual(rows[1]['start'], date(2027, 2, 9))

    def test_invalid_page_does_not_report_success(self):
        with self.assertRaises(SourceError):
            london_rows({"id": "london-economic-development", "url": "https://www.ledc.com/events"},
                        lambda url: (b"<h1>No data</h1>", url))
