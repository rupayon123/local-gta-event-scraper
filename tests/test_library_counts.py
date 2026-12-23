"""Verified counts on BiblioCommons feeds and the supplemental TPL match."""

from datetime import date
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError, _ical_rows, _rss_rows, _tpl_attendance, _tpl_rows


IDENTIFIER = "6ada61cb901b02002cc4625c"


def library_feed(details, cancelled=False):
    return f"""<rss xmlns:bc="http://bibliocommons.com/rss/1.0/modules/event/"><channel>
      <item><title>Storytime</title>
        <link>https://tpl.bibliocommons.com/events/{IDENTIFIER}</link>
        <bc:start_date>2027-01-11T18:00:00Z</bc:start_date>
        <bc:is_cancelled>{str(cancelled).lower()}</bc:is_cancelled>
        <bc:location><bc:number>19</bc:number><bc:capacity>400</bc:capacity></bc:location>
        <bc:registration_info>{details}</bc:registration_info>
      </item></channel></rss>""".encode()


class LibraryCounts(unittest.TestCase):
    def test_registration_takes_precedence_over_capacity(self):
        body = library_feed("<bc:capacity>30</bc:capacity><bc:number_registered>16</bc:number_registered>")
        self.assertEqual(next(_rss_rows(body))["attendance"], {"kind": "registered", "count": 16})

    def test_no_turnout_inferred_from_full_or_external_registration(self):
        for details in ("<bc:is_full>true</bc:is_full>", "<bc:number_registered>0</bc:number_registered>",
                        "<bc:spots_available>4</bc:spots_available>", "<bc:number_registered>-9</bc:number_registered>",
                        "<bc:capacity>30 people</bc:capacity>", "<bc:capacity>0</bc:capacity>"):
            self.assertNotIn("attendance", next(_rss_rows(library_feed(details))))
            body = library_feed(details + "<bc:capacity>30</bc:capacity>") if 'bc:capacity' not in details else None
            if body:
                self.assertEqual(next(_rss_rows(body))["attendance"], {"kind": "capacity", "count": 30})

    def test_exact_tpl_event_and_session_match_with_utc_conversion(self):
        feed = library_feed("<bc:capacity>30</bc:capacity><bc:is_full>true</bc:is_full>")
        item = {"Title": "Storytime", "StartTime": "2027-01-11T13:00:00", "EventID": IDENTIFIER}
        others = [dict(item, EventID="other"), dict(item, StartTime="2027-01-12T13:00:00")]
        with patch("event_sources._load", return_value=(feed, "")) as loader:
            rows = list(_tpl_rows(json.dumps([item, *others]), _tpl_attendance()))
        loader.assert_called_once()
        self.assertEqual(rows[0]["attendance"], {"kind": "capacity", "count": 30})
        for row in rows[1:]:
            self.assertNotIn("attendance", row)

    def test_failed_optional_feed_leaves_main_calendar_intact(self):
        item = {"Title": "Storytime", "StartTime": "2027-01-11T13:00:00", "EventID": IDENTIFIER}
        for contact in [SourceError("offline"), (b"<broken", ""),
                        (library_feed("<bc:capacity>30</bc:capacity>", cancelled=True), "")]:
            with patch("event_sources._load", side_effect=[contact]):
                self.assertEqual(list(_tpl_rows(json.dumps([item]), _tpl_attendance())),
                                 list(_tpl_rows(json.dumps([item]))))


class CommunicoCounts(unittest.TestCase):
    source = {"url": "https://ajaxlibrary.libnet.info/feeds", "name": "Example Library"}
    listing = {"id": "1234", "private_event": "0", "event_type": "INPERSON",
               "event_start": "2026-12-23 19:00:00", "max_attendee": "25", "total_registrants": "12"}
    calendar = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:1234
DTSTART:20261224T000000Z
DTEND:20261224T010000Z
SUMMARY:Club meeting
END:VEVENT
END:VCALENDAR
"""

    def rows(self, response, source=None):
        with patch("event_sources._load", side_effect=[response]) as loader:
            rows = list(_ical_rows(self.calendar, source or self.source, date(2026, 12, 23), date(2027, 3, 23)))
        return rows, loader

    def test_public_aggregate_matching_only_the_same_occurrence(self):
        rows, loader = self.rows((json.dumps([self.listing]), ""))
        self.assertEqual(rows[0]["attendance"], {"kind": "registered", "count": 12})
        loader.assert_called_once()
        self.assertEqual(loader.call_args.kwargs["allowed_hosts"], {"ajaxlibrary.libnet.info"})
        args = parse_qs(urlsplit(loader.call_args.args[0]).query)
        self.assertEqual(json.loads(args["req"][0]), {"date": "2026-12-23", "days": 89, "private": False})
        for key, value in [("id", "1235"), ("event_start", "2026-12-27 19:00:00"),
                           ("private_event", "1"), ("changed", "1"), ("event_type", "ONLINE")]:
            rows, _ = self.rows((json.dumps([{**self.listing, key: value}]), ""))
            self.assertNotIn("attendance", rows[0])

    def test_capacity_and_nonfatal_supplement_failures(self):
        body = json.dumps([dict(self.listing, total_registrants="0")])
        rows, _ = self.rows((body, ""))
        self.assertEqual(rows[0]["attendance"], {"kind": "capacity", "count": 25})
        for response in [SourceError("offline"), (b"bad", ""), (b"{}", "")]:
            rows, _ = self.rows(response)
            self.assertNotIn("attendance", rows[0])
        rows, loader = self.rows((body, ""), source={"url": "https://example.org/feed.ics"})
        loader.assert_not_called()
        self.assertNotIn("attendance", rows[0])
