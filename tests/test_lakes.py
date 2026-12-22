import sys
from datetime import date
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import fetch_source


class LakesCalendarTests(unittest.TestCase):
    def fetch(self, key, url, *pages):
        with patch('event_sources._load', side_effect=[(page.encode(), url) for page in pages]):
            return fetch_source({"id": key, "url": url, "kind": "lakes-calendar"}, date(2026, 12, 22), date(2027, 12, 22))

    def test_stc_inclusive_last_day_and_title(self):
        card = '''<a href="https://lovestc.ca/event/let-it-glow/"><h3>Lights &amp; Music</h3>
        <i class="fa-duotone fa-calendar-range"></i> Nov 21, 2026 - Jan 03, 2027 <br>
        <i class="fa-duotone fa-map-location-dot"></i> Market Square</p></a>'''
        event, = self.fetch("stc-tourism", "https://lovestc.ca/event-calendar/", card)
        self.assertEqual((event["title"], event["end"], event["venue"]), ("Lights & Music", "2027-01-04", "Market Square"))

    def test_grand_published_times_are_utc(self):
        page = '''<article class="event event-road-apples"><a href="/events/road-apples" rel="bookmark"><span>Concert</span></a>
        <time datetime="2027-01-08T00:30:00Z">7 Jan</time>
        <time datetime="2027-01-09T00:30:00Z">8 Jan</time>
        <a href="/events/venues/grand" hreflang="en">Grand Theatre</a></article>'''
        first, second = self.fetch("kingston-grand", "https://www.kingstongrand.ca/events", page + page)
        self.assertEqual([first["start"], second["start"]], ["2027-01-07T19:30:00-05:00", "2027-01-08T19:30:00-05:00"])
        self.assertEqual(first["url"], "https://www.kingstongrand.ca/events/road-apples")

    def test_niagara_distinct_dates_and_same_website_paging(self):
        event = '<a href="/events/winter-garden/2026-12-22" hreflang="en">Winter Garden</a>'
        rows = self.fetch("niagara-falls-tourism", "https://www.niagarafallstourism.com/events/",
                          event + '<a href="?page=1">Next</a>', event + event.replace("22", "23"))
        self.assertEqual([row["start"] for row in rows], ["2026-12-22", "2026-12-23"])
