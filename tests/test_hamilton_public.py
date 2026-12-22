import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError
from hamilton_public import public_rows


class HamiltonPublicTests(unittest.TestCase):
    def records(self, host, *pages):
        calls = []

        def load(url, *, allowed_hosts):
            self.assertEqual({host}, allowed_hosts)
            self.assertTrue(url.startswith(f"https://{host}/"))
            calls.append(url)
            return pages[len(calls) - 1].encode(), url

        with patch("hamilton_public.time.sleep") as pause:
            rows = list(public_rows({"url": f"https://{host}/"}, date(2026, 12, 22), date(2028, 12, 22), load))
            self.assertEqual(pause.call_count, len(pages) - 1)
        self.assertEqual(len(calls), len(pages))
        return rows

    def test_city_dates_paging_and_repeated_cards(self):
        card = """<article class="node node--type-event node--view-mode-teaser">
                 <a href="/things-do/festivals-events/events-calendar/sample">
                 <div class="event--location">Town Square</div>
                 <div class="event--title">Food &amp; music</div>
                 <time datetime="2027-02-01"></time><time datetime="2027-02-04"></time>
                 </a></article>"""
        second = card.replace("2027-02-01", "2027-03-11T18:00:00-05:00").replace("2027-02-04", "2027-03-11T19:00:00-05:00")
        rows = self.records("www.hamilton.ca", card + '<a href="?page=1" title="Go to next page">', card + second)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["end"], "2027-02-05")
        self.assertEqual(rows[0]["title"], "Food & music")
        self.assertEqual(rows[1]["venue"], "Town Square")
        self.assertEqual(rows[1]["end"], "2027-03-11T19:00:00-05:00")

    def test_tourism_dates_vendor_warning_and_future_editions(self):
        card = """<div class="block__info"><h4 class="block__title"><a href="https://tourismhamilton.com/event/hamilton-adventure-expo/">Hamilton Adventure Expo</a></h4>
                 <p class="block__date">January 23, 2027 to January 24 2027</p></div>"""
        next_page = '<a class="next page-numbers" href="/events-calendar/page/2/">Next</a>'
        future = card.replace("2027", "2028")
        with self.assertRaisesRegex(SourceError, "page 2"):
            self.records("tourismhamilton.com", card + next_page, "Temporary website maintenance")
        rows = self.records("tourismhamilton.com", card + next_page, future)
        self.assertEqual(rows[0]["end"], "2027-01-25")
        self.assertIn("sold out", rows[0]["description"])
        self.assertEqual(rows[0]["venue"], "Ancaster Fairgrounds")
        self.assertNotIn("description", rows[1])
        self.assertNotIn("contacts", rows[1])

    def test_unrecognized_content_cannot_replace_the_snapshot(self):
        for host in ("example.org", "www.hamilton.ca", "tourismhamilton.com"):
            with self.assertRaises(SourceError):
                self.records(host, "Temporary website maintenance")
