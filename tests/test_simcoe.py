import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from simcoe_source import innisfil_rows


class SimcoeCalendarTests(unittest.TestCase):
    def rows(self, page):
        source = {"url": "https://www.innisfil.ca/community-recreation/events"}
        return list(innisfil_rows(source, lambda url: (page.encode(), url)))

    def test_recurring_times_and_no_duplicates_from_month_grid(self):
        card = """<div class="views-row" data-calendar-list-result>
        <div><a href="/community-recreation/events/2027-02-13-free-public-skating-irc">Free Public Skating - IRC</a></div>
        <div><time datetime="2027-02-13T12:30:00-05:00">12:30 pm</time>
        <time datetime="2027-02-13T13:50:00-05:00">1:50 pm</time></div></div>"""
        repeat = card.replace('datetime="2027-02-13', 'datetime="2027-02-27')
        rows = self.rows(card + repeat + card + repeat.replace("data-calendar-list-result", ""))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["url"], rows[1]["url"])
        self.assertEqual(rows[1]["start"], "2027-02-27T12:30:00-05:00")
        self.assertEqual(rows[1]["end"], "2027-02-27T13:50:00-05:00")

    def test_unknown_markup_and_offsite_links_do_not_count_as_a_success(self):
        for page in ("<p>Unavailable</p>", '<div data-calendar-list-result><a href="https://example.org/">Event</a>'
                     '<time datetime="2027-01-01T12:00:00-05:00"></time></div>'):
            with self.assertRaises(ValueError):
                self.rows(page)

    def test_published_fields_are_kept_separate_from_description_and_footer(self):
        from simcoe_source import _barrie_details
        body = b'<p>Other text outside contact fields</p>'
        for field, value in (("Location", "Friday Harbour, Promenade and Piazza"), ("Organization", "Friday Harbour"),
                             ("Cost", "Complimentary admission and parking"), ("Contact", "Emma Hamilton"),
                             ("Phone", "705-818-7830"), ("Email", "ehamilton@fridayharbour.com")):
            body += f'<div class="field__label">{field}</div><div class="field__item">{value}</div>'.encode()
        info = _barrie_details(body, "https://www.barrie.ca/")
        self.assertEqual(info["municipality"], "Innisfil")
        self.assertEqual(info["contacts"][0]["role"], "Friday Harbour")
        self.assertEqual(info["contacts"][0]["name"], "Emma Hamilton")
        self.assertEqual(info["price"], "free")

    def test_detail_failure_retains_calendar_and_does_not_request_offsite(self):
        from simcoe_source import barrie_rows
        from unittest.mock import patch
        from datetime import date
        from event_sources import SourceError
        rows = [{"title": "Barrie Winterfest", "start": "2027-02-13", "url": url}
                for url in ("https://www.barrie.ca/community-recreation-environment/community-events/barrie-winterfest",
                            "https://example.org/")]
        calls = []

        def load(url, allowed_hosts):
            calls.append((url, allowed_hosts))
            raise SourceError("HTTP 503")

        with patch("fullcalendar_source.fullcalendar_rows", return_value=rows), patch("time.sleep"):
            actual = list(barrie_rows({}, date(2026, 12, 22), date(2027, 12, 31), load))
        self.assertEqual(actual, rows)
        self.assertEqual(calls, [(rows[0]["url"], {"www.barrie.ca"})])
